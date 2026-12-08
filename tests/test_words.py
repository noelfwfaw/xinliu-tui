from __future__ import annotations

import unittest

from xinliu_tui.schemes.chordmap import CodeTable
from xinliu_tui.words import WordSegmenter


class WordSegmenterTests(unittest.TestCase):
    def setUp(self):
        table = CodeTable(
            {
                "a": ["我们", "我"],
                "b": ["一起", "我们"],
                "c": ["练习"],
                "d": ["并击节奏"],
            }
        )
        self.seg = WordSegmenter.from_code_table(table)

    def test_segment_prefers_longest(self):
        hits = self.seg.segment("我们一起练习并击节奏")
        self.assertEqual([h.word for h in hits], ["我们", "一起", "练习", "并击节奏"])

    def test_typed_stats(self):
        target = "我们一起练习"
        words, chars = self.seg.typed_word_stats(target, target)
        self.assertEqual(words, 3)
        self.assertEqual(chars, 6)
        words, chars = self.seg.typed_word_stats(target, "我们一起")
        self.assertEqual(words, 2)
        self.assertEqual(chars, 4)

    def test_single_chars_are_not_words(self):
        hits = self.seg.segment("我我我")
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
