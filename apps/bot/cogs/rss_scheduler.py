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


def _apply_embed_image(
    embed: discord.Embed, image_url: str | None, image_mode: str
) -> None:
    if not image_url or image_mode == "none":
        return
    if image_mode == "banner":
        embed.set_image(url=image_url)
    else:
        embed.set_thumbnail(url=image_url)


def _format_footer(header: str, published: str | None = None) -> str:
    text = f"{header} • {published}" if published else header
    return text[:2048]


def _format_item_summary(summary: str, summary_length: int) -> str | None:
    if summary_length <= 0 or not summary:
        return None
    cleaned = truncate_summary(summary, max_length=summary_length)
    return cleaned or None


def _build_bullet_description(
    items: list[RssFeedItem],
    *,
    summary_length: int,
    include_published: bool,
    limit: int = 4096,
) -> str:
    """Join markdown article links and optional short summaries within `limit`."""
    blocks: list[str] = []
    total = 0
    for item in items:
        line = f"• [{item.title}]({item.link})"
        if include_published and item.published:
            line += f" ({item.published})"
        snippet = _format_item_summary(item.summary, summary_length)
        if snippet:
            line += f"\n  {snippet}"
        added = len(line) + (1 if blocks else 0)
        if total + added > limit:
            break
        blocks.append(line)
        total += added
    return "\n".join(blocks)


def _build_cards_embeds(
    rule: RssFeedRule, items: list[RssFeedItem], *, color_val: int, header: str
) -> list[discord.Embed]:
    embeds: list[discord.Embed] = []
    total_chars = 0
    for i, item in enumerate(items[:MAX_EMBEDS_PER_MESSAGE]):
        embed = discord.Embed(
            title=item.title[:256],
            description=_format_item_summary(item.summary, rule.embed_summary_length),
            color=color_val,
            url=item.link,
        )
        if i == 0:
            embed.set_author(name=header)
        _apply_embed_image(embed, item.image_url, rule.embed_image_mode)
        if rule.embed_show_footer:
            embed.set_footer(text=_format_footer(header, item.published))

        embed_chars = _embed_char_count(embed)
        if total_chars + embed_chars > MAX_TOTAL_EMBED_CHARS:
            break
        embeds.append(embed)
        total_chars += embed_chars
    return embeds


def _build_compact_list_embeds(
    rule: RssFeedRule, items: list[RssFeedItem], *, color_val: int, header: str
) -> list[discord.Embed]:
    batch = items[:MAX_EMBEDS_PER_MESSAGE]
    footer_text = _format_footer(header) if rule.embed_show_footer else ""
    overhead = len(header) + len(footer_text)
    desc_limit = min(4096, max(0, MAX_TOTAL_EMBED_CHARS - overhead))
    description = _build_bullet_description(
        batch,
        summary_length=rule.embed_summary_length,
        include_published=rule.embed_show_footer,
        limit=desc_limit,
    )
    embed = discord.Embed(
        title=header,
        description=description or None,
        color=color_val,
    )
    first_image = next((item.image_url for item in batch if item.image_url), None)
    _apply_embed_image(embed, first_image, rule.embed_image_mode)
    if rule.embed_show_footer:
        embed.set_footer(text=footer_text)
    return [embed]


def _build_headline_embeds(
    rule: RssFeedRule, items: list[RssFeedItem], *, color_val: int, header: str
) -> list[discord.Embed]:
    headline = items[0]
    headline_embed = discord.Embed(
        title=headline.title[:256],
        description=_format_item_summary(headline.summary, rule.embed_summary_length),
        color=color_val,
        url=headline.link,
    )
    headline_embed.set_author(name=header)
    _apply_embed_image(headline_embed, headline.image_url, rule.embed_image_mode)
    if rule.embed_show_footer:
        headline_embed.set_footer(text=_format_footer(header, headline.published))

    embeds = [headline_embed]
    rest = items[1:MAX_EMBEDS_PER_MESSAGE]
    if rest:
        list_title = f"{header} — 更多資訊"[:256]
        list_footer = _format_footer(header) if rule.embed_show_footer else ""
        used = _embed_char_count(headline_embed) + len(list_title) + len(list_footer)
        desc_limit = min(4096, max(0, MAX_TOTAL_EMBED_CHARS - used))
        description = _build_bullet_description(
            rest,
            summary_length=min(rule.embed_summary_length, 100) if rule.embed_summary_length > 0 else 0,
            include_published=False,
            limit=desc_limit,
        )
        if description:
            list_embed = discord.Embed(
                title=list_title,
                description=description,
                color=color_val,
            )
            if rule.embed_show_footer:
                list_embed.set_footer(text=list_footer)
            embeds.append(list_embed)
    return embeds


def build_embeds(rule: RssFeedRule, items: list[RssFeedItem]) -> list[discord.Embed]:
    """Build Discord Embeds according to rule layout, image mode, summary length, and footer config."""
    if not items:
        return []

    color_val = _parse_embed_color(rule.embed_color)
    header = (rule.embed_title.strip() or rule.name)[:256]

    if rule.embed_layout == "compact_list":
        return _build_compact_list_embeds(rule, items, color_val=color_val, header=header)
    if rule.embed_layout == "headline":
        return _build_headline_embeds(rule, items, color_val=color_val, header=header)
    return _build_cards_embeds(rule, items, color_val=color_val, header=header)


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
