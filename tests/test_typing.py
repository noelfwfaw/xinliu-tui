from __future__ import annotations

import unittest

from xinliu_tui.typing import TypingSession


class TypingTests(unittest.TestCase):
    def test_type_and_finish(self):
        s = TypingSession("abc")
        s.note_key("a", 1.0)
        s.type_char("a", 1.05)
        s.type_char("b", 1.15)
        s.type_char("c", 1.30)
        self.assertTrue(s.finished)
        self.assertEqual(s.correct_chars, 3)
        self.assertAlmostEqual(s.speed(1.30), 3 / 0.30 * 60)
        self.assertEqual(s.max_combo, 3)

    def test_ascii_punctuation_matches_chinese_target(self):
        s = TypingSession("你好，世界。")
        s.type_text("你好,世界.", 1.0)
        self.assertTrue(s.finished)
        self.assertEqual(s.correct_chars, 6)
        self.assertEqual(s.typed[2], "，")
        self.assertEqual(s.typed[5], "。")

        english = TypingSession("Hello, world.")
        english.type_text("Hello, world.", 1.0)
        self.assertTrue(english.finished)
        self.assertEqual(english.correct_chars, 13)

        quoted = TypingSession("“你好”")
        quoted.type_text('"你好"', 1.0)
        self.assertTrue(quoted.finished)
        self.assertEqual(quoted.correct_chars, 4)

    def test_wrong_char_and_backspace(self):
        s = TypingSession("ab")
        s.note_key("x", 1.0)
        s.type_char("x", 1.05)
        s.type_char("b", 1.15)
        self.assertEqual(s.wrong_final, 1)
        self.assertTrue(s.finished)
        s.backspace(1.2)
        s.backspace(1.25)
        self.assertFalse(s.finished)
        s.type_char("a", 1.3)
        self.assertEqual(s.typed, ["a"])
        self.assertEqual(s.huigai, 1)

    def test_accuracy_and_machang(self):
        s = TypingSession("abcd")
        for i, ch in enumerate("abxd"):
            s.note_key(ch, 1.0 + i * 0.1)
            s.type_char(ch, 1.05 + i * 0.1)
        self.assertEqual(s.wrong_final, 1)
        self.assertAlmostEqual(s.machang(), 1.0)
        self.assertAlmostEqual(s.key_accuracy(), 75.0)

    def test_code_word_commit(self):
        s = TypingSession("我们")
        s.note_key("a", 1.0)
        s.type_text("我们", 1.1, via="chord", word="我们")
        self.assertTrue(s.finished)
        self.assertEqual(s.daci_chars, 2)
        self.assertEqual(len(s.word_commits), 1)

    def test_stroke_based_jijian_and_machang(self):
        s = TypingSession("abcd")
        s.stroke_based = True
        s.stroke_count = 2  # two chords produced four characters
        for i, ch in enumerate("abcd"):
            s.note_key("x", 1.0 + i * 0.1)
            s.type_char(ch, 1.05 + i * 0.1)
        self.assertAlmostEqual(s.machang(), 2 / 4)
        self.assertAlmostEqual(s.jijian(1.4), 2 / 0.35)  # finishes at t=1.35
        self.assertEqual(s.key_presses, 4)


if __name__ == "__main__":
    unittest.main()
