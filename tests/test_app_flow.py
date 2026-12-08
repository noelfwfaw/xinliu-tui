from __future__ import annotations

import time
import unittest

from rich.console import Console

from bingji_tui.app import App, make_demo_chord_events
from bingji_tui.articles import ArticleLibrary
from bingji_tui.config import Config
from bingji_tui.input.base import FakeInput
from bingji_tui.schemes import demo_paths, load_engine
from bingji_tui.state import AppState
from bingji_tui.themes import get_palette, rich_theme
from bingji_tui.typing import TypingSession
from bingji_tui.chords import ChordTracker


class AppFlowTests(unittest.TestCase):
    def test_demo_chords_finish_and_export(self):
        cfg = Config(save_history=False, export_hyper=False).normalized()
        lib = ArticleLibrary([])
        art = lib.get("并击演示")
        d = demo_paths()
        eng = load_engine(d.dict_path, d.map_path, [1], 8)
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        backend = FakeInput()
        app = App(
            console,
            cfg,
            art,
            art.text,
            0,
            1,
            engine=eng,
            mode="chord",
            scheme_name="demo",
            backend=backend,
            library=lib,
        )
        start = time.perf_counter()
        app.state.started_perf = start
        app.state.now = start
        events = make_demo_chord_events(eng, art.text, start)
        for ev in events:
            app.state.now = ev.t
            app.handle(ev, ev.t)
        self.assertTrue(app.state.finished)
        self.assertEqual(app.state.session.pos, len(art.text))
        self.assertEqual(app.state.stats.chords, 12)
        self.assertEqual(app.state.stats.chord_rate, 100.0)
        self.assertIsNotNone(app.state.result_record)
        rec = app.state.result_record
        self.assertEqual(rec["sticky"], 12)
        self.assertEqual(rec["mode"], "chord")
        self.assertTrue(rec["chords"])
        self.assertTrue(any(c["committed"] for c in rec["chords"]))
        self.assertTrue(rec["strokes"][0]["codes"])


if __name__ == "__main__":
    unittest.main()
