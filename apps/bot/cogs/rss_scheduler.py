"""
RSS / Atom Feed Background Scheduler Cog (Discord Presentation Layer).

定時檢查各伺服器的 RSS/Atom 規則並推播至指定頻道，同時供 Web API 觸發即時推播。
本模組不註冊任何 Discord Slash 指令，所有規則設定與觸發皆由 Web 後台管理。
"""
import logging
from datetime import datetime

import discord
from discord.ext import commands, tasks

from models.rss_feed import RssFeedItem, RssFeedRule
from service.rss_feed import TAIPEI_TZ, RssFeedService, filter_new, is_rule_due, truncate_summary

logger = logging.getLogger("bot.rss_scheduler")

MAX_EMBEDS_PER_MESSAGE = 10
MAX_TOTAL_EMBED_CHARS = 6000


def _parse_embed_color(raw: str) -> int:
    try:
        return int((raw or "").lstrip("#"), 16)
    except ValueError:
        return 0x5865F2


def _embed_char_count(embed: discord.Embed) -> int:
    total = len(embed.title or "") + len(embed.description or "")
    if embed.author and embed.author.name:
        total += len(embed.author.name)
    if embed.footer and embed.footer.text:
        total += len(embed.footer.text)
    for field in embed.fields:
        total += len(field.name or "") + len(field.value or "")
    return total


def build_embeds(rule: RssFeedRule, items: list[RssFeedItem]) -> list[discord.Embed]:
    """Build up to 10 compact Discord Embeds (one per item) within Discord's 6000-char budget."""
    if not items:
        return []

    color_val = _parse_embed_color(rule.embed_color)
    header = (rule.embed_title.strip() or rule.name)[:256]
    embeds: list[discord.Embed] = []
    total_chars = 0

    for i, item in enumerate(items[:MAX_EMBEDS_PER_MESSAGE]):
        embed = discord.Embed(
            title=item.title[:256],
            description=truncate_summary(item.summary),
            color=color_val,
            url=item.link,
        )
        if i == 0:
            embed.set_author(name=header)
        if item.image_url:
            embed.set_thumbnail(url=item.image_url)

        footer_text = f"{header} • {item.published}" if item.published else header
        embed.set_footer(text=footer_text[:2048])

        embed_chars = _embed_char_count(embed)
        if total_chars + embed_chars > MAX_TOTAL_EMBED_CHARS:
            break
        embeds.append(embed)
        total_chars += embed_chars

    return embeds


class RssScheduler(commands.Cog, name="rss_scheduler"):
    """Background RSS/Atom feed scheduler (Web-controlled, no slash commands)."""

    def __init__(
        self,
        bot: commands.Bot,
        *,
        rss_feed_service: RssFeedService | None = None,
    ) -> None:
        self.bot = bot
        self._rss_feed_service = rss_feed_service

    @property
    def rss_feed_service(self) -> RssFeedService:
        if self._rss_feed_service is not None:
            return self._rss_feed_service
        return self.bot.container.rss_feed_service

    async def cog_load(self) -> None:
        self.scheduler_loop.start()
        logger.info("RSS scheduler loop started (1-minute interval)")

    async def cog_unload(self) -> None:
        self.scheduler_loop.cancel()

    async def _resolve_channel(
        self, channel_id: int
    ) -> discord.abc.Messageable | None:
        channel = self.bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(channel_id)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                return None
        return channel if hasattr(channel, "send") else None

    async def execute_rule(
        self, rule: RssFeedRule, *, force: bool = False
    ) -> tuple[int, list[RssFeedItem], RssFeedRule]:
        """Fetch, dedup, post embeds for a rule, and record execution timestamps."""
        items = await self.rss_feed_service.fetch_feed(
            rule.feed_url, max_items=rule.max_items
        )
        if not force:
            posted_links = await self.rss_feed_service.get_posted_links(rule.id)
            items = filter_new(items, posted_links)

        now = datetime.now(TAIPEI_TZ)
        if not items:
            await self.rss_feed_service.record_run(rule.id, posted_links=None, now=now)
            refreshed = await self.rss_feed_service.get_rule(rule.guild_id, rule.id)
            return 0, [], refreshed or rule

        channel = await self._resolve_channel(int(rule.channel_id))
        if channel is None:
            await self.rss_feed_service.record_run(rule.id, posted_links=None, now=now)
            raise ValueError(
                f"Target channel {rule.channel_id} not found or inaccessible"
            )

        await channel.send(embeds=build_embeds(rule, items))
        await self.rss_feed_service.record_run(
            rule.id,
            posted_links=[item.link for item in items],
            now=now,
        )
        refreshed = await self.rss_feed_service.get_rule(rule.guild_id, rule.id)
        logger.info(
            "Posted %d RSS item(s) for rule %s (%s) in guild %s",
            len(items),
            rule.id,
            rule.name,
            rule.guild_id,
        )
        return len(items), items, refreshed or rule

    async def trigger_rule(
        self, guild_id: int, rule_id: int, *, force: bool = False
    ) -> tuple[int, list[RssFeedItem], RssFeedRule]:
        """Manually trigger a guild RSS rule from the Web API."""
        rule = await self.rss_feed_service.get_rule(guild_id, rule_id)
        if rule is None:
            raise LookupError(f"RSS feed rule {rule_id} not found")
        return await self.execute_rule(rule, force=force)

    @tasks.loop(minutes=1)
    async def scheduler_loop(self) -> None:
        now = datetime.now(TAIPEI_TZ)
        rules = await self.rss_feed_service.list_enabled_rules()
        settings_cache: dict[int, bool] = {}

        for rule in rules:
            if self.bot.get_guild(rule.guild_id) is None:
                continue

            if rule.guild_id not in settings_cache:
                settings = await self.bot.guild_settings_service.get(rule.guild_id)
                settings_cache[rule.guild_id] = getattr(
                    settings, "rss_feeds_enabled", True
                )
            if not settings_cache[rule.guild_id]:
                continue

            if not is_rule_due(rule, now=now):
                continue

            try:
                await self.execute_rule(rule, force=False)
            except Exception:
                logger.exception(
                    "Failed scheduled RSS check for rule %s (%s) in guild %s",
                    rule.id,
                    rule.name,
                    rule.guild_id,
                )

    @scheduler_loop.before_loop
    async def before_scheduler_loop(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(RssScheduler(bot))
