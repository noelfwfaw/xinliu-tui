from __future__ import annotations

import json
import pickle
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from xinliu_tui.articles import Article
from xinliu_tui.chords import ChordStats, ChordTracker
from xinliu_tui.config import Config
from xinliu_tui.events import KeyEvent
from xinliu_tui.history import build_record, load_index, load_totals, save_session
from xinliu_tui.typing import TypingSession


class HistoryTests(unittest.TestCase):
    def test_totals(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Config(data_dir=td).normalized()
            cfg.history_dir.mkdir(parents=True, exist_ok=True)
            today = datetime.now().strftime("%Y-%m-%d")
            entries = [
                {"started_at": f"{today} 10:00:00", "length": 100, "typed": 90},
                {"started_at": f"{today} 11:00:00", "length": 50, "typed": 50},
                {"started_at": "2026-01-01 09:00:00", "length": 200, "typed": 180},
                {"started_at": "2026-01-01 10:00:00", "length": 30},
            ]
            (cfg.history_dir / "index.jsonl").write_text(
                "\n".join(json.dumps(e) for e in entries) + "\n",
                encoding="utf-8",
            )
            totals = load_totals(cfg)
            self.assertEqual(totals["days"], 2)
            self.assertEqual(totals["total"], 350)
            self.assertEqual(totals["today"], 140)

    def test_web_session_does_not_store_text(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Config(data_dir=td).normalized()
            article = Article(
                title="网页标题",
                text="这里是不该保存的正文内容",
                category="web",
                source="https://example.com/a",
            )
            session = TypingSession(article.text)
            session.type_char("这", 1.0)
            stats = ChordStats.compute([], [], 1, 60, 120)
            raw = [KeyEvent(1, 1.0, True, 0, 0, "这", "这", source="console")]
            record = build_record(
                article=article,
                segment=article.text,
                segment_index=0,
                session=session,
                stats=stats,
                strokes=[],
                raw_events=raw,
                cfg=cfg,
                mode="direct",
                scheme_name="direct",
                speed_series=[],
                jijian_series=[],
                jianzhun_series=[],
                started_at=datetime(2026, 1, 2, 3, 4, 5),
                now=1.2,
            )
            paths = save_session(
                cfg, record, raw, started_at=datetime(2026, 1, 2, 3, 4, 5)
            )
            self.assertTrue(record["web"])
            self.assertEqual(record["article"], "")
            self.assertEqual(record["raw_text"], "")
            self.assertEqual(record["replay_data"], [])
            self.assertNotIn("replay", paths)
            saved = Path(paths["session"]).read_text(encoding="utf-8")
            self.assertNotIn("不该保存", saved)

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
            self.assertFalse(sess["text_only"])
            self.assertTrue(sess["chord_stats"]["available"])

    def test_text_only_record_marks_chords_unavailable(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Config(data_dir=td).normalized()
            article = Article(title="文本", text="测试")
            session = TypingSession("测试")
            session.text_only = True
            session.type_text("测试", 1.2)
            stats = ChordStats.compute([], [], 2, 60, 120)
            record = build_record(
                article=article,
                segment="测试",
                segment_index=0,
                session=session,
                stats=stats,
                strokes=[],
                raw_events=[],
                cfg=cfg,
                mode="direct",
                scheme_name="direct",
                speed_series=[],
                jijian_series=[],
                jianzhun_series=[],
                now=1.3,
            )
            self.assertTrue(record["text_only"])
            self.assertFalse(record["chord_stats"]["available"])
            self.assertEqual(record["chord_stats"]["reason"], "external_ime_text")
            self.assertIn("文本模式", record["grade_text"])


if __name__ == "__main__":
    unittest.main()
