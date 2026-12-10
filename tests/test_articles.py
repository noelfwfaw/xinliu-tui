from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path

from xinliu_tui.articles import (
    Article,
    ArticleLibrary,
    load_text_file,
    normalize_text,
    random_passage,
    split_segments,
)


class ArticleTests(unittest.TestCase):
    def test_normalize_newlines(self):
        self.assertEqual(normalize_text("a\r\nb\tc"), "a b c")
        self.assertEqual(normalize_text("\ufeff标题\n正文"), "标题 正文")

    def test_chinese_punctuation_conversion(self):
        self.assertEqual(
            normalize_text("他说,你好.真的吗?很好!"),
            "他说，你好。真的吗？很好！",
        )
        self.assertEqual(
            normalize_text("English, sentence. ok?"),
            "English, sentence. ok?",
        )
        self.assertEqual(
            normalize_text("圆周率3.14,时间12:30,数量1,000"),
            "圆周率3.14，时间12:30，数量1,000",
        )
        self.assertEqual(
            normalize_text("(你好)[测试]"), "（你好）【测试】"
        )
        self.assertEqual(normalize_text('"你好"'), "“你好”")

    def test_traditional_is_converted_to_simplified(self):
        self.assertEqual(
            normalize_text(
                "無論它拿它做啥的都有，就是不把它賺錢花，羅馬邊緣列顛。"
            ),
            "无论它拿它做啥的都有，就是不把它赚钱花，罗马边缘列颠。",
        )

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

    def test_random_passage_near_target(self):
        text = "".join(f"这是第{i}句话，用来测试随机截取。" for i in range(1, 40))
        art = Article("长文", text)
        rng = random.Random(7)
        for _ in range(20):
            picked = random_passage([art], 100, rng)
            self.assertIsNotNone(picked)
            source, passage = picked
            self.assertEqual(source.title, "长文")
            self.assertGreaterEqual(len(passage), 50)
            self.assertLessEqual(len(passage), 180)
            self.assertTrue(passage)
            self.assertFalse(passage.startswith("，"))

    def test_random_passage_short_article(self):
        art = Article("短文", "只有一句话。")
        picked = random_passage([art], 100, random.Random(1))
        self.assertEqual(picked[1], "只有一句话。")


if __name__ == "__main__":
    unittest.main()
