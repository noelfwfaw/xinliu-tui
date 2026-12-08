from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from xinliu_tui.dicts import HintDict, code_hint, word_color_styles, word_spans


class HintDictTests(unittest.TestCase):
    def test_load_and_hint(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "dict.txt"
            p.write_text(
                "\ufeff一下\ty`\n我们\tUw\n一个\tUy\n一\tY\n",
                encoding="utf-8",
            )
            hd = HintDict.load(p)
            self.assertEqual(hd.words["一下"], "y`")
            self.assertEqual(hd.max_len, 2)
            self.assertEqual(hd.hint_at("一下", 0).code, "y`")
            self.assertEqual(hd.hint_at("一下", 1).word, "一下")
            self.assertEqual(hd.hint_at("我们", 0).code, "Uw")
            self.assertIsNone(hd.hint_at("天地", 0))
            self.assertEqual(code_hint("一下", 0, hd.words).code, "y`")

    def test_space_separated_and_comments(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "dict.txt"
            p.write_text("# comment\n一起 yq\n", encoding="utf-8")
            hd = HintDict.load(p)
            self.assertEqual(hd.words["一起"], "yq")

    def test_word_spans_longest_match(self):
        words = {"我们": "Uw", "一起": ";y", "练习": ";l"}
        self.assertEqual(
            word_spans("我们一起练习", words), [(0, 2), (2, 4), (4, 6)]
        )
        self.assertEqual(word_spans("天我们一起", words), [(1, 3), (3, 5)])
        self.assertEqual(word_spans("", words), [])

    def test_word_colors_adjacent_differ(self):
        words = {w: "x" for w in ("我们", "一起", "练习", "并击", "节奏")}
        text = "我们一起练习并击节奏天地"
        styles = word_color_styles(text, words)
        self.assertEqual(len(styles), 10)
        # Every span gets one style, and neighbouring words differ.
        colors = [styles[0], styles[2], styles[4], styles[6], styles[8]]
        for a, b in zip(colors, colors[1:]):
            self.assertNotEqual(a, b)
        # Untyped non-dictionary characters have no word style.
        self.assertNotIn(10, styles)
        self.assertNotIn(11, styles)


if __name__ == "__main__":
    unittest.main()
