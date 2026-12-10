from __future__ import annotations

import io
import re
import time
import unittest

from rich.console import Console

from xinliu_tui.articles import Article
from xinliu_tui.chords import ChordStats, ChordTracker
from xinliu_tui.config import Config
from xinliu_tui.events import KeyEvent
from xinliu_tui.render import build_layout
from xinliu_tui.screen import AnsiScreen
from xinliu_tui.state import AppState
from xinliu_tui.themes import get_palette, rich_theme
from xinliu_tui.typing import TypingSession


def make_state() -> AppState:
    cfg = Config().normalized()
    article = Article(title="Screen", text="abc def")
    session = TypingSession("abc def")
    tracker = ChordTracker(60, 120)
    stats = ChordStats.compute([], [], 1, 60, 120)
    return AppState(
        article=article,
        segment="abc def",
        segment_index=0,
        segment_total=1,
        session=session,
        tracker=tracker,
        config=cfg,
        palette=get_palette(cfg.theme),
        stats=stats,
        now=time.perf_counter(),
    )


class ScreenTests(unittest.TestCase):
    def test_initial_frame_and_row_diff(self):
        buf = io.StringIO()
        c = Console(
            file=buf,
            width=100,
            height=30,
            force_terminal=True,
            color_system="truecolor",
            legacy_windows=False,
            theme=rich_theme(get_palette("classic")),
        )
        state = make_state()
        screen = AnsiScreen(c)
        screen.start()
        screen.update(build_layout(state, 100, 30), 100, 30)
        first = buf.getvalue()
        self.assertIn("\x1b[?1049h", first)
        self.assertEqual(len(re.findall(r"\x1b\[\d+;1H", first)), 30)
        self.assertIn("\x1b[?25l", first)

        # An identical frame must not write another full-screen update.
        before = buf.getvalue()
        screen.update(build_layout(state, 100, 30), 100, 30)
        self.assertEqual(buf.getvalue(), before)

        # A single character change only rewrites a few rows, not all 30.
        state.session.type_char("a", time.perf_counter())
        screen.update(build_layout(state, 100, 30), 100, 30)
        after = buf.getvalue()
        added = after[len(before) :]
        rows = len(re.findall(r"\x1b\[\d+;1H", added))
        self.assertGreater(rows, 0)
        self.assertLess(rows, 30)

        screen.stop()
        self.assertIn("\x1b[?25h", buf.getvalue())
        self.assertIn("\x1b[?1049l", buf.getvalue())

    def test_invalidate_forces_a_full_repaint(self):
        buf = io.StringIO()
        c = Console(
            file=buf,
            width=80,
            height=24,
            force_terminal=True,
            color_system="truecolor",
            legacy_windows=False,
            theme=rich_theme(get_palette("classic")),
        )
        state = make_state()
        screen = AnsiScreen(c)
        screen.start()
        screen.update(build_layout(state, 80, 24), 80, 24)
        before = buf.getvalue()
        screen.invalidate()
        screen.update(build_layout(state, 80, 24), 80, 24)
        added = buf.getvalue()[len(before) :]
        self.assertIn("\x1b[2J", added)
        self.assertEqual(len(re.findall(r"\x1b\[\d+;1H", added)), 24)
        screen.stop()


if __name__ == "__main__":
    unittest.main()
