"""
RSS / Atom Feed Service (Application Layer).

負責 RSS 2.0 / Atom 解析、HTML 清理、圖片提取、規則驗證、排程到期判斷與 CRUD。
相依層級：僅依賴 RssFeedDB（Repository Layer）與標準庫／httpx，不依賴任何 Discord UI 物件。
"""
import html
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone, tzinfo
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any, Mapping
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from models.rss_feed import RssFeedItem, RssFeedRule
from repository.rss_feed_db import RssFeedDB

logger = logging.getLogger("bot.rss_feed")

ATOM_NS = "http://www.w3.org/2005/Atom"
CONTENT_NS = "http://purl.org/rss/1.0/modules/content/"
DC_NS = "http://purl.org/dc/elements/1.1/"
MEDIA_NS = "http://search.yahoo.com/mrss/"
ITUNES_NS = "http://www.itunes.com/dtds/podcast-1.0.dtd"

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_SCHEDULE_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_IMG_SRC_RE = re.compile(r"""<img\b[^>]*?\bsrc=["']([^"']+)["']""", re.IGNORECASE)
_IMAGE_EXT_RE = re.compile(r"\.(?:png|jpe?g|gif|webp|avif)(?:[?#].*)?$", re.IGNORECASE)
_BLOCK_END_TAGS = frozenset({"p", "div", "li", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "tr"})
_SKIP_TEXT_TAGS = frozenset({"script", "style"})
SUMMARY_MAX_LENGTH = 500
ALLOWED_EMBED_LAYOUTS = frozenset({"cards", "compact_list", "headline"})
ALLOWED_EMBED_IMAGE_MODES = frozenset({"thumbnail", "banner", "none"})


def get_taipei_tz() -> tzinfo:
    """Return Asia/Taipei tzinfo, falling back to fixed UTC+8 if tzdata is unavailable."""
    try:
        return ZoneInfo("Asia/Taipei")
    except ZoneInfoNotFoundError:
        return timezone(timedelta(hours=8))


TAIPEI_TZ: tzinfo = get_taipei_tz()


class _HtmlStripper(HTMLParser):
    """Minimal stdlib HTML-to-plain-text converter."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lowered = tag.lower()
        if lowered in _SKIP_TEXT_TAGS:
            self._skip_depth += 1
        elif lowered == "br" and self._skip_depth == 0:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        if lowered in _SKIP_TEXT_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif lowered in _BLOCK_END_TAGS and self._skip_depth == 0:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def handle_entityref(self, name: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(html.unescape(f"&{name};"))

    def handle_charref(self, name: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(html.unescape(f"&#{name};"))

    def get_text(self) -> str:
        raw = html.unescape("".join(self._parts))
        lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in raw.splitlines()]
        cleaned_lines = [line for line in lines if line]
        return "\n".join(cleaned_lines)


def clean_html(raw: str) -> str:
    """Strip HTML tags and normalize whitespace from feed summaries."""
    if not raw:
        return ""
    stripper = _HtmlStripper()
    stripper.feed(raw)
    stripper.close()
    return stripper.get_text()


def truncate_summary(text: str, max_length: int = SUMMARY_MAX_LENGTH) -> str:
    """Collapse whitespace/newlines to spaces and truncate with ellipsis."""
    normalized = re.sub(r"\s+", " ", text or "").strip()
    if max_length <= 0:
        return ""
    if len(normalized) <= max_length:
        return normalized
    return normalized[:max_length].rstrip() + "..."


def format_published_date(raw: str) -> str:
    """Parse RFC 2822 or ISO 8601 date strings and format as YYYY/MM/DD HH:MM (Taipei)."""
    text = (raw or "").strip()
    if not text:
        return ""

    dt: datetime | None = None
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        try:
            dt = parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError):
            dt = None

    if dt is None:
        return text
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(TAIPEI_TZ).strftime("%Y/%m/%d %H:%M")


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _is_http_url(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _is_image_candidate(url: str | None, mime_type: str | None = None, medium: str | None = None) -> bool:
    if not _is_http_url(url):
        return False
    if medium and medium.lower() == "image":
        return True
    if mime_type and mime_type.lower().startswith("image/"):
        return True
    return bool(url and _IMAGE_EXT_RE.search(url))


def _extract_image_url(node: ET.Element, *raw_html_candidates: str) -> str | None:
    """Extract thumbnail/image URL from RSS/Atom media elements or HTML img tags."""
    for child in node:
        name = _local_name(child.tag).lower()
        if name == "enclosure":
            url = (child.attrib.get("url") or "").strip()
            if _is_image_candidate(url, child.attrib.get("type")):
                return url
        elif name in {"thumbnail", "content"} and MEDIA_NS in child.tag:
            url = (child.attrib.get("url") or "").strip()
            if name == "thumbnail" and _is_http_url(url):
                return url
            if _is_image_candidate(url, child.attrib.get("type"), child.attrib.get("medium")):
                return url
        elif name == "image" and ITUNES_NS in child.tag:
            href = (child.attrib.get("href") or "").strip()
            if _is_http_url(href):
                return href
        elif name == "link":
            rel = (child.attrib.get("rel") or "").lower()
            href = (child.attrib.get("href") or "").strip()
            if rel == "enclosure" and _is_image_candidate(href, child.attrib.get("type")):
                return href

    for raw_html in raw_html_candidates:
        if not raw_html:
            continue
        match = _IMG_SRC_RE.search(raw_html)
        if match:
            candidate = html.unescape(match.group(1).strip())
            if _is_http_url(candidate):
                return candidate
    return None


def _child_text(node: ET.Element, *names: str) -> str:
    """Find first non-empty text among exact/namespaced child tags."""
    for name in names:
        text = node.findtext(name)
        if text and text.strip():
            return text.strip()
    return ""


def _parse_rss2(root: ET.Element) -> list[RssFeedItem]:
    items: list[RssFeedItem] = []
    for node in root.findall("./channel/item"):
        title = clean_html(_child_text(node, "title"))
        link = _child_text(node, "link")
        if not link:
            guid_el = node.find("guid")
            if guid_el is not None and guid_el.attrib.get("isPermaLink", "true").lower() != "false":
                candidate = (guid_el.text or "").strip()
                if _is_http_url(candidate):
                    link = candidate
        if not title or not _is_http_url(link):
            continue

        raw_description = _child_text(node, "description")
        raw_encoded = _child_text(node, f"{{{CONTENT_NS}}}encoded")
        summary = truncate_summary(clean_html(raw_description or raw_encoded))
        published = format_published_date(_child_text(node, "pubDate", f"{{{DC_NS}}}date"))
        image_url = _extract_image_url(node, raw_description, raw_encoded)

        items.append(
            RssFeedItem(
                title=title,
                link=link,
                summary=summary,
                published=published,
                image_url=image_url,
            )
        )
    return items


def _atom_tag(root_tag: str, name: str) -> str:
    if root_tag.startswith("{"):
        ns = root_tag[1:].split("}", 1)[0]
        return f"{{{ns}}}{name}"
    return name


def _extract_atom_link(entry: ET.Element, root_tag: str) -> str:
    fallback = ""
    for link_el in entry.findall(_atom_tag(root_tag, "link")):
        href = (link_el.attrib.get("href") or "").strip()
        if not _is_http_url(href):
            continue
        rel = (link_el.attrib.get("rel") or "alternate").lower()
        if rel == "alternate":
            return href
        if rel != "enclosure" and not fallback:
            fallback = href
    return fallback


def _parse_atom(root: ET.Element) -> list[RssFeedItem]:
    items: list[RssFeedItem] = []
    entry_tag = _atom_tag(root.tag, "entry")
    title_tag = _atom_tag(root.tag, "title")
    summary_tag = _atom_tag(root.tag, "summary")
    content_tag = _atom_tag(root.tag, "content")
    published_tag = _atom_tag(root.tag, "published")
    updated_tag = _atom_tag(root.tag, "updated")

    for entry in root.findall(entry_tag):
        title = clean_html(_child_text(entry, title_tag))
        link = _extract_atom_link(entry, root.tag)
        if not title or not link:
            continue

        raw_summary = _child_text(entry, summary_tag)
        raw_content = _child_text(entry, content_tag)
        summary = truncate_summary(clean_html(raw_summary or raw_content))
        published = format_published_date(_child_text(entry, published_tag, updated_tag))
        image_url = _extract_image_url(entry, raw_summary, raw_content)

        items.append(
            RssFeedItem(
                title=title,
                link=link,
                summary=summary,
                published=published,
                image_url=image_url,
            )
        )
    return items


def parse_feed(xml_text: str) -> list[RssFeedItem]:
    """Parse RSS 2.0 or Atom XML text into a normalized list of RssFeedItem."""
    if not isinstance(xml_text, str) or not xml_text.strip():
        raise ValueError("Feed response is empty")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid RSS/Atom XML: {exc}") from exc

    root_name = _local_name(root.tag).lower()
    if root_name == "feed":
        return _parse_atom(root)
    if root_name == "rss" or root.find("./channel") is not None:
        return _parse_rss2(root)
    raise ValueError(f"Unsupported feed format: {root_name}")


def filter_new(items: list[RssFeedItem], posted_links: set[str]) -> list[RssFeedItem]:
    """Drop already-posted items and duplicate links within the same batch."""
    seen: set[str] = set()
    fresh: list[RssFeedItem] = []
    for item in items:
        if item.link in posted_links or item.link in seen:
            continue
        seen.add(item.link)
        fresh.append(item)
    return fresh


def validate_feed_url(url: Any) -> str:
    """Validate and normalize an HTTP/HTTPS RSS or Atom feed URL."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("feed_url is required")
    normalized = url.strip()
    if len(normalized) > 500:
        raise ValueError("feed_url must not exceed 500 characters")
    if not _is_http_url(normalized):
        raise ValueError("feed_url must be a valid http:// or https:// URL")
    return normalized


def validate_max_items(value: Any) -> int:
    """Validate max_items within [1, 10]."""
    if type(value) is not int or value < 1 or value > 10:
        raise ValueError("max_items must be an integer between 1 and 10")
    return value


def _validate_channel_id(value: Any) -> str:
    if isinstance(value, bool):
        raise ValueError("channel_id must be a valid Discord channel ID")
    raw = str(value).strip() if value is not None else ""
    if not raw.isdigit() or int(raw) <= 0:
        raise ValueError("channel_id must be a positive numeric Discord channel ID")
    return raw


def _validate_name(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("name is required")
    normalized = value.strip()
    if len(normalized) > 80:
        raise ValueError("name must not exceed 80 characters")
    return normalized


def _validate_schedule_type(value: Any) -> str:
    if value not in {"daily", "interval"}:
        raise ValueError("schedule_type must be 'daily' or 'interval'")
    return str(value)


def _validate_schedule_time(value: Any) -> str:
    if not isinstance(value, str) or not _SCHEDULE_TIME_RE.match(value.strip()):
        raise ValueError("schedule_time must be in HH:MM 24-hour format")
    return value.strip()


def _validate_interval_minutes(value: Any) -> int:
    if type(value) is not int or value < 15 or value > 1440:
        raise ValueError("interval_minutes must be an integer between 15 and 1440")
    return value


def _validate_embed_title(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("embed_title must be a string")
    normalized = value.strip()
    if len(normalized) > 256:
        raise ValueError("embed_title must not exceed 256 characters")
    return normalized


def _validate_embed_color(value: Any) -> str:
    if not isinstance(value, str) or not _HEX_COLOR_RE.match(value.strip()):
        raise ValueError("embed_color must be a #RRGGBB hex color")
    return value.strip().upper()


def _validate_embed_layout(value: Any) -> str:
    if value not in ALLOWED_EMBED_LAYOUTS:
        raise ValueError("embed_layout must be 'cards', 'compact_list', or 'headline'")
    return str(value)


def _validate_embed_image_mode(value: Any) -> str:
    if value not in ALLOWED_EMBED_IMAGE_MODES:
        raise ValueError("embed_image_mode must be 'thumbnail', 'banner', or 'none'")
    return str(value)


def _validate_embed_summary_length(value: Any) -> int:
    if type(value) is not int or value < 0 or value > 500:
        raise ValueError("embed_summary_length must be an integer between 0 and 500")
    return value


def _validate_bool(value: Any, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field_name} must be a boolean")
    return value


def _parse_iso(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=TAIPEI_TZ)
    return dt.astimezone(TAIPEI_TZ)


def is_rule_due(rule: RssFeedRule, now: datetime | None = None) -> bool:
    """Determine whether an enabled RSS feed rule is due to run at `now`."""
    if not rule.enabled:
        return False

    current = (
        datetime.now(TAIPEI_TZ)
        if now is None
        else (now.replace(tzinfo=TAIPEI_TZ) if now.tzinfo is None else now.astimezone(TAIPEI_TZ))
    )

    if rule.schedule_type == "interval":
        if not rule.last_checked_at:
            return True
        last_checked = _parse_iso(rule.last_checked_at)
        return (current - last_checked) >= timedelta(minutes=rule.interval_minutes)

    if rule.schedule_type == "daily":
        hour_str, minute_str = rule.schedule_time.split(":")
        scheduled_today = current.replace(
            hour=int(hour_str),
            minute=int(minute_str),
            second=0,
            microsecond=0,
        )
        if current < scheduled_today:
            return False
        if not rule.last_checked_at:
            return True
        last_checked = _parse_iso(rule.last_checked_at)
        return last_checked < scheduled_today

    return False


class RssFeedService:
    """Application service for RSS/Atom feed fetching, validation, and CRUD."""

    def __init__(
        self,
        db: RssFeedDB,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._db = db
        self._http_client = http_client

    async def fetch_feed(
        self, feed_url: str, *, max_items: int = 5
    ) -> list[RssFeedItem]:
        """Fetch and parse an RSS 2.0 / Atom URL, returning at most `max_items`."""
        validated_url = validate_feed_url(feed_url)
        validated_limit = validate_max_items(max_items)
        headers = {"User-Agent": "discord-channel-bot (RSS feed reader)"}

        if self._http_client is not None:
            response = await self._http_client.get(validated_url, headers=headers)
        else:
            async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
                response = await client.get(validated_url, headers=headers)

        response.raise_for_status()
        items = parse_feed(response.text)
        logger.info("Fetched %d RSS/Atom item(s) from %s", len(items), validated_url)
        return items[:validated_limit]

    async def preview_feed(
        self, feed_url: str, *, max_items: int = 5
    ) -> list[RssFeedItem]:
        """Fetch and parse feed items without posting or mutating DB state."""
        return await self.fetch_feed(feed_url, max_items=max_items)

    async def list_rules(self, guild_id: int) -> list[RssFeedRule]:
        """Return all RSS feed rules for a guild."""
        self._validate_guild_id(guild_id)
        return await self._db.list_rules(guild_id)

    async def list_enabled_rules(self) -> list[RssFeedRule]:
        """Return all enabled RSS feed rules across guilds."""
        return await self._db.list_enabled_rules()

    async def get_rule(self, guild_id: int, rule_id: int) -> RssFeedRule | None:
        """Return a single guild rule or None if not found."""
        self._validate_guild_id(guild_id)
        return await self._db.get_rule(guild_id, rule_id)

    async def create_rule(
        self, guild_id: int, payload: Mapping[str, Any]
    ) -> RssFeedRule:
        """Validate payload and persist a new RSS feed rule."""
        self._validate_guild_id(guild_id)
        if not isinstance(payload, Mapping):
            raise TypeError("payload must be a mapping")

        enabled = _validate_bool(payload.get("enabled", True), "enabled")
        embed_show_footer = _validate_bool(
            payload.get("embed_show_footer", True), "embed_show_footer"
        )

        now_iso = datetime.now(TAIPEI_TZ).isoformat()
        return await self._db.create_rule(
            guild_id=guild_id,
            name=_validate_name(payload.get("name")),
            feed_url=validate_feed_url(payload.get("feed_url")),
            channel_id=_validate_channel_id(payload.get("channel_id")),
            enabled=enabled,
            schedule_type=_validate_schedule_type(payload.get("schedule_type", "daily")),
            schedule_time=_validate_schedule_time(payload.get("schedule_time", "08:00")),
            interval_minutes=_validate_interval_minutes(payload.get("interval_minutes", 60)),
            max_items=validate_max_items(payload.get("max_items", 5)),
            embed_title=_validate_embed_title(payload.get("embed_title", "")),
            embed_color=_validate_embed_color(payload.get("embed_color", "#5865F2")),
            embed_layout=_validate_embed_layout(payload.get("embed_layout", "cards")),
            embed_image_mode=_validate_embed_image_mode(
                payload.get("embed_image_mode", "thumbnail")
            ),
            embed_summary_length=_validate_embed_summary_length(
                payload.get("embed_summary_length", 150)
            ),
            embed_show_footer=embed_show_footer,
            created_at=now_iso,
        )

    async def update_rule(
        self, guild_id: int, rule_id: int, payload: Mapping[str, Any]
    ) -> RssFeedRule | None:
        """Validate partial/full changes and update an existing rule."""
        self._validate_guild_id(guild_id)
        if not isinstance(payload, Mapping):
            raise TypeError("payload must be a mapping")

        validators = {
            "name": _validate_name,
            "feed_url": validate_feed_url,
            "channel_id": _validate_channel_id,
            "schedule_type": _validate_schedule_type,
            "schedule_time": _validate_schedule_time,
            "interval_minutes": _validate_interval_minutes,
            "max_items": validate_max_items,
            "embed_title": _validate_embed_title,
            "embed_color": _validate_embed_color,
            "embed_layout": _validate_embed_layout,
            "embed_image_mode": _validate_embed_image_mode,
            "embed_summary_length": _validate_embed_summary_length,
        }
        bool_fields = {"enabled", "embed_show_footer"}

        unknown = set(payload) - (set(validators) | bool_fields)
        if unknown:
            names = ", ".join(sorted(str(key) for key in unknown))
            raise ValueError(f"unknown rule fields: {names}")

        updates: dict[str, Any] = {}
        for key, value in payload.items():
            if key in bool_fields:
                updates[key] = _validate_bool(value, key)
            else:
                updates[key] = validators[key](value)

        if updates:
            updates["updated_at"] = datetime.now(TAIPEI_TZ).isoformat()
        return await self._db.update_rule(guild_id, rule_id, updates)

    async def delete_rule(self, guild_id: int, rule_id: int) -> bool:
        """Delete an RSS feed rule and its posted item history."""
        self._validate_guild_id(guild_id)
        return await self._db.delete_rule(guild_id, rule_id)

    async def get_posted_links(self, rule_id: int) -> set[str]:
        """Return previously posted links for dedup."""
        return await self._db.posted_links(rule_id)

    async def record_run(
        self,
        rule_id: int,
        *,
        posted_links: list[str] | None = None,
        now: datetime | None = None,
    ) -> None:
        """Record check timestamp and any newly posted item links."""
        ts = (now or datetime.now(TAIPEI_TZ)).isoformat()
        if posted_links:
            await self._db.mark_posted(rule_id, posted_links, ts)
            await self._db.update_timestamps(
                rule_id, last_checked_at=ts, last_posted_at=ts
            )
        else:
            await self._db.update_timestamps(rule_id, last_checked_at=ts)

    @staticmethod
    def _validate_guild_id(guild_id: int) -> None:
        if type(guild_id) is not int or guild_id <= 0:
            raise ValueError("guild_id must be a positive integer")
