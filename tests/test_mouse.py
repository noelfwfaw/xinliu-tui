from __future__ import annotations

import unittest

from tests.test_render import make_state
from xinliu_tui.render import build_layout
from xinliu_tui.schemes import demo_paths, load_engine


class MouseHitTests(unittest.TestCase):
    def actions(self, state, width=120, height=38):
        build_layout(state, width, height)
        return {h.action for h in state.hits}

    def test_toolbar_hits(self):
        state = make_state()
        actions = self.actions(state)
        for action in ("articles", "history", "restart", "save", "quit", "help", "chord_detail"):
            self.assertIn(action, actions)
        # The toolbar lives on the last screen row, with a one-row hit margin
        # above it when the status line has no candidates.
        toolbar = [h for h in state.hits if h.action == "restart"]
        self.assertTrue(toolbar)
        self.assertEqual(toolbar[0].y1, 38)
        self.assertIn(toolbar[0].y0, (36, 37))

    def test_toolbar_zone_reaches_bottom_rows(self):
        state = make_state()
        build_layout(state, 120, 38)
        restart = next(h for h in state.hits if h.action == "restart")
        self.assertTrue(restart.contains(restart.x0, 36))
        self.assertTrue(restart.contains(restart.x0, 37))

    def test_divider_hit(self):
        state = make_state()
        build_layout(state, 120, 38)
        hits = [h for h in state.hits if h.action == "resize_split"]
        self.assertTrue(hits)
        self.assertEqual(hits[0].payload, state.divider_prompt_h)
        self.assertGreater(state.divider_body_h, 0)

    def test_candidate_hits(self):
        state = make_state()
        d = demo_paths()
        state.engine = load_engine(d.dict_path, d.map_path, [1], 8)
        state.engine.candidates = ["我们", "一起"]
        self.actions(state)
        cands = [h for h in state.hits if h.action == "candidate"]
        self.assertEqual(len(cands), 2)
        self.assertEqual(cands[0].y0, 36)
        self.assertEqual(cands[0].payload, 0)

    def test_article_rows(self):
        state = make_state()
        state.articles = []
        from xinliu_tui.articles import ArticleLibrary

        state.articles = ArticleLibrary([]).list()
        state.overlay = "articles"
        self.actions(state)
        rows = [h for h in state.hits if h.action == "article_open"]
        self.assertGreater(len(rows), 0)
        self.assertEqual(rows[0].payload, 0)

    def test_bottom_history_strip_rows_open_detail(self):
        state = make_state()
        state.history = [
            {
                "started_at": "2026-01-01 00:00:00",
                "title": "历史",
                "speed": 100,
                "jijian": 4,
                "machang": 1.1,
                "length": 80,
                "time": 60,
                "huigai": 1,
                "tuige": 2,
                "key_accuracy": 99,
                "daci_rate": 50,
                "daci_available": True,
            }
        ]
        self.actions(state, height=38)
        rows = [h for h in state.hits if h.action == "history_detail"]
        self.assertTrue(rows)
        self.assertEqual(rows[0].payload, 0)

    def test_history_rows(self):
        state = make_state()
        state.history = [
            {
                "started_at": "2026-01-01 00:00:00",
                "title": "历史",
                "speed": 100,
                "jijian": 4,
                "chords": 3,
                "chord_rate": 50,
                "key_accuracy": 99,
            }
        ]
        state.overlay = "history"
        self.actions(state)
        rows = [h for h in state.hits if h.action == "history_load"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].payload, 0)


if __name__ == "__main__":
    unittest.main()
