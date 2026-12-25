import logging
from datetime import time
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands, tasks

from config import (
    ITHOME_NEWS_CHANNEL_ID,
    ITHOME_NEWS_DB_PATH,
    ITHOME_NEWS_HOUR,
)
from repository.news_db import NewsDB
from service.ithome_news import ITHOME_LOGO_URL, NewsItem, fetch_news, filter_new

logger = logging.getLogger("bot.ithome_news")

TAIPEI = ZoneInfo("Asia/Taipei")


def build_embeds(items: list[NewsItem]) -> list[discord.Embed]:
    """Headline embed + 'other news' list embed, matching the legacy format."""
    headline, rest = items[0], items[1:6]
    embeds = [
        discord.Embed(
            title=f"【快訊】{headline.title}"[:256],
            description=headline.summary[:4096],
            color=0x00FF00,
            url=headline.link,
        ).set_footer(text="Powered by iThome", icon_url=ITHOME_LOGO_URL)
    ]
    if rest:
        lines = [
            f"☕ - {index} [{item.title}]({item.link})"
            for index, item in enumerate(rest, 1)
        ]
        embeds.append(
            discord.Embed(
                title="其他資訊- 1",
                description="\n".join(lines)[:4096],
                color=0x00FF00,
            ).set_footer(text="Powered by iThome", icon_url=ITHOME_LOGO_URL)
        )
    return embeds


class IThomeNews(commands.Cog):
    """iThome 新聞定時推播（整合自 discord-ithome-news-schedule）。"""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = NewsDB(ITHOME_NEWS_DB_PATH)

    async def cog_load(self):
        await self.db.init()
        if not ITHOME_NEWS_CHANNEL_ID:
            logger.warning(
                "ITHOME_NEWS_CHANNEL_ID not set; scheduled iThome news "
                "posting disabled (manual /ithome-news still works)"
            )
            return
        self.daily_news_loop.start()
        logger.info(
            "iThome news loop scheduled daily at %02d:00 Asia/Taipei",
            ITHOME_NEWS_HOUR,
        )

    async def cog_unload(self):
        self.daily_news_loop.cancel()
        await self.db.close()

    async def _post_news(
        self, channel: discord.abc.Messageable, *, force: bool = False
    ) -> int:
        """Fetch, dedup and post news. Returns number of items posted."""
        items = await fetch_news()
        if not force:
            items = filter_new(items, await self.db.posted_links())
        if not items:
            logger.info("iThome news: nothing new to post")
            return 0
        await channel.send(
            content="【系統】iThome 新聞快訊",
            embeds=build_embeds(items),
        )
        await self.db.mark_posted([item.link for item in items])
        logger.info("Posted %d iThome news item(s)", len(items))
        return len(items)

    @tasks.loop(time=time(hour=ITHOME_NEWS_HOUR, minute=0, tzinfo=TAIPEI))
    async def daily_news_loop(self):
        channel = self.bot.get_channel(int(ITHOME_NEWS_CHANNEL_ID))
        if channel is None:
            logger.warning(
                "iThome news channel %s not found; skipping",
                ITHOME_NEWS_CHANNEL_ID,
            )
            return
        try:
            await self._post_news(channel)
        except Exception:
            logger.exception("Failed to post scheduled iThome news")

    @daily_news_loop.before_loop
    async def before_daily_news(self):
        await self.bot.wait_until_ready()

    @app_commands.command(
        name="ithome-news",
        description="立即抓取 iThome 新聞並發送（需管理訊息權限）",
    )
    @app_commands.describe(force="忽略去重、強制重發最新新聞（測試用）")
    @app_commands.checks.has_permissions(manage_messages=True)
    async def ithome_news(
        self, interaction: discord.Interaction, force: bool = False
    ):
        await interaction.response.defer(ephemeral=True)
        channel = interaction.channel
        if ITHOME_NEWS_CHANNEL_ID:
            configured = self.bot.get_channel(int(ITHOME_NEWS_CHANNEL_ID))
            if configured is not None:
                channel = configured
        try:
            posted = await self._post_news(channel, force=force)
        except Exception:
            logger.exception("Manual iThome news fetch failed")
            await interaction.followup.send(
                "❌ 抓取 iThome 新聞失敗，請查看 Bot log。", ephemeral=True
            )
            return
        if posted:
            await interaction.followup.send(
                f"✅ 已發送 {posted} 則 iThome 新聞。", ephemeral=True
            )
        else:
            await interaction.followup.send(
                "ℹ️ 沒有新的 iThome 新聞（已發過的可加 force 重發）。",
                ephemeral=True,
            )

    @ithome_news.error
    async def ithome_news_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ):
        if isinstance(error, app_commands.MissingPermissions):
            await interaction.response.send_message(
                "🚫 你需要「管理訊息」權限才能使用此指令。", ephemeral=True
            )


async def setup(bot: commands.Bot):
    await bot.add_cog(IThomeNews(bot))
