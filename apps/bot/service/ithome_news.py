"""iThome 新聞抓取與 RSS 解析。

整合自舊專案 discord-ithome-news-schedule（C# + Webhook，已失效）：
改抓 iThome 官方 RSS（https://www.ithome.com.tw/rss），
用標準函式庫 xml 解析，不新增依賴；發送改由 Bot 本人執行。
"""
import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import httpx

logger = logging.getLogger("bot.ithome_news")

ITHOME_RSS_URL = "https://www.ithome.com.tw/rss"
ITHOME_LOGO_URL = "https://s4.itho.me/sites/default/files/ithome_logo_0.png"


@dataclass(frozen=True)
class NewsItem:
    title: str
    link: str
    summary: str = ""
    published: str = ""


def parse_rss(xml_text: str) -> list[NewsItem]:
    """Parse iThome RSS XML into NewsItem list (newest first as served)."""
    root = ET.fromstring(xml_text)
    items: list[NewsItem] = []
    for node in root.findall("./channel/item"):
        title = (node.findtext("title") or "").strip()
        link = (node.findtext("link") or "").strip()
        if not title or not link:
            continue
        items.append(
            NewsItem(
                title=title,
                link=link,
                summary=(node.findtext("description") or "").strip(),
                published=(node.findtext("pubDate") or "").strip(),
            )
        )
    return items


def filter_new(items: list[NewsItem], posted_links: set[str]) -> list[NewsItem]:
    """Drop already-posted items and duplicates within the batch."""
    seen: set[str] = set()
    fresh: list[NewsItem] = []
    for item in items:
        if item.link in posted_links or item.link in seen:
            continue
        seen.add(item.link)
        fresh.append(item)
    return fresh


async def fetch_news(limit: int = 6) -> list[NewsItem]:
    """Fetch latest iThome news from RSS. Returns at most `limit` items."""
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get(
            ITHOME_RSS_URL,
            headers={"User-Agent": "discord-channel-bot (iThome news cog)"},
        )
        response.raise_for_status()
    items = parse_rss(response.text)
    logger.info("Fetched %d iThome news item(s) from RSS", len(items))
    return items[:limit]
