from __future__ import annotations

import json
import pickle
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from bingji_tui.articles import Article
from bingji_tui.chords import ChordStats, ChordTracker
from bingji_tui.config import Config
from bingji_tui.events import KeyEvent
from bingji_tui.history import build_record, load_index, save_session
from bingji_tui.typing import TypingSession


class HistoryTests(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Config(data_dir=td).normalized()
            article = Article(title="测试", text="abc")
            session = TypingSession("abc")
            for i, ch in enumerate("abc"):
                session.note_key(ch, 1.0 + i)
                session.type_char(ch, 1.1 + i)
            tracker = ChordTracker(60, 120)
            for i, ch in enumerate("abc"):
                tracker.feed(KeyEvent(i * 2 + 1, 1.0 + i, True, 0, 0, ch, ch))
                tracker.feed(KeyEvent(i * 2 + 2, 1.05 + i, False, 0, 0, ch, ch))
            stats = ChordStats.compute(tracker.completed, session.key_times, 3, 60, 120)
            record = build_record(
                article=article,
                segment="abc",
                segment_index=0,
                session=session,
                stats=stats,
                strokes=tracker.completed,
                raw_events=[],
                cfg=cfg,
                mode="direct",
                scheme_name="direct",
                speed_series=[],
                jijian_series=[],
                jianzhun_series=[],
                started_at=datetime(2026, 1, 2, 3, 4, 5),
                now=3.2,
            )
            paths = save_session(cfg, record, [], started_at=datetime(2026, 1, 2, 3, 4, 5))
            self.assertTrue(Path(paths["session"]).is_file())
            self.assertTrue(Path(paths["index"]).is_file())
            self.assertTrue(Path(paths["hyper"]).is_file())
            rows = load_index(cfg)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["title"], "测试")
            with open(paths["hyper"], "rb") as f:
                data = pickle.load(f)
            key = next(iter(data))
            self.assertEqual(data[key]["sticky"], 0)
            self.assertIn("chord_stats", data[key])
            with open(paths["session"], encoding="utf-8") as f:
                sess = json.load(f)
            self.assertEqual(sess["mode"], "direct")
            self.assertEqual(sess["summary"]["length"], 3)


if __name__ == "__main__":
    unittest.main()
