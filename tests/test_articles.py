from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from bingji_tui.articles import ArticleLibrary, load_text_file, normalize_text, split_segments


class ArticleTests(unittest.TestCase):
    def test_normalize_newlines(self):
        self.assertEqual(normalize_text("a\r\nb\tc"), "a b c")
        self.assertEqual(normalize_text("\ufeff标题\n正文"), "标题 正文")

    def test_segments(self):
        text = ("这是一句话。" * 40)
        segs = split_segments(text, 80)
        self.assertGreater(len(segs), 1)
        self.assertTrue(all(len(s) <= 80 for s in segs))
        self.assertEqual("".join(segs), text)

    def test_load_utf8_and_gb18030(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "a.txt"
            p.write_text("标题\n正文内容", encoding="utf-8")
            art = load_text_file(p)
            self.assertEqual(art.title, "标题")
            self.assertEqual(art.text, "正文内容")
            p.write_bytes("标题\n正文内容".encode("gb18030"))
            art = load_text_file(p)
            self.assertEqual(art.text, "正文内容")

    def test_library_builtins(self):
        lib = ArticleLibrary([])
        self.assertGreaterEqual(len(lib.list()), 4)
        self.assertIsNotNone(lib.get("builtin-english"))


if __name__ == "__main__":
    unittest.main()
