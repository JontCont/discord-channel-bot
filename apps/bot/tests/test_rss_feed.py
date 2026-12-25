import importlib.util
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfoNotFoundError

import aiosqlite
import discord

from cogs.rss_scheduler import MAX_TOTAL_EMBED_CHARS, RssScheduler, _embed_char_count, build_embeds
from models.rss_feed import RssFeedItem, RssFeedRule
from repository.rss_feed_db import RssFeedDB
from service.rss_feed import (
    SUMMARY_MAX_LENGTH,
    TAIPEI_TZ,
    RssFeedService,
    clean_html,
    filter_new,
    format_published_date,
    get_taipei_tz,
    is_rule_due,
    parse_feed,
    truncate_summary,
)

HAS_API_DEPENDENCIES = all(
    importlib.util.find_spec(module) is not None for module in ("fastapi", "httpx")
)

if HAS_API_DEPENDENCIES:
    import httpx

    from api import ApiConfig, InMemorySessionStore, create_api
    from api.app import SESSION_COOKIE


RSS2_FIXTURE = """<?xml version="1.0" encoding="utf-8" ?>
<rss version="2.0"
     xmlns:media="http://search.yahoo.com/mrss/"
     xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>Tech Feed</title>
    <item>
      <title>First &amp; Top Story</title>
      <link>https://example.com/news/1</link>
      <description><![CDATA[<p>Hello <b>world</b>!<br/>Second line &amp; more.</p><script>alert(1)</script><img src="https://cdn.example.com/img1.png" />]]></description>
      <pubDate>Fri, 25 Dec 2026 08:00:00 +0800</pubDate>
    </item>
    <item>
      <title>Media Enclosure Story</title>
      <link>https://example.com/news/2</link>
      <description>Plain summary</description>
      <enclosure url="https://cdn.example.com/cover.jpg" type="image/jpeg" />
      <pubDate>Fri, 25 Dec 2026 07:00:00 +0800</pubDate>
    </item>
    <item>
      <title>Media Namespace Story</title>
      <guid>https://example.com/news/3</guid>
      <content:encoded><![CDATA[<div>Encoded body</div>]]></content:encoded>
      <media:thumbnail url="https://cdn.example.com/thumb.webp" />
    </item>
    <item>
      <title>Invalid Link Item</title>
      <link>ftp://example.com/not-http</link>
    </item>
  </channel>
</rss>
"""

ATOM_FIXTURE = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Release Notes</title>
  <entry>
    <title>v2.0.0 Released</title>
    <link rel="self" href="https://example.com/api/releases/2" />
    <link rel="alternate" type="text/html" href="https://example.com/releases/2" />
    <link rel="enclosure" type="image/png" href="https://cdn.example.com/release.png" />
    <published>2026-12-25T09:00:00+08:00</published>
    <summary type="html">&lt;p&gt;Major &lt;em&gt;improvements&lt;/em&gt;.&lt;/p&gt;</summary>
  </entry>
  <entry>
    <title>v1.9.0 Notes</title>
    <link href="https://example.com/releases/1" />
    <updated>2026-12-24T12:00:00Z</updated>
    <content type="html">&lt;p&gt;Fallback content &lt;img src="https://cdn.example.com/v19.jpg"&gt;&lt;/p&gt;</content>
  </entry>
</feed>
"""


class FeedParsingTests(unittest.TestCase):
    def test_clean_html_strips_tags_scripts_and_unescapes(self):
        cleaned = clean_html(
            "<p>First &amp; <strong>bold</strong><br>Second line</p><script>bad()</script>"
        )
        self.assertEqual(cleaned, "First & bold\nSecond line")

    def test_parse_rss2_extracts_items_images_and_skips_invalid(self):
        items = parse_feed(RSS2_FIXTURE)
        self.assertEqual(len(items), 3)

        self.assertEqual(items[0].title, "First & Top Story")
        self.assertEqual(items[0].link, "https://example.com/news/1")
        self.assertEqual(items[0].summary, "Hello world! Second line & more.")
        self.assertEqual(items[0].published, "2026/12/25 08:00")
        self.assertEqual(items[0].image_url, "https://cdn.example.com/img1.png")

        self.assertEqual(items[1].published, "2026/12/25 07:00")
        self.assertEqual(items[1].image_url, "https://cdn.example.com/cover.jpg")
        self.assertEqual(items[2].link, "https://example.com/news/3")
        self.assertEqual(items[2].summary, "Encoded body")
        self.assertEqual(items[2].image_url, "https://cdn.example.com/thumb.webp")

    def test_parse_atom_extracts_alternate_links_and_enclosure_images(self):
        items = parse_feed(ATOM_FIXTURE)
        self.assertEqual(len(items), 2)

        self.assertEqual(items[0].title, "v2.0.0 Released")
        self.assertEqual(items[0].link, "https://example.com/releases/2")
        self.assertEqual(items[0].summary, "Major improvements.")
        self.assertEqual(items[0].published, "2026/12/25 09:00")
        self.assertEqual(items[0].image_url, "https://cdn.example.com/release.png")

        self.assertEqual(items[1].link, "https://example.com/releases/1")
        self.assertEqual(items[1].summary, "Fallback content")
        self.assertEqual(items[1].published, "2026/12/24 20:00")
        self.assertEqual(items[1].image_url, "https://cdn.example.com/v19.jpg")

    def test_truncate_summary_normalizes_whitespace_and_truncates_with_ellipsis(self):
        self.assertEqual(truncate_summary("Line 1\n\n  Line   2\tLine 3"), "Line 1 Line 2 Line 3")
        self.assertEqual(truncate_summary("Any text", max_length=0), "")
        exact = "a" * SUMMARY_MAX_LENGTH
        self.assertEqual(truncate_summary(exact), exact)

        raw_with_space = ("word " * 30) + "extra words"
        truncated = truncate_summary(raw_with_space, max_length=150)
        self.assertTrue(truncated.endswith("..."))
        self.assertFalse(truncated[:-3].endswith(" "))
        self.assertLessEqual(len(truncated), 153)

        long_article = "x" * 650
        parsed_xml = f"""<?xml version="1.0" encoding="utf-8"?>
        <rss version="2.0"><channel><title>T</title><item>
          <title>Long</title><link>https://example.com/long</link>
          <description>{long_article}</description>
        </item></channel></rss>"""
        parsed_items = parse_feed(parsed_xml)
        self.assertEqual(len(parsed_items[0].summary), 503)
        self.assertTrue(parsed_items[0].summary.endswith("..."))

    def test_format_published_date_converts_rfc2822_iso_and_naive_to_taipei(self):
        self.assertEqual(
            format_published_date("Fri, 25 Dec 2026 00:00:00 +0000"),
            "2026/12/25 08:00",
        )
        self.assertEqual(
            format_published_date("2026-12-25T00:00:00Z"),
            "2026/12/25 08:00",
        )
        self.assertEqual(
            format_published_date("2026-12-25T00:00:00"),
            "2026/12/25 08:00",
        )
        self.assertEqual(
            format_published_date("  not-a-date  "),
            "not-a-date",
        )
        self.assertEqual(format_published_date("   "), "")

    def test_filter_new_deduplicates_posted_and_batch(self):
        items = [
            RssFeedItem("A", "https://example.com/a"),
            RssFeedItem("B", "https://example.com/b"),
            RssFeedItem("B dup", "https://example.com/b"),
            RssFeedItem("C", "https://example.com/c"),
        ]
        fresh = filter_new(items, {"https://example.com/a"})
        self.assertEqual([item.title for item in fresh], ["B", "C"])

    def test_timezone_fallback_when_tzdata_missing(self):
        with patch("service.rss_feed.ZoneInfo", side_effect=ZoneInfoNotFoundError("Asia/Taipei")):
            tz = get_taipei_tz()
        self.assertEqual(tz.utcoffset(None), timedelta(hours=8))


class ScheduleDueTests(unittest.TestCase):
    def _make_rule(self, **overrides) -> RssFeedRule:
        base = dict(
            id=1,
            guild_id=100,
            name="Tech",
            feed_url="https://example.com/rss",
            channel_id="555",
            enabled=True,
            schedule_type="daily",
            schedule_time="08:00",
            interval_minutes=60,
            max_items=5,
            embed_title="",
            embed_color="#5865F2",
            last_checked_at=None,
            last_posted_at=None,
            created_at="2026-12-24T00:00:00+08:00",
            updated_at="2026-12-24T00:00:00+08:00",
        )
        base.update(overrides)
        return RssFeedRule(**base)

    def test_disabled_rule_is_never_due(self):
        rule = self._make_rule(enabled=False)
        self.assertFalse(is_rule_due(rule, datetime(2026, 12, 25, 9, 0, tzinfo=TAIPEI_TZ)))

    def test_daily_schedule_behavior(self):
        before = datetime(2026, 12, 25, 7, 59, tzinfo=TAIPEI_TZ)
        at_time = datetime(2026, 12, 25, 8, 0, tzinfo=TAIPEI_TZ)
        later = datetime(2026, 12, 25, 10, 0, tzinfo=TAIPEI_TZ)

        rule_new = self._make_rule(schedule_type="daily", schedule_time="08:00")
        self.assertFalse(is_rule_due(rule_new, before))
        self.assertTrue(is_rule_due(rule_new, at_time))

        rule_checked_today = self._make_rule(
            schedule_type="daily",
            schedule_time="08:00",
            last_checked_at="2026-12-25T08:00:15+08:00",
        )
        self.assertFalse(is_rule_due(rule_checked_today, later))

        rule_checked_yesterday = self._make_rule(
            schedule_type="daily",
            schedule_time="08:00",
            last_checked_at="2026-12-24T08:05:00+08:00",
        )
        self.assertTrue(is_rule_due(rule_checked_yesterday, at_time))

    def test_interval_schedule_behavior(self):
        rule_never = self._make_rule(schedule_type="interval", interval_minutes=30)
        now = datetime(2026, 12, 25, 10, 0, tzinfo=TAIPEI_TZ)
        self.assertTrue(is_rule_due(rule_never, now))

        rule_recent = self._make_rule(
            schedule_type="interval",
            interval_minutes=30,
            last_checked_at="2026-12-25T09:40:00+08:00",
        )
        self.assertFalse(is_rule_due(rule_recent, now))

        rule_ready = self._make_rule(
            schedule_type="interval",
            interval_minutes=30,
            last_checked_at="2026-12-25T09:30:00+08:00",
        )
        self.assertTrue(is_rule_due(rule_ready, now))


class RssFeedRepositoryAndServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = RssFeedDB(":memory:")
        await self.db.init()
        self.service = RssFeedService(self.db)

    async def asyncTearDown(self):
        await self.db.close()

    async def test_crud_and_cascade_delete(self):
        rule = await self.service.create_rule(
            100,
            {
                "name": "Engineering Blog",
                "feed_url": "https://example.com/feed.xml",
                "channel_id": "999",
                "schedule_type": "interval",
                "interval_minutes": 30,
                "max_items": 3,
                "embed_title": "Custom Header",
                "embed_color": "#ff5500",
            },
        )
        self.assertEqual(rule.embed_color, "#FF5500")
        self.assertEqual(rule.channel_id, "999")
        self.assertEqual(len(await self.service.list_rules(100)), 1)
        self.assertEqual(await self.service.list_rules(200), [])

        await self.service.record_run(rule.id, posted_links=["https://example.com/p1"])
        self.assertEqual(await self.service.get_posted_links(rule.id), {"https://example.com/p1"})

        updated = await self.service.update_rule(100, rule.id, {"enabled": False, "max_items": 7})
        self.assertIsNotNone(updated)
        assert updated is not None
        self.assertFalse(updated.enabled)
        self.assertEqual(updated.max_items, 7)

        deleted = await self.service.delete_rule(100, rule.id)
        self.assertTrue(deleted)
        self.assertEqual(await self.service.get_posted_links(rule.id), set())
        self.assertFalse(await self.service.delete_rule(100, rule.id))

    async def test_migrates_legacy_schema_without_losing_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "legacy_rss.db"
            async with aiosqlite.connect(db_path) as conn:
                await conn.executescript(
                    """
                    CREATE TABLE rss_feed_rules (
                        id               INTEGER PRIMARY KEY AUTOINCREMENT,
                        guild_id         INTEGER NOT NULL,
                        name             TEXT NOT NULL,
                        feed_url         TEXT NOT NULL,
                        channel_id       TEXT NOT NULL,
                        enabled          INTEGER NOT NULL DEFAULT 1,
                        schedule_type    TEXT NOT NULL DEFAULT 'daily',
                        schedule_time    TEXT NOT NULL DEFAULT '08:00',
                        interval_minutes INTEGER NOT NULL DEFAULT 60,
                        max_items        INTEGER NOT NULL DEFAULT 5,
                        embed_title      TEXT NOT NULL DEFAULT '',
                        embed_color      TEXT NOT NULL DEFAULT '#5865F2',
                        last_checked_at  TEXT DEFAULT NULL,
                        last_posted_at   TEXT DEFAULT NULL,
                        created_at       TEXT NOT NULL,
                        updated_at       TEXT NOT NULL
                    );
                    INSERT INTO rss_feed_rules (
                        guild_id, name, feed_url, channel_id, created_at, updated_at
                    ) VALUES (
                        100, 'Legacy Rule', 'https://example.com/rss', '555',
                        '2026-12-24T00:00:00+08:00', '2026-12-24T00:00:00+08:00'
                    );
                    """
                )
                await conn.commit()

            migrated_db = RssFeedDB(str(db_path))
            await migrated_db.init()
            try:
                rules = await migrated_db.list_rules(100)
                self.assertEqual(len(rules), 1)
                self.assertEqual(rules[0].name, "Legacy Rule")
                self.assertEqual(rules[0].embed_layout, "cards")
                self.assertEqual(rules[0].embed_image_mode, "thumbnail")
                self.assertEqual(rules[0].embed_summary_length, 150)
                self.assertTrue(rules[0].embed_show_footer)
            finally:
                await migrated_db.close()

    async def test_embed_customization_validation_and_layouts(self):
        with self.assertRaises(ValueError):
            await self.service.create_rule(
                100,
                {
                    "name": "Bad Layout",
                    "feed_url": "https://example.com/rss",
                    "channel_id": "555",
                    "embed_layout": "grid",
                },
            )
        with self.assertRaises(ValueError):
            await self.service.create_rule(
                100,
                {
                    "name": "Bad Image",
                    "feed_url": "https://example.com/rss",
                    "channel_id": "555",
                    "embed_image_mode": "avatar",
                },
            )
        with self.assertRaises(ValueError):
            await self.service.create_rule(
                100,
                {
                    "name": "Bad Summary Length",
                    "feed_url": "https://example.com/rss",
                    "channel_id": "555",
                    "embed_summary_length": 501,
                },
            )
        with self.assertRaises(ValueError):
            await self.service.create_rule(
                100,
                {
                    "name": "Bad Footer Flag",
                    "feed_url": "https://example.com/rss",
                    "channel_id": "555",
                    "embed_show_footer": "yes",
                },
            )

        items = parse_feed(RSS2_FIXTURE)

        # Banner image mode + hidden summary + hidden footer on cards layout
        banner_rule = await self.service.create_rule(
            100,
            {
                "name": "Banner Cards",
                "feed_url": "https://example.com/rss",
                "channel_id": "555",
                "embed_layout": "cards",
                "embed_image_mode": "banner",
                "embed_summary_length": 0,
                "embed_show_footer": False,
            },
        )
        banner_embeds = build_embeds(banner_rule, items)
        self.assertEqual(len(banner_embeds), 3)
        self.assertIsNone(banner_embeds[0].description)
        self.assertIsNone(banner_embeds[0].thumbnail.url)
        self.assertEqual(banner_embeds[0].image.url, "https://cdn.example.com/img1.png")
        self.assertIsNone(banner_embeds[0].footer.text)

        # None image mode
        none_img_rule = await self.service.update_rule(
            100, banner_rule.id, {"embed_image_mode": "none", "embed_summary_length": 150}
        )
        assert none_img_rule is not None
        none_img_embeds = build_embeds(none_img_rule, items)
        self.assertIsNone(none_img_embeds[0].image.url)
        self.assertIsNone(none_img_embeds[0].thumbnail.url)
        self.assertEqual(none_img_embeds[0].description, "Hello world! Second line & more.")

        # Compact list layout
        list_rule = await self.service.create_rule(
            100,
            {
                "name": "Compact Digest",
                "feed_url": "https://example.com/rss",
                "channel_id": "555",
                "embed_title": "Daily Links",
                "embed_layout": "compact_list",
                "embed_image_mode": "thumbnail",
                "embed_summary_length": 150,
                "embed_show_footer": True,
            },
        )
        list_embeds = build_embeds(list_rule, items)
        self.assertEqual(len(list_embeds), 1)
        self.assertEqual(list_embeds[0].title, "Daily Links")
        self.assertIn("[First & Top Story](https://example.com/news/1)", list_embeds[0].description)
        self.assertIn("Hello world! Second line & more.", list_embeds[0].description)
        self.assertEqual(list_embeds[0].thumbnail.url, "https://cdn.example.com/img1.png")
        self.assertEqual(list_embeds[0].footer.text, "Daily Links")

        # Headline layout
        headline_rule = await self.service.create_rule(
            100,
            {
                "name": "Headline Feed",
                "feed_url": "https://example.com/rss",
                "channel_id": "555",
                "embed_title": "Top Story",
                "embed_layout": "headline",
                "embed_image_mode": "banner",
                "embed_summary_length": 150,
                "embed_show_footer": False,
            },
        )
        headline_embeds = build_embeds(headline_rule, items)
        self.assertEqual(len(headline_embeds), 2)
        self.assertEqual(headline_embeds[0].author.name, "Top Story")
        self.assertEqual(headline_embeds[0].title, "First & Top Story")
        self.assertEqual(headline_embeds[0].image.url, "https://cdn.example.com/img1.png")
        self.assertIsNone(headline_embeds[0].footer.text)
        self.assertEqual(headline_embeds[1].title, "Top Story — 更多資訊")
        self.assertIn("[Media Enclosure Story](https://example.com/news/2)", headline_embeds[1].description)
        self.assertIsNone(headline_embeds[1].footer.text)

    async def test_scheduler_embeds_channel_fallback_and_no_slash_commands(self):
        rule = await self.service.create_rule(
            100,
            {
                "name": "Tech News",
                "feed_url": "https://example.com/rss",
                "channel_id": "555",
                "embed_title": "Daily Digest",
                "embed_color": "#10B981",
            },
        )
        items = parse_feed(RSS2_FIXTURE)
        embeds = build_embeds(rule, items)
        self.assertEqual(len(embeds), 3)

        self.assertEqual(embeds[0].title, "First & Top Story")
        self.assertEqual(embeds[0].url, "https://example.com/news/1")
        self.assertEqual(embeds[0].description, "Hello world! Second line & more.")
        self.assertEqual(embeds[0].author.name, "Daily Digest")
        self.assertEqual(embeds[0].color.value, 0x10B981)
        self.assertEqual(embeds[0].thumbnail.url, "https://cdn.example.com/img1.png")
        self.assertEqual(embeds[0].footer.text, "Daily Digest • 2026/12/25 08:00")

        self.assertIsNone(embeds[1].author.name)
        self.assertEqual(embeds[1].thumbnail.url, "https://cdn.example.com/cover.jpg")
        self.assertEqual(embeds[1].footer.text, "Daily Digest • 2026/12/25 07:00")

        self.assertIsNone(embeds[2].author.name)
        self.assertEqual(embeds[2].thumbnail.url, "https://cdn.example.com/thumb.webp")
        self.assertEqual(embeds[2].footer.text, "Daily Digest")

        many_items = [
            RssFeedItem(
                title=f"Story {idx}",
                link=f"https://example.com/story/{idx}",
                summary="Summary " * 30,
                published="2026/12/25 08:00",
            )
            for idx in range(12)
        ]
        capped_embeds = build_embeds(rule, many_items)
        self.assertEqual(len(capped_embeds), 10)
        self.assertTrue(all(embed.description.endswith("...") for embed in capped_embeds))
        self.assertTrue(all(len(embed.description) <= 153 for embed in capped_embeds))

        heavy_rule = RssFeedRule(
            id=2,
            guild_id=100,
            name="A" * 80,
            feed_url="https://example.com/rss",
            channel_id="555",
            embed_title="H" * 256,
        )
        heavy_items = [
            RssFeedItem(
                title=f"{idx}-" + ("T" * 250),
                link=f"https://example.com/heavy/{idx}",
                summary="S" * 200,
                published="P" * 400,
            )
            for idx in range(10)
        ]
        budgeted_embeds = build_embeds(heavy_rule, heavy_items)
        self.assertLess(len(budgeted_embeds), 10)
        self.assertLessEqual(
            sum(_embed_char_count(embed) for embed in budgeted_embeds),
            MAX_TOTAL_EMBED_CHARS,
        )

        fake_channel = Mock(spec=discord.TextChannel)
        fake_channel.send = AsyncMock()
        fake_bot = Mock()
        fake_bot.get_channel.return_value = None
        fake_bot.fetch_channel = AsyncMock(return_value=fake_channel)

        scheduler = RssScheduler(fake_bot, rss_feed_service=self.service)
        self.assertEqual(scheduler.get_app_commands(), [])

        with patch.object(self.service, "fetch_feed", AsyncMock(return_value=items[:2])):
            count, posted, updated_rule = await scheduler.trigger_rule(100, rule.id)

        self.assertEqual(count, 2)
        self.assertEqual(len(posted), 2)
        self.assertIsNotNone(updated_rule.last_posted_at)
        fake_bot.fetch_channel.assert_awaited_once_with(555)
        fake_channel.send.assert_awaited_once()


@unittest.skipUnless(HAS_API_DEPENDENCIES, "FastAPI and HTTPX are not installed")
class RssFeedsRouterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = RssFeedDB(":memory:")
        await self.db.init()
        self.feed_http = httpx.AsyncClient(
            transport=httpx.MockTransport(self._feed_handler)
        )
        self.rss_service = RssFeedService(self.db, http_client=self.feed_http)

        self.discord_http = httpx.AsyncClient(
            transport=httpx.MockTransport(self._discord_handler)
        )
        self.sessions = InMemorySessionStore()
        self.session_id = self.sessions.create(
            {"id": "1", "username": "admin"},
            "token",
            3600,
        )

        self.channel = Mock(spec=discord.TextChannel)
        self.channel.id = 555
        self.channel.send = AsyncMock()

        self.bot = Mock()
        self.bot.get_guild.side_effect = lambda gid: Mock(id=gid) if gid == 100 else None
        self.bot.get_channel.side_effect = lambda cid: self.channel if cid == 555 else None
        self.bot.fetch_channel = AsyncMock(return_value=None)
        self.bot.get_cog.return_value = None

        self.app = create_api(
            Mock(),
            self.bot,
            config=ApiConfig(
                client_id="cid",
                client_secret="sec",
                redirect_uri="http://localhost/cb",
                web_base_url="/",
                session_cookie_secure=False,
            ),
            http_client=self.discord_http,
            session_store=self.sessions,
            rss_feed_service=self.rss_service,
        )
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app),
            base_url="http://testserver",
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.discord_http.aclose()
        await self.feed_http.aclose()
        await self.db.close()

    @staticmethod
    def _feed_handler(request: httpx.Request) -> httpx.Response:
        if "atom" in str(request.url):
            return httpx.Response(200, text=ATOM_FIXTURE)
        return httpx.Response(200, text=RSS2_FIXTURE)

    @staticmethod
    def _discord_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v10/users/@me/guilds":
            return httpx.Response(
                200,
                json=[{"id": "100", "name": "Guild", "permissions": str(1 << 5)}],
            )
        return httpx.Response(404)

    async def test_rss_feeds_crud_preview_and_trigger(self):
        unauth = await self.client.get("/api/guilds/100/rss-feeds")
        self.assertEqual(unauth.status_code, 401)

        cookies = {SESSION_COOKIE: self.session_id}

        forbidden = await self.client.get("/api/guilds/999/rss-feeds", cookies=cookies)
        self.assertEqual(forbidden.status_code, 403)

        # Preview does not persist or post
        preview = await self.client.post(
            "/api/guilds/100/rss-feeds/preview",
            cookies=cookies,
            json={"feed_url": "https://example.com/atom.xml", "max_items": 2},
        )
        self.assertEqual(preview.status_code, 200)
        preview_items = preview.json()["items"]
        self.assertEqual(len(preview_items), 2)
        self.assertEqual(preview_items[0]["title"], "v2.0.0 Released")
        self.assertEqual(len(await self.rss_service.list_rules(100)), 0)
        self.channel.send.assert_not_awaited()

        # Invalid create returns 422
        bad_create = await self.client.post(
            "/api/guilds/100/rss-feeds",
            cookies=cookies,
            json={"name": "Bad", "feed_url": "ftp://bad", "channel_id": "555"},
        )
        self.assertEqual(bad_create.status_code, 422)

        # Create rule
        created = await self.client.post(
            "/api/guilds/100/rss-feeds",
            cookies=cookies,
            json={
                "name": "Engineering Feed",
                "feed_url": "https://example.com/rss.xml",
                "channel_id": "555",
                "schedule_type": "daily",
                "schedule_time": "09:30",
                "max_items": 2,
                "embed_title": "Eng News",
                "embed_color": "#22C55E",
                "embed_layout": "headline",
                "embed_image_mode": "banner",
                "embed_summary_length": 200,
                "embed_show_footer": False,
            },
        )
        self.assertEqual(created.status_code, 201)
        rule = created.json()["rule"]
        rule_id = rule["id"]
        self.assertEqual(rule["channel_id"], "555")
        self.assertEqual(rule["embed_color"], "#22C55E")
        self.assertEqual(rule["embed_layout"], "headline")
        self.assertEqual(rule["embed_image_mode"], "banner")
        self.assertEqual(rule["embed_summary_length"], 200)
        self.assertFalse(rule["embed_show_footer"])

        # List rules
        listed = await self.client.get("/api/guilds/100/rss-feeds", cookies=cookies)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["rules"]), 1)

        # Update rule
        updated = await self.client.put(
            f"/api/guilds/100/rss-feeds/{rule_id}",
            cookies=cookies,
            json={
                "enabled": False,
                "interval_minutes": 120,
                "embed_layout": "compact_list",
                "embed_summary_length": 0,
                "embed_show_footer": True,
            },
        )
        self.assertEqual(updated.status_code, 200)
        self.assertFalse(updated.json()["rule"]["enabled"])
        self.assertEqual(updated.json()["rule"]["interval_minutes"], 120)
        self.assertEqual(updated.json()["rule"]["embed_layout"], "compact_list")
        self.assertEqual(updated.json()["rule"]["embed_summary_length"], 0)
        self.assertTrue(updated.json()["rule"]["embed_show_footer"])

        # Manual trigger (first time posts 2, second time posts 0, force=True posts 2)
        trig1 = await self.client.post(
            f"/api/guilds/100/rss-feeds/{rule_id}/trigger",
            cookies=cookies,
            json={"force": False},
        )
        self.assertEqual(trig1.status_code, 200)
        self.assertEqual(trig1.json()["posted_count"], 2)
        self.assertEqual(self.channel.send.await_count, 1)

        trig2 = await self.client.post(
            f"/api/guilds/100/rss-feeds/{rule_id}/trigger",
            cookies=cookies,
            json={"force": False},
        )
        self.assertEqual(trig2.status_code, 200)
        self.assertEqual(trig2.json()["posted_count"], 0)
        self.assertEqual(self.channel.send.await_count, 1)

        trig_force = await self.client.post(
            f"/api/guilds/100/rss-feeds/{rule_id}/trigger",
            cookies=cookies,
            json={"force": True},
        )
        self.assertEqual(trig_force.status_code, 200)
        self.assertEqual(trig_force.json()["posted_count"], 2)
        self.assertEqual(self.channel.send.await_count, 2)

        # Delete rule
        deleted = await self.client.delete(
            f"/api/guilds/100/rss-feeds/{rule_id}",
            cookies=cookies,
        )
        self.assertEqual(deleted.status_code, 204)

        missing = await self.client.delete(
            f"/api/guilds/100/rss-feeds/{rule_id}",
            cookies=cookies,
        )
        self.assertEqual(missing.status_code, 404)


if __name__ == "__main__":
    unittest.main()
