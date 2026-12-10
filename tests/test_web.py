from __future__ import annotations

import functools
import http.server
import random
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from xinliu_tui.articles import Article
from xinliu_tui.web import (
    CURATED_FEEDS,
    NOVEL_SOURCES,
    _fetch_from_novel,
    _parse_feed,
    clean_novel_text,
    clean_novel_title,
    fetch_article,
    html_to_text,
    load_opml_sources,
    preset_sources,
)


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:  # noqa: D401 - silence test server
        pass


class WebExtractTests(unittest.TestCase):
    def test_html_to_text_skips_scripts_and_keeps_paragraphs(self):
        source = """
        <html><head><title>示例文章</title>
        <style>.x{color:red}</style><script>bad()</script></head>
        <body><h1>标题</h1><p>第一段正文。</p>
        <p>第二段 <b>加粗</b> 内容。</p>
        <nav>导航不要</nav></body></html>
        """
        title, body = html_to_text(source)
        self.assertEqual(title, "示例文章")
        self.assertIn("第一段正文。", body)
        self.assertIn("第二段加粗内容。", body)
        self.assertNotIn("bad()", body)
        self.assertNotIn("导航不要", body)

    def test_plain_text_is_kept(self):
        title, body = html_to_text("一段纯文本\n第二行")
        self.assertEqual(title, "")
        self.assertEqual(body, "一段纯文本第二行")

    def test_middle_dots_are_removed(self):
        _, body = html_to_text("<p>甲·乙・丙‧丁∙戊⋅己</p>")
        for dot in "·•・‧∙⋅":
            self.assertNotIn(dot, body)
        self.assertEqual(body, "甲乙丙丁戊己")

    def test_chinese_spaces_removed_but_english_kept(self):
        _, body = html_to_text("<p>他 ，看着 她。 最后 一步了，她 抬脚 后退。</p>")
        self.assertEqual(body, "他，看着她。最后一步了，她抬脚后退。")
        _, body = html_to_text("<p>hello world 你好 世界</p>")
        self.assertIn("hello world", body)
        self.assertIn("你好世界", body)

    def test_fetch_from_local_http(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "index.html").write_text(
                "<html><head><meta charset='utf-8'><title>本地文章</title></head>"
                "<body><p>这是本地服务器返回的正文。</p></body></html>",
                encoding="utf-8",
            )
            handler = functools.partial(_QuietHandler, directory=td)
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/index.html"
                article = fetch_article(url, timeout=3)
            finally:
                server.shutdown()
                server.server_close()
            self.assertEqual(article.category, "web")
            self.assertEqual(article.title, "本地文章")
            self.assertIn("本地服务器返回的正文", article.text)


    def test_feed_descriptions_are_cleaned(self):
        xml = (
            "<rss><channel><item>"
            "<title>标题</title><link>https://example.com/a</link>"
            "<description><![CDATA["
            + "正文内容。" * 30
            + "https://news.ycombinator.com/item?id=1"
            + "审批码：ABC 版权所有"
            + "]]></description></item></channel></rss>"
        )
        items = _parse_feed(xml)
        self.assertEqual(len(items), 1)
        desc = items[0][2]
        self.assertNotIn("http", desc)
        self.assertNotIn("审批码", desc)
        self.assertNotIn("版权所有", desc)
        self.assertIn("正文内容", desc)

    def test_urls_and_footer_are_removed(self):
        body = (
            "<p>" + "这是正文内容。" * 20
            + " 参考链接：https://news.ycombinator.com/item?id=123 继续。</p>"
            + "<p>审批码：ABC123 版权所有 某单位 邮编：100000</p>"
        )
        _, text = html_to_text(body)
        self.assertNotIn("http", text)
        self.assertNotIn("ycombinator", text)
        self.assertNotIn("审批码", text)
        self.assertNotIn("版权所有", text)
        self.assertIn("这是正文内容", text)

    def test_novel_sources_are_weighted(self):
        sources = preset_sources()
        for source in NOVEL_SOURCES:
            self.assertGreaterEqual(sources.count(source), 4)

    def test_novel_cleanup(self):
        self.assertEqual(
            clean_novel_text("仙侠奇缘65.85万上云宗大殿。"),
            "上云宗大殿。",
        )
        self.assertEqual(
            clean_novel_text("*本书48小时内付费章节不限免“张成被抓了？”"),
            "“张成被抓了？”",
        )
        self.assertEqual(
            clean_novel_title("第1章：身死_《重生换宗》–小说阅读网"),
            "第1章：身死",
        )

    def test_curated_feeds_are_in_random_pool(self):
        sources = preset_sources()
        for feed in CURATED_FEEDS:
            self.assertIn(feed, sources)

    def test_opml_import_adds_feed_urls(self):
        with tempfile.TemporaryDirectory() as td:
            opml = Path(td) / "feeds.opml"
            opml.write_text(
                '<?xml version="1.0"?><opml version="2.0"><body>'
                '<outline text="A" xmlUrl="https://example.com/a.xml"/>'
                '<outline text="A dup" xmlUrl="https://example.com/a.xml"/>'
                '<outline text="bad" xmlUrl="ftp://example.com/b"/>'
                "</body></opml>",
                encoding="utf-8",
            )
            self.assertEqual(
                load_opml_sources(opml), ["https://example.com/a.xml"]
            )
            sources_file = Path(td) / "web_sources.txt"
            sources_file.write_text(
                f"# comment\nopml:{opml}\n", encoding="utf-8"
            )
            with patch("xinliu_tui.web._SOURCES_FILE", sources_file):
                self.assertIn("https://example.com/a.xml", preset_sources())

    def test_fetch_from_novel_picks_a_chapter(self):
        source = "https://www.readnovel.com/"
        listing = '<a href="/book/123">书名</a>'
        book = '<a href="/chapter/123/456">第一章</a>'
        chapter = Article(
            title="第1章：开始_《测试小说》–小说阅读网",
            text="*本书48小时内付费章节不限免" + "正文内容。" * 30,
            category="web",
        )
        with patch(
            "xinliu_tui.web._get_text", side_effect=[listing, book]
        ), patch("xinliu_tui.web.fetch_article", return_value=chapter):
            article = _fetch_from_novel(
                source,
                2.0,
                random.Random(0),
                100,
                time.monotonic() + 10,
            )
        self.assertIsNotNone(article)
        assert article is not None
        self.assertEqual(article.title, "第1章：开始")
        self.assertTrue(article.text.startswith("正文内容。"))
        self.assertGreaterEqual(len(article.text), 100)


if __name__ == "__main__":
    unittest.main()
