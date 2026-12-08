from __future__ import annotations

import unittest

from xinliu_tui.schemes.chordmap import ChordMap, CodeTable
from xinliu_tui.schemes.engine import CodeInputEngine, load_engine
from xinliu_tui.schemes import demo_paths


def prefix_engine(**kwargs):
    table = CodeTable({"A": ["我们"], "AA": ["我们俩"], "B": ["一起"]})
    chord_map = ChordMap(
        {
            frozenset({"a", "s"}): "A",
            frozenset({"s", "d"}): "A",
            frozenset({"d", "f"}): "B",
        }
    )
    return CodeInputEngine(table, chord_map, **kwargs)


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

    def test_prefix_waits_for_next_stroke(self):
        e = prefix_engine(auto_commit_lengths=[1], auto_commit_delay_ms=500)
        first = e.feed_stroke(["a", "s"], now=1.0)
        self.assertEqual(first.committed, "")
        self.assertEqual(e.buffer, "A")
        second = e.feed_stroke(["s", "d"], now=1.2)
        self.assertEqual(second.committed, "我们俩")
        self.assertEqual(second.code, "AA")

    def test_prefix_commits_after_delay(self):
        e = prefix_engine(auto_commit_lengths=[1], auto_commit_delay_ms=500)
        res = e.feed_stroke(["a", "s"], now=10.0)
        self.assertEqual(res.committed, "")
        self.assertIsNone(e.tick(10.2))
        ticked = e.tick(10.6)
        self.assertIsNotNone(ticked)
        self.assertEqual(ticked.committed, "我们")

    def test_space_commits_prefix(self):
        e = prefix_engine(auto_commit_lengths=[9])
        e.feed_stroke(["a", "s"], now=1.0)
        self.assertTrue(e.candidates)
        res = e.space()
        self.assertEqual(res.committed, "我们")

    def test_backspace_code(self):
        e = prefix_engine(auto_commit_lengths=[9])
        e.feed_stroke(["a", "s"], now=1.0)
        res = e.backspace()
        self.assertEqual(res.buffer, "")
        self.assertEqual(e.buffer, "")

    def test_terminal_two_code_commits_without_space(self):
        e = prefix_engine(auto_commit_lengths=[])
        # A is a prefix and waits; AA is terminal and commits immediately.
        first = e.feed_stroke(["a", "s"], now=1.0)
        self.assertEqual(first.committed, "")
        second = e.feed_stroke(["s", "d"], now=1.1)
        self.assertEqual(second.committed, "我们俩")


if __name__ == "__main__":
    unittest.main()
