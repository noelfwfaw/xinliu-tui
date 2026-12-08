from __future__ import annotations

import unittest

from xinliu_tui.schemes import demo_paths
from xinliu_tui.schemes.engine import load_engine


class EngineTests(unittest.TestCase):
    def setUp(self):
        p = demo_paths()
        self.engine = load_engine(p.dict_path, p.map_path, [1], 8)

    def test_demo_commit(self):
        e = self.engine
        e.reset()
        res = e.feed_stroke(["a", "s"])
        self.assertEqual(res.committed, "我们")
        self.assertEqual(res.code, "A")
        self.assertEqual(res.codes, ["A"])
        self.assertEqual(e.buffer, "")

    def test_three_key_chord(self):
        e = self.engine
        e.reset()
        res = e.feed_stroke(["q", "w", "e"])
        self.assertEqual(res.committed, "准确")

    def test_unknown(self):
        e = self.engine
        e.reset()
        res = e.feed_stroke(["z", "z"])
        self.assertTrue(res.unknown)

    def test_pending_and_space(self):
        e = self.engine
        e.reset()
        # Force a non-auto scheme by making length 1 wait for space.
        e.auto_commit_lengths = {9}
        res = e.feed_stroke(["a", "s"])
        self.assertEqual(res.committed, "")
        self.assertEqual(e.buffer, "A")
        self.assertTrue(e.candidates)
        res = e.space()
        self.assertEqual(res.committed, "我们")

    def test_backspace_code(self):
        e = self.engine
        e.reset()
        e.auto_commit_lengths = {9}
        e.feed_stroke(["a", "s"])
        res = e.backspace()
        self.assertEqual(res.buffer, "")
        self.assertEqual(e.buffer, "")


if __name__ == "__main__":
    unittest.main()
