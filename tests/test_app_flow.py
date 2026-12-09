from __future__ import annotations

import time
import unittest

from rich.console import Console

from xinliu_tui.app import App, make_demo_chord_events
from xinliu_tui.articles import Article, ArticleLibrary
from xinliu_tui.config import Config
from xinliu_tui.events import KeyEvent, MouseEvent
from xinliu_tui.input.base import FakeInput
from xinliu_tui.render import build_layout
from xinliu_tui.schemes import demo_paths, load_engine
from xinliu_tui.state import AppState
from xinliu_tui.themes import get_palette, rich_theme
from xinliu_tui.typing import TypingSession
from xinliu_tui.chords import ChordTracker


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
        self.assertIsNone(app.state.overlay)
        self.assertTrue(app.state.history)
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

    def test_injected_ime_text_in_code_mode_warns_and_does_not_stick(self):
        cfg = Config(save_history=False).normalized()
        lib = ArticleLibrary([])
        art = lib.get("并击演示")
        d = demo_paths()
        eng = load_engine(d.dict_path, d.map_path, [1], 8)
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(console, cfg, art, art.text, 0, 1, engine=eng, mode="chord",
                  scheme_name="demo", backend=FakeInput(), library=lib)
        ev = KeyEvent(1, 1.0, True, 0xE7, 0, "并", "并", injected=True)
        app.handle(ev, 1.0)
        self.assertTrue(app.state.ime_warning)
        self.assertTrue(app.state.text_only)
        self.assertTrue(app.state.session.text_only)
        self.assertEqual(app.state.session.pos, 1)
        self.assertFalse(app.state.tracker.busy)

    def test_external_ime_hook_records_chords_and_words(self):
        cfg = Config(save_history=False).normalized()
        lib = ArticleLibrary([])
        art = Article("我们", "我们")
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(console, cfg, art, art.text, 0, 1, backend=FakeInput(),
                  library=lib)
        app.hook_active = True
        app.state.hook_active = True
        app.state.input_name = "windows+hook"

        # physical chord from the hook thread
        t = 1.0
        for key in ("a", "s"):
            app.handle(KeyEvent(1, t, True, 0, 0, "", key, source="hook"), t)
            t += 0.005
        for key in ("a", "s"):
            app.handle(KeyEvent(1, t, False, 0, 0, "", key, source="hook"), t)
            t += 0.005
        self.assertEqual(app.state.stats.chords, 1)
        self.assertEqual(app.state.session.key_presses, 2)

        # committed text from the external IME console side
        for ch in "我们":
            app.handle(KeyEvent(1, t, True, 0xE7, 0, ch, ch, injected=True), t)
            t += 0.1
        self.assertTrue(app.state.session.finished)
        self.assertFalse(app.state.text_only)
        self.assertEqual(app.state.session.daci_override, 1)
        self.assertEqual(app.state.session.daci_chars_override, 2)

    def test_wide_char_without_injected_flag_is_still_text(self):
        cfg = Config(save_history=False).normalized()
        lib = ArticleLibrary([])
        art = lib.get("并击演示")
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(console, cfg, art, art.text, 0, 1, backend=FakeInput(), library=lib)
        ev = KeyEvent(1, 1.0, True, 0, 0, art.text[0], art.text[0])
        app.handle(ev, 1.0)
        self.assertTrue(app.state.text_only)
        self.assertEqual(app.state.session.pos, 1)
        self.assertFalse(app.state.tracker.busy)

    def test_injected_ime_text_in_direct_mode_is_typed(self):
        cfg = Config(save_history=False).normalized()
        lib = ArticleLibrary([])
        art = ArticleLibrary([]).get("并击演示")
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(console, cfg, art, art.text, 0, 1, backend=FakeInput(), library=lib)
        ev = KeyEvent(1, 1.0, True, 0xE7, 0, art.text[0], art.text[0], injected=True)
        app.handle(ev, 1.0)
        self.assertEqual(app.state.session.pos, 1)
        self.assertFalse(app.state.tracker.busy)

    def test_ime_commits_are_grouped_into_words(self):
        cfg = Config(save_history=False).normalized()
        lib = ArticleLibrary([])
        art = Article("我们", "我们")
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(console, cfg, art, art.text, 0, 1, backend=FakeInput(), library=lib)
        t = 1.0
        for ch in "我们":
            app.handle(KeyEvent(1, t, True, 0xE7, 0, ch, ch, injected=True), t)
            t += 0.05
        self.assertTrue(app.state.session.finished)
        self.assertEqual(app.state.session.daci_override, 1)
        self.assertEqual(app.state.session.daci_chars_override, 2)

    def test_separate_single_character_commits_are_not_words(self):
        cfg = Config(save_history=False).normalized()
        lib = ArticleLibrary([])
        art = Article("我们", "我们")
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(console, cfg, art, art.text, 0, 1, backend=FakeInput(), library=lib)
        for t, ch in ((1.0, "我"), (1.5, "们")):
            app.handle(KeyEvent(1, t, True, 0xE7, 0, ch, ch, injected=True), t)
        self.assertTrue(app.state.session.finished)
        self.assertEqual(app.state.session.daci_override, 0)
        self.assertEqual(app.state.session.daci_chars_override, 0)

    def test_history_row_reloads_article(self):
        import json
        import tempfile
        from pathlib import Path

        cfg = Config(save_history=False, export_hyper=False).normalized()
        lib = ArticleLibrary([])
        art = lib.get("并击演示")
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(
            console,
            cfg,
            art,
            art.text,
            0,
            1,
            backend=FakeInput(),
            library=lib,
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "session.json"
            p.write_text(
                json.dumps(
                    {"title": "旧文章", "article": "我们一起练习并击"},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            app.state.history = [{"session_file": str(p)}]
            app._load_history_at(0)
            self.assertEqual(app.state.overlay, None)
            self.assertIn("旧文章", app.state.article.title)
            self.assertEqual(app.state.segment, "我们一起练习并击")

    def test_history_detail_opens_saved_record(self):
        import json
        import tempfile
        from pathlib import Path

        cfg = Config(save_history=False, export_hyper=False).normalized()
        lib = ArticleLibrary([])
        art = lib.get("并击演示")
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(
            console,
            cfg,
            art,
            art.text,
            0,
            1,
            backend=FakeInput(),
            library=lib,
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "session.json"
            p.write_text(
                json.dumps(
                    {"title": "旧成绩", "speed": 88.8, "started_at": "2026-01-01 10:00:00"},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            app.state.history = [
                {"session_file": str(p), "started_at": "2026-01-01 10:00:00"}
            ]
            app.open_history_detail(0)
            self.assertEqual(app.state.overlay, "detail")
            self.assertEqual(app.state.history_detail["title"], "旧成绩")

    def test_focus_loss_pauses_and_typing_resumes(self):
        from unittest.mock import patch

        cfg = Config(save_history=False).normalized()
        art = Article("失焦暂停", "abc")
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(
            console,
            cfg,
            art,
            art.text,
            0,
            1,
            backend=FakeInput(),
            library=ArticleLibrary([]),
        )
        app.handle(
            KeyEvent(1, 1.0, True, 0x41, 0, "a", "a"), 1.0
        )
        self.assertEqual(app.state.session.pos, 1)
        with patch("xinliu_tui.app.window_has_focus", return_value=True):
            app._check_focus_pause(2.5)
        self.assertFalse(app.state.paused)
        with patch("xinliu_tui.app.window_has_focus", return_value=False):
            app._check_focus_pause(3.2)
        self.assertTrue(app.state.paused)
        self.assertTrue(app.state.auto_paused)

        app.handle(
            KeyEvent(2, 3.3, True, 0x42, 0, "b", "b"), 3.3
        )
        self.assertFalse(app.state.paused)
        self.assertFalse(app.state.auto_paused)
        self.assertEqual(app.state.session.pos, 2)
        self.assertGreater(app.state.pause_total, 0)

    def test_article_setup_remembers_segment_progress(self):
        import tempfile
        from unittest.mock import patch

        from xinliu_tui.progress import get_progress

        with tempfile.TemporaryDirectory() as td:
            cfg = Config(save_history=False, data_dir=td).normalized()
            text = ("第一段内容。" * 12) + ("第二段内容。" * 12) + ("第三段内容。" * 12)
            art = Article(
                "长篇小说", text, category="book", article_id="novel-progress"
            )
            console = Console(theme=rich_theme(get_palette(cfg.theme)))
            app = App(
                console,
                cfg,
                art,
                art.text,
                0,
                1,
                backend=FakeInput(),
                library=ArticleLibrary([]),
            )
            with patch("xinliu_tui.app.save_layout"):
                app.open_article_setup(art)
                self.assertEqual(app.state.overlay, "article_setup")
                app._set_pending_size(50)
                app._start_pending_article()
                self.assertEqual(app.state.run_segment_chars, 50)
                self.assertGreater(app.state.segment_total, 1)
                saved = get_progress(cfg, "novel-progress")
                self.assertEqual(saved["index"], 0)

                app.advance()
                self.assertEqual(app.state.segment_index, 1)
                saved = get_progress(cfg, "novel-progress")
                self.assertEqual(saved["index"], 1)

                app.open_article_setup(art)
                self.assertTrue(app.state.pending_resume)
                app._start_pending_article()
                self.assertEqual(app.state.segment_index, 1)

                app.open_article_setup(art)
                app._set_pending_mode(True)
                app._start_pending_article()
                self.assertTrue(app.state.run_full)
                self.assertEqual(app.state.segment_total, 1)
                self.assertEqual(app.state.segment, art.text)

                app.open_article_setup(art)
                self.assertTrue(app.state.pending_full)
                app._set_pending_mode(False)
                self.assertTrue(app.state.pending_resume)
                app._start_pending_article()
                self.assertEqual(app.state.segment_index, 1)

    def test_prompt_drag_selection_and_ctrl_v_copy(self):
        from unittest.mock import patch

        cfg = Config(save_history=False, export_hyper=False).normalized()
        lib = ArticleLibrary([])
        art = Article("选字", "abc def")
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(
            console,
            cfg,
            art,
            art.text,
            0,
            1,
            backend=FakeInput(),
            library=lib,
        )
        build_layout(app.state, 120, 29)
        geom = app.state.prompt_geom
        x0 = geom["text_x"]
        y0 = geom["row_y0"]
        app.handle(MouseEvent(1.0, x0, y0, "down"), 1.0)
        app.handle(MouseEvent(1.1, x0 + 2, y0, "move"), 1.1)
        app.handle(MouseEvent(1.2, x0 + 2, y0, "up"), 1.2)
        self.assertEqual(app.state.selection_range(), (0, 3))

        with patch("xinliu_tui.app.copy_text", return_value=True) as copy:
            app.handle(
                KeyEvent(2, 2.0, True, 0x56, 0, "\x16", "v", ctrl=True),
                2.0,
            )
            copy.assert_called_once_with("abc")
        self.assertFalse(app._quit)

    def test_ctrl_arrows_resize_panels(self):
        from unittest.mock import patch

        cfg = Config(save_history=False).normalized()
        lib = ArticleLibrary([])
        art = lib.get("并击演示")
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(console, cfg, art, art.text, 0, 1, backend=FakeInput(), library=lib)
        build_layout(app.state, 120, 38)
        before = app.state.divider_prompt_h
        body_h = app.state.divider_body_h
        with patch("xinliu_tui.app.save_layout"):
            app.handle(KeyEvent(1, 1.0, True, 0, 0, "", "up", ctrl=True), 1.0)
            self.assertEqual(app.cfg.prompt_rows, before - 1)
            self.assertEqual(app.cfg.input_rows, body_h - (before - 1))
            app.handle(KeyEvent(2, 1.1, True, 0, 0, "", "down", ctrl=True), 1.1)
            self.assertEqual(app.cfg.prompt_rows, before)
            self.assertEqual(app.cfg.input_rows, body_h - before)

    def test_draw_random_passage(self):
        from unittest.mock import patch

        cfg = Config(save_history=False).normalized()
        cfg.random_chars = 100
        lib = ArticleLibrary([])
        art = lib.get("并击演示")
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(console, cfg, art, art.text, 0, 1, backend=FakeInput(), library=lib)
        with patch("xinliu_tui.app.save_layout"):
            app.draw_random()
        self.assertIsNone(app.state.overlay)
        self.assertTrue(app.state.article.article_id.startswith("random-"))
        self.assertGreaterEqual(len(app.state.segment), 50)
        self.assertLessEqual(len(app.state.segment), 180)

    def test_random_overlay_buttons(self):
        from unittest.mock import patch

        cfg = Config(save_history=False).normalized()
        lib = ArticleLibrary([])
        art = lib.get("并击演示")
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(console, cfg, art, art.text, 0, 1, backend=FakeInput(), library=lib)
        with patch("xinliu_tui.app.save_layout"):
            app.cfg.random_chars = 100
            app.open_random()
            self.assertEqual(app.state.overlay, "random")
            build_layout(app.state, 100, 30)
            plus = next(
                h
                for h in app.state.hits
                if h.action == "random_adjust" and h.payload == 10
            )
            app.handle(MouseEvent(1.0, plus.x0, plus.y0, "down", "left"), 1.0)
            self.assertEqual(app.cfg.random_chars, 110)
            build_layout(app.state, 100, 30)
            draw = next(h for h in app.state.hits if h.action == "random_web")
            with patch.object(app, "draw_random_web", side_effect=app.draw_random):
                app.handle(MouseEvent(2.0, draw.x0, draw.y0, "down", "left"), 2.0)
            self.assertIsNone(app.state.overlay)
            self.assertTrue(app.state.article.article_id.startswith("random-"))

    def test_web_overlay_input_and_result(self):
        from xinliu_tui.web import WebResult

        cfg = Config(save_history=False).normalized()
        lib = ArticleLibrary([])
        art = lib.get("并击演示")
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(console, cfg, art, art.text, 0, 1, backend=FakeInput(), library=lib)
        app.open_web()
        self.assertEqual(app.state.overlay, "web")
        t = 1.0
        for ch in "https://example.com":
            app.handle(KeyEvent(1, t, True, 0, 0, ch, ch), t)
            t += 0.01
        self.assertEqual(app.state.web_url, "https://example.com")
        app.handle(KeyEvent(2, t, True, 0x08, 0, "\x08", "backspace"), t)
        self.assertEqual(app.state.web_url, "https://example.co")
        web_art = Article(
            "网页标题",
            "一段网页正文。",
            category="web",
            source="https://example.com/a",
        )
        app._on_web_result(WebResult(article=web_art))
        self.assertIsNone(app.state.overlay)
        self.assertEqual(len(app.state.web_articles), 1)
        self.assertEqual(app.state.article.category, "web")
        self.assertEqual(app.state.segment, web_art.text)

    def test_f5_draws_random_and_f9_opens_settings(self):
        from unittest.mock import patch

        cfg = Config(save_history=False).normalized()
        lib = ArticleLibrary([])
        art = lib.get("并击演示")
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(console, cfg, art, art.text, 0, 1, backend=FakeInput(), library=lib)
        app.hook_active = True
        app.state.hook_active = True
        with patch.object(app, "draw_random_web") as draw:
            app.handle(KeyEvent(1, 1.0, True, 0x74, 0, "", "f5", source="hook"), 1.0)
            self.assertEqual(draw.call_count, 1)
            # A console duplicate of the same F5 must not draw twice.
            app.handle(KeyEvent(2, 1.01, True, 0x74, 0, "", "f5"), 1.01)
            self.assertEqual(draw.call_count, 1)
        app.handle(KeyEvent(3, 1.5, True, 0x78, 0, "", "f9", source="hook"), 1.5)
        self.assertEqual(app.state.overlay, "random")

    def test_random_web_result_and_fallback(self):
        from unittest.mock import patch
        from xinliu_tui.web import WebResult

        cfg = Config(save_history=False).normalized()
        lib = ArticleLibrary([])
        art = lib.get("并击演示")
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
        app = App(console, cfg, art, art.text, 0, 1, backend=FakeInput(), library=lib)
        app.open_random()
        web_art = Article(
            "网页文章", "这是网页上抓下来的一段正文。", category="web"
        )
        app._on_web_result(WebResult(article=web_art, random=True))
        self.assertIsNone(app.state.overlay)
        self.assertEqual(len(app.state.web_articles), 1)
        self.assertEqual(app.state.article.category, "web")

        app.open_random()
        with patch("xinliu_tui.app.save_layout"):
            app._on_web_result(WebResult(error="timeout", random=True))
        self.assertIsNone(app.state.overlay)
        self.assertTrue(app.state.article.article_id.startswith("random-"))

    def test_hint_dictionary_loads_from_config(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            Path(td, "test.txt").write_text(
                "一下\ty`\n我们\tUw\n", encoding="utf-8"
            )
            cfg = Config(
                save_history=False, dict_dir=td, hint_dict="test.txt"
            ).normalized()
            lib = ArticleLibrary([])
            art = lib.get("并击演示")
            console = Console(theme=rich_theme(get_palette(cfg.theme)))
            app = App(
                console, cfg, art, art.text, 0, 1, backend=FakeInput(), library=lib
            )
            self.assertEqual(app.state.hint_name, "test.txt")
            self.assertEqual(app.state.hint_words["一下"], "y`")
            from unittest.mock import patch

            with patch("xinliu_tui.app.save_layout"):
                app._toggle_hints()
            self.assertFalse(app.state.hint_enabled)

    def test_mouse_toolbar_and_article_browser(self):
        cfg = Config(save_history=False, export_hyper=False).normalized()
        lib = ArticleLibrary([])
        art = lib.get("并击演示")
        d = demo_paths()
        eng = load_engine(d.dict_path, d.map_path, [1], 8)
        console = Console(theme=rich_theme(get_palette(cfg.theme)))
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
            backend=FakeInput(),
            library=lib,
        )
        build_layout(app.state, 120, 38)
        hit = next(h for h in app.state.hits if h.action == "articles")
        app.handle(MouseEvent(1.0, hit.x0, hit.y0, "down", "left"), 1.0)
        self.assertEqual(app.state.overlay, "articles")
        self.assertTrue(app.state.articles)

        build_layout(app.state, 120, 38)
        row = next(h for h in app.state.hits if h.action == "article_open")
        app.handle(MouseEvent(1.1, row.x0, row.y0, "down", "left"), 1.1)
        self.assertEqual(app.state.overlay, "article_setup")
        build_layout(app.state, 120, 38)
        start = next(h for h in app.state.hits if h.action == "article_start")
        app.handle(MouseEvent(1.2, start.x0, start.y0, "down", "left"), 1.2)
        self.assertIsNone(app.state.overlay)
        self.assertEqual(app.state.article.title, app.state.articles[row.payload].title)


if __name__ == "__main__":
    unittest.main()
