"""Tests for full-text preservation on RSS/news parsing and material projection."""

from __future__ import annotations

from datetime import datetime, timezone
import unittest

from astrbot_host.news_parsing import parse_rss_news
from companion_v2.proactive.external_materials import NewsItem
from companion_v2.proactive.news_events import NewsContactEvents


class NewsFullTextProjectionTests(unittest.TestCase):
    def test_rss_parser_preserves_content_encoded_full_text_alongside_short_summary(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
          <channel>
            <title>示例AI早报</title>
            <item>
              <title>2026-11-29</title>
              <link>https://daily.example.test/issues/2026-11-29/</link>
              <guid>https://daily.example.test/issues/2026-11-29/</guid>
              <pubDate>Sun, 29 Nov 2026 01:02:17 GMT</pubDate>
              <description>第一条要闻摘要；第二条要闻摘要；第三条被截断的摘要…</description>
              <content:encoded><![CDATA[
                <div>
                  <h2>要闻</h2>
                  <ul>
                    <li>第一条完整要闻标题与核心进展</li>
                    <li>第二条完整要闻标题与技术细节</li>
                  </ul>
                  <p>这是正文中完整保留的深度分析段落，不会被 RSS description 的 180 字截断。</p>
                </div>
              ]]></content:encoded>
            </item>
          </channel>
        </rss>""".encode("utf-8")

        batch = parse_rss_news(xml, source_label="daily.example.test")
        self.assertEqual(len(batch.items), 1)
        item = batch.items[0]
        self.assertEqual(item.summary, "第一条要闻摘要；第二条要闻摘要；第三条被截断的摘要…")
        self.assertIn("要闻", item.full_text)
        self.assertIn("• 第一条完整要闻标题与核心进展", item.full_text)
        self.assertIn("这是正文中完整保留的深度分析段落", item.full_text)
        self.assertGreater(len(item.full_text), len(item.summary))

        projected = NewsContactEvents._feed_item(item)
        self.assertIsNotNone(projected)
        self.assertEqual(projected["summary"], item.summary)
        self.assertEqual(projected["full_text"], item.full_text)

    def test_feed_item_omits_full_text_when_not_richer_than_summary(self):
        article = NewsItem(
            source="示例媒体",
            identifier="short-1",
            title="短讯标题",
            url="https://news.example.test/short-1",
            summary="一条完整的短讯。",
            published_at=datetime(2026, 11, 29, 1, 0, tzinfo=timezone.utc),
            category="快讯",
            full_text="一条完整的短讯。",
        )
        projected = NewsContactEvents._feed_item(article)
        self.assertIsNotNone(projected)
        self.assertNotIn("full_text", projected)

    def test_project_shared_materials_forwards_full_text_without_bloating_detail(self):
        now = datetime(2026, 11, 29, 6, 0, tzinfo=timezone.utc)
        published = datetime(2026, 11, 29, 1, 2, 17, tzinfo=timezone.utc)

        class FakePort:
            fingerprint = "fp-rss"
            kind = "rss"
            source_label = "示例AI早报"

        class FakeEvents(NewsContactEvents):
            def __init__(self):
                self._maintenance_workers = {}

            def _shared_feed(self, _port):
                return {
                    "last_checked_at": now.isoformat(),
                    "failure": None,
                    "items": [{
                        "title": "2026-11-29",
                        "summary": "简短截断摘要…",
                        "full_text": "要闻\n• 完整条目一\n• 完整条目二\n完整正文说明。",
                        "source": "示例AI早报",
                        "category": "资讯",
                        "url": "https://daily.example.test/issues/2026-11-29",
                        "published_at": published.isoformat(),
                    }],
                }

        pool = FakeEvents()._project_shared_materials(FakePort(), now)
        self.assertEqual(pool["state"], "ready")
        self.assertEqual(len(pool["items"]), 1)
        projected = pool["items"][0]
        self.assertEqual(projected["detail"], "简短截断摘要…")
        self.assertEqual(projected["full_text"], "要闻\n• 完整条目一\n• 完整条目二\n完整正文说明。")


if __name__ == "__main__":
    unittest.main()
