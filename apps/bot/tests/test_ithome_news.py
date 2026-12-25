import asyncio
import tempfile
import unittest
from pathlib import Path

from repository.news_db import NewsDB
from service.ithome_news import NewsItem, filter_new, parse_rss

RSS_FIXTURE = """<?xml version="1.0" encoding="utf-8" ?>
<rss version="2.0">
  <channel>
    <title>iThome 新聞</title>
    <item>
      <title>頭條新聞標題</title>
      <link>https://www.ithome.com.tw/news/1</link>
      <description>頭條摘要</description>
      <pubDate>2026-12-25 08:12:00</pubDate>
    </item>
    <item>
      <title>第二則</title>
      <link>https://www.ithome.com.tw/news/2</link>
      <description>第二則摘要</description>
      <pubDate>2026-12-25 07:00:00</pubDate>
    </item>
    <item>
      <title>缺連結應略過</title>
      <description>沒有 link</description>
    </item>
  </channel>
</rss>
"""


class ParseRssTests(unittest.TestCase):
    def test_parse_rss_extracts_items_and_skips_incomplete(self):
        items = parse_rss(RSS_FIXTURE)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].title, "頭條新聞標題")
        self.assertEqual(items[0].link, "https://www.ithome.com.tw/news/1")
        self.assertEqual(items[0].summary, "頭條摘要")
        self.assertEqual(items[1].title, "第二則")

    def test_filter_new_drops_posted_and_batch_duplicates(self):
        items = [
            NewsItem("A", "https://example.com/a"),
            NewsItem("B", "https://example.com/b"),
            NewsItem("B again", "https://example.com/b"),
            NewsItem("C", "https://example.com/c"),
        ]
        fresh = filter_new(items, {"https://example.com/a"})
        self.assertEqual([item.title for item in fresh], ["B", "C"])


class NewsDbTests(unittest.TestCase):
    def test_posted_links_persist_and_dedup(self):
        async def run():
            with tempfile.TemporaryDirectory() as directory:
                db = NewsDB(str(Path(directory) / "news.db"))
                await db.init()
                self.assertEqual(await db.posted_links(), set())
                await db.mark_posted(["https://example.com/a"])
                await db.mark_posted(["https://example.com/a"])  # idempotent
                self.assertEqual(
                    await db.posted_links(), {"https://example.com/a"}
                )
                await db.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
