from __future__ import annotations

import unittest

from xinliu_tui.chords import ChordStats, ChordTracker, peak_keys_per_second
from xinliu_tui.events import KeyEvent, key_finger, key_hand


def ev(key: str, t: float, down: bool = True, vk: int = 0) -> KeyEvent:
    char = " " if key == "space" else key
    return KeyEvent(1, t, down, vk, 0, char, key)


class ChordTrackerTests(unittest.TestCase):
    def test_overlapping_keys_form_one_chord(self):
        tr = ChordTracker(gap_ms=60, max_span_ms=120)
        out = []
        for k, dt in (("a", 0.000), ("s", 0.006), ("d", 0.011)):
            tr.feed(ev(k, 1.0 + dt, True))
        for k, dt in (("a", 0.040), ("s", 0.044), ("d", 0.050)):
            s = tr.feed(ev(k, 1.0 + dt, False))
            if s:
                out.append(s)
        self.assertEqual(len(out), 1)
        s = out[0]
        self.assertEqual(s.n_keys, 3)
        self.assertTrue(s.overlap)
        self.assertTrue(s.is_chord(60, 120))
        self.assertAlmostEqual(s.span_ms, 11.0, places=2)
        self.assertEqual(s.hand_kind, "left")

    def test_sequential_keys_are_separate_strokes(self):
        tr = ChordTracker(gap_ms=60, max_span_ms=120)
        for k, t in (("a", 1.00), ("s", 1.20), ("d", 1.40)):
            tr.feed(ev(k, t, True))
            tr.feed(ev(k, t + 0.03, False))
        self.assertEqual(len(tr.completed), 3)
        self.assertFalse(any(s.is_chord(60, 120) for s in tr.completed))

    def test_both_hands_and_space(self):
        tr = ChordTracker(gap_ms=60, max_span_ms=120)
        tr.feed(ev("a", 1.0))
        tr.feed(ev("j", 1.005))
        tr.feed(ev("space", 1.010))
        tr.feed(ev("a", 1.040, False))
        tr.feed(ev("j", 1.042, False))
        s = tr.feed(ev("space", 1.045, False))
        self.assertIsNotNone(s)
        self.assertTrue(s.both_hands)
        self.assertEqual(s.space_keys, 1)
        self.assertEqual(s.left_keys, 1)
        self.assertEqual(s.right_keys, 1)

    def test_stats(self):
        tr = ChordTracker(gap_ms=60, max_span_ms=120)
        times = []
        for base in (1.0, 1.2, 1.4):
            for k, dt in (("a", 0.0), ("s", 0.005)):
                tr.feed(ev(k, base + dt))
                times.append(base + dt)
            for k, dt in (("a", 0.04), ("s", 0.045)):
                tr.feed(ev(k, base + dt, False))
        stats = ChordStats.compute(tr.completed, times, 6, 60, 120)
        self.assertEqual(stats.strokes, 3)
        self.assertEqual(stats.chords, 3)
        self.assertEqual(stats.histogram["2"], 3)
        self.assertEqual(stats.max_chord_keys, 2)
        self.assertAlmostEqual(stats.chord_rate, 100.0)
        self.assertEqual(stats.peak_kps, 6)
        self.assertEqual(stats.peak_sps, 3)

    def test_hand_mapping(self):
        self.assertEqual(key_hand("a"), "left")
        self.assertEqual(key_hand("j"), "right")
        self.assertEqual(key_finger("f"), "index")
        self.assertEqual(key_finger("space"), "thumb")

    def test_peak(self):
        self.assertEqual(peak_keys_per_second([0.0, 0.2, 0.4, 1.5]), 3)

    def test_expire_recovers_missing_keyup(self):
        tr = ChordTracker(gap_ms=60, max_span_ms=120)
        tr.feed(ev("a", 1.0, True))
        self.assertTrue(tr.busy)
        self.assertIsNone(tr.expire(1.5, 2500))
        stroke = tr.expire(3.6, 2500)
        self.assertIsNotNone(stroke)
        self.assertFalse(tr.busy)
        self.assertEqual(stroke.keys[0].key, "a")


if __name__ == "__main__":
    unittest.main()
