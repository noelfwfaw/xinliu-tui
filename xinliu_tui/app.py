"""Application loop and event handling."""

from __future__ import annotations

from datetime import datetime
import json
import logging
import os
from pathlib import Path
import random
import time

from rich.console import Console
from rich.cells import cell_len

from .articles import (
    Article,
    ArticleLibrary,
    SEGMENT_SIZES,
    closest_segment_size,
    normalize_text,
    random_passage,
)
from .chords import ChordTracker
from .clipboard import copy_text
from .config import Config, load_saved_window, save_layout
from .dicts import DEFAULT_DICT_DIR, HintDict, code_hint, discover_dict_files
from .events import KeyEvent, MouseEvent, ResizeEvent, is_printable_char
from .focus import window_has_focus
from .history import build_record, index_entry, load_index, load_totals, save_session
from .input.base import FakeInput, InputBackend, InputUnavailable
from .progress import article_key, get_progress, progress_index, save_progress
from .render import build_layout
from .screen import AnsiScreen
from .schemes.engine import CodeInputEngine, EngineResult
from .state import AppState
from .themes import get_palette
from .typing import TypingSession
from .web import WebFetcher, WebResult


class App:
    def __init__(
        self,
        console: Console,
        cfg: Config,
        article: Article,
        segment: str,
        segment_index: int,
        segment_total: int,
        *,
        engine: CodeInputEngine | None = None,
        mode: str = "direct",
        scheme_name: str = "direct",
        backend: InputBackend | None = None,
        library: ArticleLibrary | None = None,
        hook=None,
        chord_map=None,
    ):
        self.console = console
        self.cfg = cfg
        self.library = library
        self.log = logging.getLogger("xinliu")
        self.palette = get_palette(cfg.theme)
        self.backend = backend
        self.hook = hook
        self.chord_map = chord_map
        self.hook_active = False
        self._ime_group: list[str] = []
        self._ime_group_last = 0.0
        self._ime_words = 0
        self._ime_chars = 0
        self._ime_gap = cfg.ime_word_gap_ms / 1000.0
        input_name = "simulated" if isinstance(backend, FakeInput) else (
            "fallback" if getattr(backend, "synthetic", False) else (
                "windows+hook" if hook is not None else "windows"
            )
        )
        self.state = AppState(
            article=article,
            segment=segment,
            segment_index=segment_index,
            segment_total=segment_total,
            session=TypingSession(target=segment),
            tracker=ChordTracker(cfg.chord_gap_ms, cfg.chord_max_span_ms),
            config=cfg,
            palette=self.palette,
            mode=mode,
            scheme_name=scheme_name,
            engine=engine,
            input_name=input_name,
            words_available=engine is not None or hook is not None,
        )
        # 并击/码表模式先按“击”显示；refresh_stats 会在 hook 启动失败时改回键。
        self.state.session.stroke_based = engine is not None or hook is not None
        self.state.library_articles = library.list() if library is not None else []
        self._rng = random.Random()
        self.web = WebFetcher()
        self.state.history_totals = load_totals(self.cfg)
        if self.cfg.save_history:
            self.state.history = load_index(self.cfg)
        self.dict_dir = (
            Path(self.cfg.dict_dir) if self.cfg.dict_dir else DEFAULT_DICT_DIR
        )
        self.state.dict_dir = str(self.dict_dir)
        self.state.hint_enabled = self.cfg.hint_enabled
        self._reload_dict_files()
        self._load_startup_dict()
        self._quit = False
        self._saved = False
        self._last_render = 0.0
        self._pending_width = 0
        self._pending_height = 0
        self._last_click_t = 0.0
        self._last_click_xy = (-1, -1)
        self._last_saved_size: tuple[int, int] | None = None
        self._last_size_check = 0.0
        self._last_focus_check = 0.0
        self._last_focus: bool | None = None
        self._force_redraw = False
        self._fkey_t: dict[str, float] = {}
        self._ime_visual_last = 0.0
        self._ime_visual_start = 0.0

    # -- public --------------------------------------------------------
    def run(self) -> None:
        if self.backend is None:
            raise InputUnavailable("no input backend")
        if hasattr(self.backend, "start"):
            self.backend.start()
        if self.hook is not None:
            self.hook_active = self.hook.start()
            self.state.hook_active = self.hook_active
            if self.hook_active:
                self.state.input_name = "windows+hook"
                self.log.info("low-level keyboard hook active")
            else:
                self.state.input_name = "windows"
                self.state.set_message(
                    "键位 hook 启动失败，将退化为文本模式（无并击数据）", 8.0
                )
                self.log.warning("keyboard hook failed: %s", self.hook.error)
        saved_window = load_saved_window()
        if (
            saved_window is not None
            and not os.environ.get("WT_SESSION")
            and hasattr(self.backend, "restore_size")
        ):
            if self.backend.size() != saved_window:
                if self.backend.restore_size(*saved_window):
                    self.log.info(
                        "restored window size %sx%s", *saved_window
                    )
                else:
                    self.log.info(
                        "could not restore window size %sx%s", *saved_window
                    )
        width, height = self.backend.size()
        self._pending_width, self._pending_height = width, height
        self.log.info(
            "start mode=%s scheme=%s size=%sx%s article=%r target_len=%s",
            self.state.mode,
            self.state.scheme_name,
            width,
            height,
            self.state.article.title,
            len(self.state.segment),
        )
        screen = AnsiScreen(self.console)
        render_width = max(20, width - 1)
        layout = build_layout(self.state, render_width, height)
        try:
            screen.start()
            screen.update(layout, render_width, height)
            self._last_render = time.perf_counter()
            while not self._quit:
                events = self.backend.poll(timeout=0.02)
                now = time.perf_counter()
                if self.hook_active and self.hook is not None:
                    events = self.hook.poll() + events
                self.state.tick(now)
                expired = self.state.tracker.expire(now, self.cfg.stroke_timeout_ms)
                if expired is not None:
                    self.log.warning(
                        "stroke timeout: keys=%s span=%.1fms hold=%.1fms",
                        expired.keys_text,
                        expired.span_ms,
                        expired.hold_ms,
                    )
                    self._on_stroke(expired, now)
                if (
                    self.state.engine is not None
                    and not self.state.paused
                    and not self.state.finished
                    and self.state.overlay is None
                    and not self.state.tracker.busy
                ):
                    auto = self.state.engine.tick(now)
                    if auto is not None and auto.committed:
                        self.log.debug(
                            "auto-commit code=%r word=%r pos=%s/%s",
                            auto.code,
                            auto.committed,
                            self.state.session.pos,
                            self.state.session.target_len,
                        )
                        self._apply_engine(auto, now)
                for ev in events:
                    self.handle(ev, now)
                self._check_focus_pause(now)
                if (
                    self._ime_group
                    and not self.state.finished
                    and now - self._ime_group_last > self._ime_gap
                ):
                    # Close the word as soon as the commit burst stops, so the
                    # live 打词 counter updates without waiting for the next
                    # keystroke.
                    self._flush_ime_group()
                    self.state._dirty = True
                if self.state.finished and not self._saved:
                    self.save(auto=True)
                web_result = self.web.poll()
                if web_result is not None:
                    self._on_web_result(web_result)
                # Some Windows Terminal builds resize the host window without
                # delivering a console resize event.  Poll the size so the
                # layout follows the window even before the next keystroke.
                if now - self._last_size_check >= 0.4:
                    self._last_size_check = now
                    w, h = self.backend.size()
                    if (w, h) != (self._pending_width, self._pending_height):
                        self._pending_width, self._pending_height = w, h
                        self._last_saved_size = (w, h)
                        save_layout(self.cfg, (w, h))
                        self.state._dirty = True
                # Redraw on real state changes, plus a slow timer tick for
                # elapsed time.  The screen renderer diffs rows, so a change
                # to the prompt does not repaint the entire frame.
                timer_due = (
                    now - self._last_render > 1.0
                    and self.state.session.first_key_t is not None
                    and not self.state.finished
                    and not self.state.paused
                    and self.state.overlay is None
                )
                min_interval = 1.0 / max(1, self.cfg.refresh_hz)
                recent_ime = (
                    self._ime_visual_last > 0
                    and now - self._ime_visual_last < 0.03
                )
                long_burst = (
                    self._ime_visual_start > 0
                    and now - self._ime_visual_start >= 0.15
                )
                ime_burst = recent_ime and not long_burst
                urgent = (
                    self._ime_visual_last > 0
                    and not recent_ime
                    and self.state._dirty
                )
                dirty = (
                    (self.state._dirty or timer_due)
                    and not ime_burst
                    and (urgent or now - self._last_render >= min_interval)
                )
                if dirty:
                    w, h = self.backend.size()
                    if (w, h) != (self._pending_width, self._pending_height):
                        self._pending_width, self._pending_height = w, h
                    if self._force_redraw:
                        screen.invalidate()
                        self._force_redraw = False
                        self.state._dirty = True
                    render_w = max(20, self._pending_width - 1)
                    layout = build_layout(
                        self.state, render_w, self._pending_height
                    )
                    self.state._dirty = False
                    self._last_render = now
                    screen.update(layout, render_w, self._pending_height)
                    if urgent:
                        self._ime_visual_last = 0.0
                        self._ime_visual_start = 0.0
        finally:
            try:
                if self._pending_width and self._pending_height:
                    save_layout(
                        self.cfg,
                        (self._pending_width, self._pending_height),
                    )
            except Exception:
                pass
            try:
                if self.hook is not None:
                    self.hook.stop()
            finally:
                try:
                    self.backend.close()
                finally:
                    screen.stop()
        self._print_exit()

    def close(self) -> None:
        if not self.state.finished:
            self._remember_progress(self.state.segment_index)
        self._quit = True

    # -- events --------------------------------------------------------
    def handle(self, ev: KeyEvent | MouseEvent | ResizeEvent, now: float) -> None:
        if isinstance(ev, ResizeEvent):
            self._pending_width = ev.width
            self._pending_height = ev.height
            if (ev.width, ev.height) != self._last_saved_size:
                self._last_saved_size = (ev.width, ev.height)
                save_layout(self.cfg, self._last_saved_size)
            self.state._dirty = True
            return
        if isinstance(ev, MouseEvent):
            self._mouse(ev, now)
            return
        if ev.down and not ev.repeat and self._is_typing_activity(ev):
            self.state.last_activity = ev.t
            if (
                self.state.paused
                and self.state.auto_paused
                and self.state.overlay is None
            ):
                self.resume(now)
        if ev.source == "hook":
            if ev.down and not ev.repeat and ev.key in (
                "f1",
                "f2",
                "f3",
                "f4",
                "f5",
                "f6",
                "f7",
                "f9",
            ):
                self._global(ev, now)
                return
            if ev.down and ev.ctrl and ev.key in ("c", "v"):
                self._global(ev, now)
                return
            if (
                self.state.overlay is None
                and not self.state.paused
                and not self.state.finished
            ):
                if (
                    ev.down
                    and not ev.ctrl
                    and not ev.alt
                    and self.state.selection_range() is not None
                ):
                    self.state.clear_selection()
                    self.state._dirty = True
                self._handle_hook_key(ev, now)
            return
        if self.state.overlay == "web":
            self._web_key(ev)
            return
        web_mode = getattr(self.state.article, "category", "") == "web"
        self.log.debug(
            "key %s key=%s char=%r repeat=%s ctrl=%s alt=%s injected=%s",
            "down" if ev.down else "up",
            ev.key,
            "" if web_mode else ev.char,
            ev.repeat,
            ev.ctrl,
            ev.alt,
            ev.injected,
        )
        self.state.raw_events.append(ev)
        # An IME / SendInput has already turned a chord into committed text.
        # Wide characters are also IME output: a physical keyboard cannot
        # produce them as a single key event.  Keeping them out of the tracker
        # avoids a dead held key and lets direct mode accept the text.
        if ev.injected or (
            ev.down
            and ev.char
            and not ev.char.isascii()
            and is_printable_char(ev.char)
            and not ev.ctrl
            and not ev.alt
        ):
            self._handle_ime_text(ev, now)
            return
        if ev.down and not ev.repeat:
            self.state.ime_warning = False
        if self._global(ev, now):
            return
        if (
            ev.down
            and not ev.ctrl
            and not ev.alt
            and self.state.selection_range() is not None
        ):
            self.state.clear_selection()
            self.state._dirty = True
        if self.state.finished and self.state.overlay is None:
            # Keep the finished text stable; F2/Tab/Ctrl+R still work above.
            return
        if self.state.overlay in ("help", "chords", "detail"):
            return
        if self.state.overlay == "article_setup":
            self._article_setup_key(ev)
            return
        if self.state.overlay == "history":
            self._history_key(ev)
            return
        if self.state.overlay == "articles":
            self._articles_key(ev)
            return
        if self.state.overlay == "results":
            self._results_key(ev, now)
            return
        if self.state.overlay == "random":
            self._random_key(ev)
            return
        if self.state.overlay == "dicts":
            self._dicts_key(ev)
            return
        if self.state.paused:
            return
        if ev.key in ("shift", "ctrl", "alt", "win", "capslock", "numlock", "menu"):
            return
        if self.hook_active:
            # Physical keys come from the hook thread; the console only
            # supplies text edits and committed characters here.
            self._console_text_key(ev, now)
            return

        # Count every typing key exactly once, before any mode-specific logic.
        if ev.down and not ev.repeat and not ev.ctrl and not ev.alt:
            self.state.session.note_key(ev.key, ev.t)

        # Candidate selection / commit / edit keys are handled immediately and
        # must not become part of a chord.
        if self._is_consumed_code_key(ev, now):
            return
        stroke = self.state.tracker.feed(ev)
        if stroke is not None:
            self._on_stroke(stroke, now)

        if ev.down and not ev.repeat and not ev.ctrl and not ev.alt:
            self._typing_key(ev, now)

    def _handle_hook_key(self, ev: KeyEvent, now: float) -> None:
        if ev.key in ("f1", "f2", "f3", "f4", "f5", "f6", "f7", "f9"):
            if ev.down and not ev.repeat:
                self._global(ev, now)
            return
        if ev.injected or ev.is_modifier or ev.repeat or ev.ctrl or ev.alt:
            return
        if ev.down:
            if self.state.hook_warning:
                self.state.hook_warning = False
                self.state.text_only = False
                self.state.session.text_only = False
            self.state.session.note_key(ev.key, ev.t)
        stroke = self.state.tracker.feed(ev)
        if stroke is not None:
            self._on_stroke(stroke, now)

    def _console_text_key(self, ev: KeyEvent, now: float) -> None:
        if not ev.down or ev.repeat or ev.ctrl or ev.alt:
            return
        if self.state.engine is not None:
            # Built-in code mode is not the external-IME path; hook strokes
            # produce text there.
            return
        if ev.key == "backspace":
            self._flush_ime_group()
            self.state.session.backspace(ev.t)
            self.state._dirty = True
            return
        if ev.key == "enter":
            self._flush_ime_group()
            self.state.session.enter(ev.t)
            self._after_char()
            return
        if ev.char and is_printable_char(ev.char):
            self.state.session.type_char(ev.char, ev.t, via="console")
            self._after_char()

    def _flush_ime_group(self) -> None:
        if self._ime_group:
            web = getattr(self.state.article, "category", "") == "web"
            self.log.debug(
                "ime group size=%s text=%s",
                len(self._ime_group),
                "" if web else "".join(self._ime_group),
            )
        if len(self._ime_group) >= 2:
            self._ime_words += 1
            self._ime_chars += len(self._ime_group)
            self.state.session.daci_override = self._ime_words
            self.state.session.daci_chars_override = self._ime_chars
        self._ime_group.clear()
        self.state.session.daci_override = self._ime_words
        self.state.session.daci_chars_override = self._ime_chars

    def _handle_ime_text(self, ev: KeyEvent, now: float) -> None:
        if not ev.down or not ev.char or not is_printable_char(ev.char):
            return
        if self.state.selection_range() is not None:
            self.state.clear_selection()
            self.state._dirty = True
        if not self._ime_visual_start or ev.t - self._ime_visual_last > 0.12:
            self._ime_visual_start = ev.t
        self._ime_visual_last = ev.t
        if self.state.engine is None:
            gap = ev.t - self._ime_group_last if self._ime_group else 0.0
            if self._ime_group and gap > self._ime_gap:
                self._flush_ime_group()
            self._ime_group.append(ev.char)
            self._ime_group_last = ev.t
            self.state.words_available = True
            web = getattr(self.state.article, "category", "") == "web"
            self.log.debug(
                "ime char=%r gap=%.0fms group=%s",
                "" if web else ev.char,
                gap * 1000.0,
                len(self._ime_group),
            )
        if not self.hook_active:
            self.state.text_only = True
            self.state.session.text_only = True
            if self.state.engine is not None:
                self.state.ime_warning = True
                self.state.set_message(
                    "输入法正在注入字符：请退出速录宝/切英文，内置码表需要物理键",
                    8.0,
                )
        else:
            # If text keeps arriving while the hook has seen no physical key,
            # the IME is probably blocking the low-level hook.  Be honest
            # instead of showing fabricated chord statistics.
            if self.state.session.key_presses == 0:
                self.state.hook_warning = True
                self.state.text_only = True
                self.state.session.text_only = True
        # With the hook active, physical keys already supply the chord data;
        # the injected character is just the committed text.
        self.state.session.type_text(ev.char, ev.t, via="ime")
        self._after_char()

    def _global(self, ev: KeyEvent, now: float) -> bool:
        if not ev.down or ev.repeat:
            return False
        key = ev.key
        if key in ("f1", "f2", "f3", "f4", "f5", "f6", "f7", "f9"):
            # The hook and the console can deliver the same function key.
            # Handle the first and ignore the duplicate within 200 ms.
            if now - self._fkey_t.get(key, -99.0) < 0.2:
                return True
            self._fkey_t[key] = now
        selection = self.state.selection_range()
        if ev.ctrl and key in ("c", "v"):
            if selection is not None:
                self._copy_selection()
            elif key == "v":
                self.state.set_message("先拖动选择跟打区的字词，再按 Ctrl+V 复制")
            else:
                self.request_quit()
            return True
        if key == "esc":
            if self.state.overlay is None and selection is not None:
                self.state.clear_selection()
                self.state.set_message("已取消选择")
                self.state._dirty = True
                return True
            if self.state.overlay == "results":
                self.request_quit()
            elif self.state.overlay is not None:
                self.state.overlay = None
            elif self.state.paused:
                self.resume(now)
            else:
                self.request_quit()
            self.state._dirty = True
            return True
        if key == "f1":
            self.state.overlay = None if self.state.overlay == "help" else "help"
            self.state._dirty = True
            return True
        if key == "f3":
            self.toggle_history()
            return True
        if key == "f4":
            self.toggle_articles()
            return True
        if key == "f5":
            self.draw_random_web()
            return True
        if key == "f6":
            self.open_web()
            return True
        if key == "f7":
            self.open_dicts()
            return True
        if key == "f9":
            self.open_random()
            return True
        if key == "f2":
            self.advance()
            return True
        if key == "tab":
            self.restart()
            return True
        if key in ("up", "down") and ev.ctrl:
            # Divider: Ctrl+↑ shrinks 跟打 / grows 输入; Ctrl+↓ the reverse.
            self._adjust_split(-1 if key == "up" else 1)
            return True
        if key == "r" and ev.ctrl:
            self.restart()
            return True
        if key == "p" and ev.ctrl:
            if self.state.paused:
                self.resume(now)
            else:
                self.pause(now)
            return True
        if key == "s" and ev.ctrl:
            self.save(auto=False)
            return True
        if key == "l" and ev.ctrl:
            self._force_redraw = True
            self.state._dirty = True
            return True
        if key == "backspace" and ev.ctrl:
            if self.state.engine is not None:
                self.state.engine.cancel()
            self.state.tracker.reset_current()
            self.state.set_message("已清空编码")
            return True
        if (key == "q" and ev.ctrl) or (key == "c" and ev.ctrl):
            self.request_quit()
            return True
        return False

    def request_quit(self) -> None:
        if self.state.session.pos and not self._saved:
            self.save(auto=True)
        if not self.state.finished:
            self._remember_progress(self.state.segment_index)
        self._quit = True

    def open_history_detail(self, index: int) -> None:
        if not (0 <= index < len(self.state.history)):
            return
        row = self.state.history[index]
        record: dict = dict(row)
        path = row.get("session_file")
        if path:
            try:
                loaded = json.loads(Path(path).read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    record = loaded
            except (OSError, ValueError):
                pass
        if not path and self.state.result_record:
            current = self.state.result_record
            if current.get("started_at") == row.get("started_at"):
                record = current
        self.state.history_detail = record
        self.state.overlay = "detail"
        self.state._dirty = True

    def toggle_history(self) -> None:
        if self.state.overlay == "history":
            self.state.overlay = None
        else:
            self.state.history = load_index(self.cfg)
            self.state.history_totals = load_totals(self.cfg)
            self.state.history_offset = 0
            self.state.overlay = "history"
        self.state._dirty = True

    def open_random(self) -> None:
        if not self.state.library_articles:
            self.state.set_message("文章库为空")
            return
        opening = self.state.overlay != "random"
        self.state.overlay = "random" if opening else None
        if opening:
            self.state.random_status = ""
        self.state._dirty = True

    def _random_adjust(self, delta: int) -> None:
        self.cfg.random_chars = max(20, min(5000, self.cfg.random_chars + delta))
        save_layout(self.cfg)
        self.state._dirty = True

    def _random_key(self, ev: KeyEvent) -> None:
        if not ev.down or ev.repeat:
            return
        key = ev.key
        if key == "esc":
            self.state.overlay = None
            self.state._dirty = True
        elif key == "enter":
            self.draw_random_web()
        elif key in ("left", "right", "up", "down"):
            step = {
                "left": -10,
                "right": 10,
                "down": -50,
                "up": 50,
            }[key]
            self._random_adjust(step)

    def draw_random(self) -> None:
        picked = random_passage(
            self.state.library_articles + self.state.web_articles,
            self.cfg.random_chars,
            self._rng,
        )
        if picked is None:
            self.state.set_message("没有足够长的文章")
            return
        source, text = picked
        article = Article(
            title=f"{source.title} · 随机{len(text)}字",
            text=text,
            source=source.source,
            category="random",
            article_id=f"random-{int(time.time() * 1000)}",
        )
        self.state.overlay = None
        self.load_passage(article, text)
        save_layout(self.cfg)

    def draw_random_web(self) -> None:
        if self.web.busy:
            self.state.random_status = "已有抓取任务在运行"
            self.state.set_message("已有抓取任务在运行", 3.0)
            self.state._dirty = True
            return
        self.state.random_status = "正在网上抓取…"
        self.state.set_message("正在网上随机抓取…", 12.0)
        self.state._dirty = True
        if not self.web.start_random(self.cfg.random_chars):
            self.state.random_status = "已有抓取任务在运行"
            self.state.set_message("已有抓取任务在运行", 3.0)
            self.state._dirty = True

    def load_passage(self, article: Article, text: str) -> None:
        if not text.strip():
            self.state.set_message("文段为空")
            return
        self.state.article = article
        self.state.segment_total = 1
        self.state.segment_offset = 0
        self.state.run_full = True
        self.state.run_segment_chars = 0
        self.state.progress_key = ""
        self.state.reset_run(text, 0)
        self.state.segment_offset = 0
        self.state.run_full = True
        self.state.run_segment_chars = 0
        self.state.progress_key = ""
        self._reset_ime_group()
        self.state.started_wall = time.time()
        self.state.started_perf = time.perf_counter()
        self.state.now = self.state.started_perf
        self._saved = False
        self.state.set_message(f"随机文段：{len(text)} 字")

    def open_web(self) -> None:
        self.state.overlay = None if self.state.overlay == "web" else "web"
        if self.state.overlay == "web" and not self.state.web_status:
            self.state.web_status = "输入或粘贴文章链接，Enter 抓取"
        self.state._dirty = True

    def _web_key(self, ev: KeyEvent) -> None:
        if not ev.down:
            return
        key = ev.key
        if key == "esc":
            self.state.overlay = None
        elif key == "enter":
            self._web_fetch()
            return
        elif key == "backspace":
            self.state.web_url = self.state.web_url[:-1]
        elif ev.ctrl and key == "u":
            self.state.web_url = ""
        elif (
            ev.char
            and is_printable_char(ev.char)
            and not ev.ctrl
            and not ev.alt
            and len(self.state.web_url) < 2000
        ):
            self.state.web_url += ev.char
        self.state._dirty = True

    def _web_fetch(self) -> None:
        if self.web.busy:
            return
        url = self.state.web_url.strip()
        if not url:
            self.state.web_status = "请先输入链接"
            self.state._dirty = True
            return
        if not url.lower().startswith(("http://", "https://")):
            url = "https://" + url
            self.state.web_url = url
        self.state.web_busy = True
        self.state.web_status = "抓取中…"
        self.state._dirty = True
        if not self.web.start(url, 10.0):
            self.state.web_busy = False
            self.state.web_status = "已有抓取任务在运行"

    def _on_web_result(self, result: WebResult) -> None:
        self.state.web_busy = False
        if result.random:
            if result.error or result.article is None:
                self.state.random_status = f"联网失败：{result.error or '未知错误'}"[:120]
                self.log.info("web random failed: %s", result.error)
                self.draw_random()
                self.state.set_message("联网抓取失败，已改用本地文章")
                return
            article = result.article
            self.state.web_articles.insert(0, article)
            del self.state.web_articles[20:]
            self.state.random_status = f"已抓取 {len(article.text)} 字"
            self.state.overlay = None
            self._start_web_passage(article)
            return
        if result.error or result.article is None:
            self.state.web_status = f"抓取失败：{result.error or '未知错误'}"[:240]
            self.state._dirty = True
            return
        article = result.article
        self.state.web_articles.insert(0, article)
        del self.state.web_articles[20:]
        self.state.web_status = f"已抓取 {len(article.text)} 字"
        self.state._dirty = True
        if self.state.overlay == "web":
            self.state.overlay = None
            self._start_web_passage(article)
        else:
            self.state.set_message(
                f"网络文章已加入本次随机池：{article.title}"[:60]
            )

    def _start_web_passage(self, article: Article) -> None:
        picked = random_passage([article], self.cfg.random_chars, self._rng)
        if picked is None:
            self.state.set_message("网页没有可用正文")
            return
        source, text = picked
        passage = Article(
            title=f"{source.title} · 网页随机{len(text)}字",
            text=text,
            source=source.source,
            category="web",
            article_id=f"web-{int(time.time() * 1000)}",
        )
        self.load_passage(passage, text)
        self.log.info(
            "web passage len=%s title=%r",
            len(text),
            source.title[:60],
        )
        self.state.set_message(f"网页随机文段：{len(text)} 字（未保存）")

    def _reload_dict_files(self) -> None:
        files = [str(p) for p in discover_dict_files(self.dict_dir)]
        self.state.dict_files = files
        if self.state.dict_cursor >= len(files):
            self.state.dict_cursor = max(0, len(files) - 1)

    def _load_startup_dict(self) -> None:
        files = self.state.dict_files
        if not files:
            return
        selected: str | None = None
        wanted = self.cfg.hint_dict.strip()
        if wanted:
            p = Path(wanted)
            if p.is_file():
                selected = str(p)
            else:
                q = self.dict_dir / p.name
                if q.is_file():
                    selected = str(q)
        if selected is None:
            preferred = self.dict_dir / "kongmingmas.txt"
            if preferred.is_file():
                selected = str(preferred)
        if selected is None and len(files) == 1:
            selected = files[0]
        if selected is not None:
            self._load_hint_dict(selected, remember=False)

    def _load_hint_dict(self, path: str, remember: bool = True) -> bool:
        try:
            hint = HintDict.load(path)
        except Exception as exc:  # noqa: BLE001 - show the file error
            self.state.set_message(f"词库加载失败：{exc}"[:80])
            return False
        if not hint.words:
            self.state.set_message("词库为空")
            return False
        self.state.hint_words = hint.words
        self.state.hint_max_len = hint.max_len
        self.state.hint_name = hint.name
        if remember:
            p = Path(path).resolve()
            try:
                p.relative_to(self.dict_dir.resolve())
                self.cfg.hint_dict = p.name
            except ValueError:
                self.cfg.hint_dict = str(p)
            self.cfg.hint_enabled = self.state.hint_enabled
            save_layout(self.cfg)
        self.state.set_message(f"词库：{hint.name}（{len(hint.words)} 词）")
        self.state._dirty = True
        return True

    def open_dicts(self) -> None:
        if self.state.overlay == "dicts":
            self.state.overlay = None
            self.state._dirty = True
            return
        self._reload_dict_files()
        if not self.state.dict_files:
            self.state.set_message(f"词库目录为空：{self.dict_dir}")
            return
        cursor = 0
        for i, path in enumerate(self.state.dict_files):
            if Path(path).name == self.state.hint_name:
                cursor = i
                break
        self.state.dict_cursor = cursor
        self.state.overlay = "dicts"
        self.state._dirty = True

    def _dicts_key(self, ev: KeyEvent) -> None:
        if not ev.down or ev.repeat:
            return
        key = ev.key
        files = self.state.dict_files
        if key == "esc":
            self.state.overlay = None
        elif key in ("up", "down") and files:
            step = -1 if key == "up" else 1
            self.state.dict_cursor = max(
                0, min(len(files) - 1, self.state.dict_cursor + step)
            )
        elif key == "enter" and files:
            index = self.state.dict_cursor
            if 0 <= index < len(files):
                self._load_hint_dict(files[index])
                self.state.overlay = None
        elif key == "h":
            self._toggle_hints()
        self.state._dirty = True

    def _toggle_hints(self) -> None:
        self.state.hint_enabled = not self.state.hint_enabled
        self.cfg.hint_enabled = self.state.hint_enabled
        save_layout(self.cfg)
        self.state.set_message(
            "编码提示：开" if self.state.hint_enabled else "编码提示：关"
        )
        self.state._dirty = True

    def _load_dict_at(self, index: int) -> None:
        files = self.state.dict_files
        if 0 <= index < len(files):
            self._load_hint_dict(files[index])
            self.state.overlay = None
            self.state._dirty = True

    def open_articles(self) -> None:
        if self.state.overlay == "articles":
            self.state.overlay = None
            self.state._dirty = True
            return
        if not self.library:
            self.state.set_message("没有文章库")
            return
        arts = self.library.list()
        self.state.articles = arts
        cursor = 0
        for i, art in enumerate(arts):
            if (
                art.article_id == self.state.article.article_id
                or art.title == self.state.article.title
            ):
                cursor = i
                break
        self.state.article_cursor = cursor
        self.state.article_scroll = max(0, cursor - 3)
        self.state.overlay = "articles"
        self.state._dirty = True

    def toggle_articles(self) -> None:
        self.open_articles()

    def _article_setup_key(self, ev: KeyEvent) -> None:
        if not ev.down or ev.repeat:
            return
        key = ev.key
        if key in ("left", "h", "pageup"):
            self._step_pending_size(-1)
        elif key in ("right", "l", "pagedown"):
            self._step_pending_size(1)
        elif key in ("up", "down"):
            self._set_pending_mode(not self.state.pending_full)
        elif key == "f":
            self._set_pending_mode(True)
        elif key == "g":
            self._set_pending_mode(False)
        elif key == "r":
            self._toggle_pending_resume()
        elif key in ("enter", "space"):
            self._start_pending_article()
        else:
            return
        self.state._dirty = True

    def _articles_key(self, ev: KeyEvent) -> None:
        if not ev.down or ev.repeat:
            return
        key = ev.key
        total = len(self.state.articles)
        if not total:
            return
        if key in ("up", "k"):
            self.state.article_cursor -= 1
        elif key in ("down", "j"):
            self.state.article_cursor += 1
        elif key in ("pageup", "h"):
            self.state.article_cursor -= 8
        elif key in ("pagedown", "l"):
            self.state.article_cursor += 8
        elif key == "home":
            self.state.article_cursor = 0
        elif key == "end":
            self.state.article_cursor = total - 1
        elif key in ("enter", "space"):
            self._load_article_at(self.state.article_cursor)
            return
        else:
            return
        self.state.article_cursor = max(0, min(total - 1, self.state.article_cursor))
        self.state._dirty = True

    def _history_key(self, ev: KeyEvent) -> None:
        if not ev.down or ev.repeat:
            return
        if ev.key in ("up", "k"):
            self.state.history_offset -= 1
        elif ev.key in ("down", "j"):
            self.state.history_offset += 1
        elif ev.key == "pageup":
            self.state.history_offset -= 5
        elif ev.key == "pagedown":
            self.state.history_offset += 5
        elif ev.key == "home":
            self.state.history_offset = 0
        else:
            return
        self.state.history_offset = max(0, min(len(self.state.history) - 1, self.state.history_offset))
        self.state._dirty = True

    def _results_key(self, ev: KeyEvent, now: float) -> None:
        if not ev.down or ev.repeat:
            return
        if ev.key == "r":
            self.restart()
        elif ev.key == "n":
            self.advance()
        elif ev.key == "h":
            self.toggle_history()
        elif ev.key == "s":
            self.save(auto=False)
        elif ev.key == "f1":
            self.state.overlay = "help"
        self.state._dirty = True

    # -- mouse ---------------------------------------------------------
    def _prompt_char_at(self, x: int, y: int) -> int | None:
        """Map a screen cell inside the prompt panel to a segment index."""
        geom = self.state.prompt_geom
        if not geom:
            return None
        rows = geom.get("rows") or []
        row = y - int(geom.get("row_y0", -1))
        if row < 0 or row >= len(rows):
            return None
        span = rows[row]
        if span is None:
            return None
        start, end = span
        if start >= end:
            return start
        offset = x - int(geom.get("text_x", 0))
        if offset < 0:
            return start
        used = 0
        text = self.state.segment
        for i in range(start, min(end, len(text))):
            shown = "·" if text[i] == " " else text[i]
            width = max(1, cell_len(shown))
            if offset < used + width:
                return i
            used += width
        return min(end, len(text)) - 1

    def _copy_selection(self) -> bool:
        selection = self.state.selection_range()
        if selection is None:
            self.state.set_message("先拖动选择跟打区的字词")
            return False
        start, end = selection
        text = self.state.segment[start:end]
        if copy_text(text):
            self.state.set_message(f"已复制 {len(text)} 字到剪贴板")
            return True
        self.state.set_message("复制失败：无法访问剪贴板")
        return False

    def _mouse(self, ev: MouseEvent, now: float) -> None:
        if ev.action != "move":
            self.log.debug(
                "mouse %s button=%s x=%s y=%s wheel=%s",
                ev.action,
                ev.button,
                ev.x,
                ev.y,
                ev.wheel,
            )
        if ev.action == "wheel":
            step = -1 if ev.wheel > 0 else 1
            if self.state.overlay == "articles":
                total = len(self.state.articles)
                if total:
                    self.state.article_cursor = max(
                        0, min(total - 1, self.state.article_cursor + step)
                    )
                    self.state._dirty = True
            elif self.state.overlay == "history":
                self.state.history_offset = max(
                    0,
                    min(len(self.state.history) - 1, self.state.history_offset + step * 3),
                )
                self.state._dirty = True
            elif self.state.overlay in (None, "results"):
                self.state.prompt_scroll = max(
                    -500, min(500, self.state.prompt_scroll + step)
                )
                self.state._dirty = True
            return
        if ev.action == "move":
            if self.state.dragging_divider:
                self._drag_split(ev.y)
            elif self.state.selecting:
                index = self._prompt_char_at(ev.x, ev.y)
                if index is not None and index != self.state.selection_focus:
                    self.state.selection_focus = index
                    self.state._dirty = True
            return
        if ev.action == "up":
            if self.state.dragging_divider:
                self.state.dragging_divider = False
                save_layout(self.cfg)
                self.state.set_message(
                    f"跟打框 {self.state.divider_prompt_h} 行 / "
                    f"输入框 {self.state.divider_body_h - self.state.divider_prompt_h} 行"
                )
                self.state._dirty = True
            elif self.state.selecting:
                self.state.selecting = False
                if self.state.selection_range() is None:
                    # A plain click (no drag) keeps the old click-to-recenter.
                    self.state.clear_selection()
                    if self.state.prompt_scroll:
                        self.state.prompt_scroll = 0
                        self.state._dirty = True
                else:
                    self.state.set_message(
                        f"已选 {self.state.selection_range()[1] - self.state.selection_range()[0]} 字 · Ctrl+C / Ctrl+V 复制"
                    )
            return
        if ev.action != "down" or ev.button != "left":
            return
        # Windows may deliver a second down for a double-click; do not run
        # the same button twice and accidentally load two overlays.
        if (
            now - self._last_click_t < 0.25
            and abs(ev.x - self._last_click_xy[0]) <= 1
            and abs(ev.y - self._last_click_xy[1]) <= 1
        ):
            return
        self._last_click_t = now
        self._last_click_xy = (ev.x, ev.y)
        if (
            self.state.overlay is None
            and (not self.state.paused or self.state.auto_paused)
        ):
            index = self._prompt_char_at(ev.x, ev.y)
            if index is not None:
                self.state.selection_anchor = index
                self.state.selection_focus = index
                self.state.selecting = True
                self.state._dirty = True
                return
        if self.state.selection_anchor is not None:
            self.state.clear_selection()
            self.state._dirty = True
        hit = self._hit_at(ev.x, ev.y)
        self.log.debug(
            "mouse hit=%s action=%s x=%s y=%s",
            hit is not None,
            getattr(hit, "action", None),
            ev.x,
            ev.y,
        )
        if hit is not None and hit.action == "resize_split":
            # Start dragging the divider between 跟打 and 输入.
            self.state.dragging_divider = True
            self.state.drag_start_y = ev.y
            self.state.drag_start_prompt = int(hit.payload or self.state.divider_prompt_h)
            self.state._dirty = True
            return
        if hit is not None:
            self._activate_hit(hit, now)

    def _drag_split(self, y: int) -> None:
        body_h = self.state.divider_body_h
        if body_h <= 0:
            return
        prompt = self.state.drag_start_prompt + (y - self.state.drag_start_y)
        prompt = max(6, min(prompt, body_h - 3))
        attempt = body_h - prompt
        self.cfg.prompt_rows = prompt
        self.cfg.input_rows = attempt
        self.state.divider_prompt_h = prompt
        self.state._dirty = True

    def _adjust_split(self, delta: int) -> None:
        body_h = self.state.divider_body_h
        if body_h <= 0:
            body_h = max(10, self._pending_height - 10)
        prompt = self.state.divider_prompt_h or (body_h - 8)
        prompt = max(6, min(prompt + delta, body_h - 3))
        attempt = body_h - prompt
        self.cfg.prompt_rows = prompt
        self.cfg.input_rows = attempt
        self.state.divider_prompt_h = prompt
        save_layout(self.cfg)
        self.state.set_message(
            f"跟打框 {prompt} 行 / 输入框 {attempt} 行（Ctrl+↑/↓ 调整）"
        )
        self.state._dirty = True


    def _hit_at(self, x: int, y: int):
        # Some console hosts report one-based or border-offset cells.  Try the
        # exact cell first, then the neighbouring cells; the toolbar sits on
        # the bottom row, where a one-row error is the common failure.
        offsets = (
            (0, 0),
            (0, -1),
            (0, 1),
            (-1, 0),
            (1, 0),
            (-1, -1),
            (1, -1),
            (-1, 1),
            (1, 1),
        )
        for dx, dy in offsets:
            px, py = x + dx, y + dy
            for hit in reversed(self.state.hits):
                if hit.contains(px, py):
                    return hit
        return None

    def _activate_hit(self, hit, now: float) -> None:
        action = hit.action
        if action == "candidate":
            eng = self.state.engine
            if eng is not None:
                self._apply_engine(eng.select(int(hit.payload)), now)
            return
        if action == "article_open":
            self._load_article_at(int(hit.payload))
            return
        if action == "article_mode":
            self._set_pending_mode(str(hit.payload) == "full")
            return
        if action == "article_size":
            self._set_pending_size(int(hit.payload))
            return
        if action == "article_resume":
            if self.state.pending_progress:
                self.state.pending_resume = bool(hit.payload)
                self.state._dirty = True
            return
        if action == "article_start":
            self._start_pending_article()
            return
        if action == "history_load":
            self._load_history_at(int(hit.payload))
            return
        if action == "history_detail":
            self.open_history_detail(int(hit.payload))
            return
        if action == "recenter":
            self.state.prompt_scroll = 0
            self.state._dirty = True
            return
        if action == "random":
            self.open_random()
            return
        if action == "random_adjust":
            self._random_adjust(int(hit.payload))
            return
        if action == "random_draw":
            self.draw_random()
            return
        if action == "random_web":
            self.draw_random_web()
            return
        if action == "web":
            self.open_web()
            return
        if action == "web_fetch":
            self._web_fetch()
            return
        if action == "web_clear":
            self.state.web_url = ""
            self.state.web_status = "已清空链接"
            self.state._dirty = True
            return
        if action == "dicts":
            self.open_dicts()
            return
        if action == "dict_load":
            self._load_dict_at(int(hit.payload))
            return
        if action == "hint_toggle":
            self._toggle_hints()
            return
        if action == "close":
            self.state.overlay = None
            self.state._dirty = True
        elif action == "help":
            self.state.overlay = None if self.state.overlay == "help" else "help"
            self.state._dirty = True
        elif action == "articles":
            self.open_articles()
        elif action == "history":
            self.toggle_history()
        elif action == "chord_detail":
            self.state.overlay = "chords"
            self.state._dirty = True
        elif action == "restart":
            self.restart()
        elif action == "advance":
            self.advance()
        elif action == "pause":
            if self.state.paused:
                self.resume(now)
            else:
                self.pause(now)
        elif action == "save":
            self.save(auto=False)
        elif action == "quit":
            self.request_quit()

    def _load_article_at(self, index: int) -> None:
        if 0 <= index < len(self.state.articles):
            self.open_article_setup(self.state.articles[index])

    def _article_tracked(self, article: Article) -> bool:
        if article.category in ("web", "历史"):
            return False
        return not article.article_id.startswith(
            ("web-", "random-", "history-")
        )

    def _pending_segments(self) -> list[str]:
        article = self.state.pending_article
        if article is None:
            return []
        if self.state.pending_full:
            return [article.text] if article.text else []
        return article.segments(self.state.pending_size)

    def open_article_setup(self, article: Article) -> None:
        if not article.text.strip():
            self.state.set_message("文章为空")
            return
        key = article_key(article) if self._article_tracked(article) else ""
        previous = get_progress(self.cfg, key) if key else None
        full = self.cfg.article_mode == "full"
        size = closest_segment_size(self.cfg.segment_chars)
        if previous:
            full = previous.get("mode") == "full"
            size = closest_segment_size(previous.get("segment_chars") or size)
        total = 1 if full else len(article.segments(size))
        done = bool(
            previous
            and int(previous.get("total") or 0) > 0
            and int(previous.get("index") or 0) >= int(previous["total"])
        )
        self.state.pending_article = article
        self.state.pending_full = full
        self.state.pending_size = size
        self.state.pending_total = max(1, total)
        self.state.pending_progress = previous
        self.state.pending_resume = bool(previous) and not full and not done
        self.state.overlay = "article_setup"
        self.state._dirty = True

    def _set_pending_mode(self, full: bool) -> None:
        article = self.state.pending_article
        if article is None:
            return
        self.state.pending_full = full
        self.state.pending_total = (
            1
            if full
            else max(1, len(article.segments(self.state.pending_size)))
        )
        previous = self.state.pending_progress
        if full:
            self.state.pending_resume = False
        elif previous:
            total = int(previous.get("total") or 0)
            index = int(previous.get("index") or 0)
            self.state.pending_resume = not (total > 0 and index >= total)
        self.state._dirty = True

    def _set_pending_size(self, size: int) -> None:
        article = self.state.pending_article
        if article is None:
            return
        self.state.pending_size = closest_segment_size(size)
        self.state.pending_total = max(
            1, len(article.segments(self.state.pending_size))
        )
        self.state._dirty = True

    def _step_pending_size(self, step: int) -> None:
        current = self.state.pending_size
        try:
            index = SEGMENT_SIZES.index(current)
        except ValueError:
            index = SEGMENT_SIZES.index(closest_segment_size(current))
        index = max(0, min(len(SEGMENT_SIZES) - 1, index + step))
        self._set_pending_size(SEGMENT_SIZES[index])

    def _toggle_pending_resume(self) -> None:
        if not self.state.pending_progress:
            return
        self.state.pending_resume = not self.state.pending_resume
        self.state._dirty = True

    def _start_pending_article(self) -> None:
        article = self.state.pending_article
        if article is None:
            return
        full = self.state.pending_full
        size = self.state.pending_size
        segments = self._pending_segments()
        if not segments:
            self.state.set_message("文章为空")
            return
        start = 0
        if not full and self.state.pending_resume and self.state.pending_progress:
            start = progress_index(
                self.state.pending_progress, segments, size
            )
        start = max(0, min(start, len(segments) - 1))
        offset = sum(len(part) for part in segments[:start])
        key = (
            article_key(article) if self._article_tracked(article) else ""
        )
        previous = self.state.pending_progress or {}
        self.cfg.segment_chars = size
        self.cfg.article_mode = "full" if full else "segment"
        save_layout(self.cfg)
        self.state.pending_article = None
        self.state.pending_progress = None
        self.state.pending_resume = False
        self._start_segments(
            article,
            segments,
            start,
            offset,
            full=full,
            size=size,
            progress_key=key,
            remember=True,
        )
        if full and key:
            # Keep the old segment bookmark but remember that this article was
            # last opened as a full text.
            save_progress(
                self.cfg,
                key,
                index=int(previous.get("index") or 0),
                offset=int(previous.get("offset") or 0),
                segment_chars=closest_segment_size(
                    previous.get("segment_chars") or size
                ),
                total=max(1, int(previous.get("total") or 1)),
                mode="full",
                title=article.title,
            )

    def _start_segments(
        self,
        article: Article,
        segments: list[str],
        index: int,
        offset: int,
        *,
        full: bool,
        size: int,
        progress_key: str,
        remember: bool,
    ) -> None:
        self.state.article = article
        self.state.segment_total = len(segments)
        self.state.run_full = full
        self.state.run_segment_chars = len(article.text) if full else size
        self.state.progress_key = progress_key if remember else ""
        self.state.segment_offset = offset
        self.state.reset_run(segments[index], index)
        self.state.segment_offset = offset
        self.state.run_full = full
        self.state.run_segment_chars = len(article.text) if full else size
        self.state.progress_key = progress_key if remember else ""
        self._reset_ime_group()
        self.state.started_wall = time.time()
        self.state.started_perf = time.perf_counter()
        self.state.now = self.state.started_perf
        self._saved = False
        if remember and progress_key and not full:
            save_progress(
                self.cfg,
                progress_key,
                index=index,
                offset=offset,
                segment_chars=size,
                total=len(segments),
                mode="segment",
                title=article.title,
            )
        if full:
            self.state.set_message(f"全文：{article.title}（{len(article.text)} 字）")
        else:
            self.state.set_message(
                f"{article.title} · 第 {index + 1}/{len(segments)} 段"
            )

    def _remember_progress(self, index: int | None = None) -> None:
        if not self.state.progress_key or self.state.run_full:
            return
        if index is None:
            index = self.state.segment_index
            offset = self.state.segment_offset
        else:
            offset = self.state.segment_offset
            if index > self.state.segment_index:
                offset += len(self.state.segment)
        save_progress(
            self.cfg,
            self.state.progress_key,
            index=index,
            offset=offset,
            segment_chars=self.state.run_segment_chars,
            total=self.state.segment_total,
            mode="segment",
            title=self.state.article.title,
        )

    def _load_history_at(self, index: int) -> None:
        if not (0 <= index < len(self.state.history)):
            return
        row = self.state.history[index]
        path = row.get("session_file")
        if not path:
            self.state.set_message("这条历史没有会话文件")
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self.state.set_message("读取历史失败")
            return
        text = data.get("article") or data.get("raw_text") or ""
        if data.get("web"):
            self.state.set_message("网络文章只在当时内存中，无法重放")
            return
        if not text:
            self.state.set_message("历史里没有文章正文")
            return
        title = str(data.get("title") or row.get("title") or "历史文章")
        art = Article(
            title=f"{title}（回放）",
            text=normalize_text(text),
            category="历史",
            source=str(path),
            article_id=f"history-{index}",
        )
        self.load_article(art)

    def _is_consumed_code_key(self, ev: KeyEvent, now: float) -> bool:
        eng = self.state.engine
        if eng is None or not ev.down or ev.repeat:
            return False
        if ev.ctrl or ev.alt:
            return False
        if eng.candidates and ev.key in "123456789":
            self._apply_engine(eng.select(int(ev.key) - 1), now)
            return True
        if eng.candidates and ev.key == "space":
            self._apply_engine(eng.space(), now)
            return True
        if eng.candidates and ev.key == "enter":
            self._apply_engine(eng.space(), now)
            return True
        return False

    def _on_stroke(self, stroke, now: float) -> None:
        self.state.last_stroke = stroke
        self.state.refresh_stats()
        self.log.debug(
            "stroke keys=%s span=%.1fms hold=%.1fms overlap=%s",
            stroke.keys_text,
            stroke.span_ms,
            stroke.hold_ms,
            stroke.overlap,
        )
        eng = self.state.engine
        if eng is None:
            if self.chord_map is not None:
                decoded = self.chord_map.decode([k.key for k in stroke.keys])
                stroke.codes = list(decoded.codes)
            self.state._dirty = True
            return
        if len(stroke.keys) == 1 and stroke.keys[0].key in (
            "space",
            "backspace",
            "enter",
            "esc",
            "tab",
        ):
            return
        res = eng.feed_stroke([k.key for k in stroke.keys], now)
        stroke.codes = list(res.codes)
        stroke.committed = res.committed
        self._apply_engine(res, now)
        self.state.last_engine = res

    def _typing_key(self, ev: KeyEvent, now: float) -> None:
        if not ev.down or ev.repeat:
            return
        if self.state.engine is not None:
            self._code_key(ev, now)
            return
        key = ev.key
        if key == "backspace":
            self.state.session.backspace(ev.t)
            self.state._dirty = True
            return
        if key == "enter":
            self.state.session.enter(ev.t)
            self._after_char()
            return
        ch = ev.char
        if not ch:
            return
        if not is_printable_char(ch):
            return
        self.state.session.type_char(ch, ev.t)
        self._after_char()

    def _code_key(self, ev: KeyEvent, now: float) -> None:
        eng = self.state.engine
        if eng is None:
            return
        key = ev.key
        if key == "backspace":
            res = eng.backspace()
            if res.action == "backspace":
                self.state.session.backspace(ev.t)
            self._apply_engine(res, now)
            return
        if key == "space":
            self._apply_engine(eng.space(), now)
            return
        if key == "enter":
            self._apply_engine(eng.space(), now)
            return
        # A chord is committed when the stroke closes; stray characters with
        # no mapping are ignored (and reported) so typing stays predictable.

    def _apply_engine(self, res: EngineResult, now: float) -> None:
        self.state.last_engine = res
        self.log.debug(
            "engine committed=%r code=%r buffer=%r candidates=%r unknown=%s message=%r",
            res.committed,
            res.code,
            res.buffer,
            res.candidates[:4],
            res.unknown,
            res.message,
        )
        if res.message:
            self.state.set_message(res.message, 2.5)
        if res.action:
            if res.action == "backspace":
                self.state.session.backspace(now)
            elif res.action == "enter":
                self.state.session.enter(now)
            elif res.action in ("tab",):
                self.restart()
            self.state._dirty = True
            return
        if res.committed:
            if self.state.last_stroke is not None and not self.state.last_stroke.committed:
                self.state.last_stroke.committed = res.committed
            self.state.session.type_text(
                res.committed,
                now,
                via="chord",
                word=res.committed,
            )
            self._after_char()
        self.state._dirty = True

    def _after_char(self) -> None:
        self.state.prompt_scroll = 0
        self.state.refresh_stats()
        if self.state.session.finished and self.state.engine is None:
            self._flush_ime_group()
        self.log.debug(
            "typing pos=%s/%s finished=%s overlay=%s wrong=%s",
            self.state.session.pos,
            self.state.session.target_len,
            self.state.finished,
            self.state.overlay,
            self.state.session.wrong_final,
        )
        if self.state.session.finished and not self.state.finished:
            self.state.finished = True
            self.state.overlay = None
            if not self._saved:
                self.save(auto=True)
            if self.state.history:
                self.state.set_message("完成 · 成绩已加入下方历史 · 点击行看详情", 6.0)
            self._force_redraw = True
            self._remember_progress(self.state.segment_index + 1)
        self.state._dirty = True

    # -- actions -------------------------------------------------------
    def restart(self) -> None:
        self.state.reset_run(self.state.segment, self.state.segment_index)
        self._reset_ime_group()
        self.state.started_wall = time.time()
        self.state.started_perf = time.perf_counter()
        self.state.now = self.state.started_perf
        self._saved = False
        self.state.set_message("已重打本段")

    def _reset_ime_group(self) -> None:
        self._ime_group.clear()
        self._ime_group_last = 0.0
        self._ime_words = 0
        self._ime_chars = 0

    def advance(self) -> None:
        """Go to the next segment of this article, else pick a new article."""
        if self.state.article.article_id.startswith(("random-", "web-")):
            self.draw_random()
            return
        size = self.state.run_segment_chars or self.cfg.segment_chars
        segs = (
            [self.state.article.text]
            if self.state.run_full
            else self.state.article.segments(size)
        )
        nxt = self.state.segment_index + 1
        if nxt < len(segs):
            offset = self.state.segment_offset + len(self.state.segment)
            full = self.state.run_full
            key = self.state.progress_key
            run_size = size
            self.state.segment_total = len(segs)
            self.state.reset_run(segs[nxt], nxt)
            self.state.segment_offset = offset
            self.state.run_full = full
            self.state.run_segment_chars = run_size
            self.state.progress_key = key
            self._reset_ime_group()
            self.state.started_wall = time.time()
            self.state.started_perf = time.perf_counter()
            self.state.now = self.state.started_perf
            self._saved = False
            if key and not full:
                save_progress(
                    self.cfg,
                    key,
                    index=nxt,
                    offset=offset,
                    segment_chars=run_size,
                    total=len(segs),
                    mode="segment",
                    title=self.state.article.title,
                )
            self.state.set_message(f"第 {nxt + 1}/{len(segs)} 段")
            return
        if not self.library:
            return
        art = self.library.pick()
        self.load_article(art)

    def next_article(self) -> None:
        if not self.library:
            return
        art = self.library.pick()
        self.load_article(art)

    def load_article(
        self,
        article: Article,
        *,
        full: bool = False,
        segment_chars: int | None = None,
        start_index: int = 0,
        remember: bool = False,
    ) -> None:
        size = max(50, int(segment_chars or self.cfg.segment_chars))
        segments = [article.text] if full else article.segments(size)
        if not segments:
            self.state.set_message("文章为空")
            return
        index = max(0, min(int(start_index), len(segments) - 1))
        offset = sum(len(part) for part in segments[:index])
        key = article_key(article) if remember and self._article_tracked(article) else ""
        self._start_segments(
            article,
            segments,
            index,
            offset,
            full=full,
            size=size,
            progress_key=key,
            remember=remember,
        )
        self.state.set_message(f"已载入：{article.title}")

    def _is_typing_activity(self, ev: KeyEvent) -> bool:
        if ev.injected and ev.char and is_printable_char(ev.char):
            return True
        if ev.char and is_printable_char(ev.char):
            return True
        if ev.key in ("backspace", "enter", "space"):
            return True
        return len(ev.key) == 1 and ev.key not in ("\x1b",)

    def _check_focus_pause(self, now: float) -> None:
        if now - self._last_focus_check < 0.2:
            return
        self._last_focus_check = now
        focused = window_has_focus()
        if focused and self._last_focus is False:
            # Terminals can redraw a background window badly (or reflow it on
            # resize); repaint the full frame when it becomes active again.
            self._force_redraw = True
        self._last_focus = focused
        if not self.cfg.pause_on_blur:
            return
        if (
            self.state.paused
            or self.state.finished
            or self.state.session.first_key_t is None
            or self.state.session.pos == 0
        ):
            return
        if not focused:
            self.pause(now, auto=True)

    def pause(self, now: float, auto: bool = False) -> None:
        self.state.paused = True
        self.state.auto_paused = auto
        self.state.pause_started = now
        if auto:
            self.state.set_message(
                "窗口失去焦点，计时已暂停；回到窗口打字即继续",
                6.0,
            )
        else:
            self.state.set_message("已暂停")

    def resume(self, now: float) -> None:
        if self.state.pause_started is not None:
            self.state.pause_total += max(0.0, now - self.state.pause_started)
        self.state.paused = False
        self.state.auto_paused = False
        self.state.pause_started = None
        self.state.last_activity = now
        self.state.set_message("继续")

    def save(self, auto: bool = False) -> None:
        if self._saved:
            if not auto:
                self.state.set_message("本次成绩已经保存")
            return
        if self.state.session.pos == 0:
            return
        if self.state.engine is None:
            self._flush_ime_group()
        self.state.refresh_stats()
        started = datetime.fromtimestamp(self.state.started_wall)
        record = build_record(
            article=self.state.article,
            segment=self.state.segment,
            segment_index=self.state.segment_index,
            session=self.state.session,
            stats=self.state.stats,
            strokes=self.state.tracker.completed,
            raw_events=self.state.raw_events,
            cfg=self.cfg,
            mode=self.state.mode,
            scheme_name=self.state.scheme_name,
            speed_series=self.state.speed_series,
            jijian_series=self.state.jijian_series,
            jianzhun_series=self.state.keyacc_series,
            started_at=started,
            now=self.state.now,
        )
        self.state.result_record = record
        if self.cfg.save_history:
            paths = save_session(
                self.cfg,
                record,
                self.state.raw_events,
                started_at=started,
                save_raw=self.cfg.record_raw,
            )
            self.state.saved_paths = paths
            self.state.set_message("成绩已保存")
            self.state.history = load_index(self.cfg)
            self.state.history_offset = 0
        else:
            # Snapshot/demo runs keep the record in memory so the history
            # strip still shows what was just typed, but nothing is written.
            entry = index_entry(record)
            self.state.history = [entry] + [
                row
                for row in self.state.history
                if row.get("started_at") != entry.get("started_at")
            ]
            self.state.history_offset = 0
            self.state.set_message("模拟模式（不写历史）")
        self._saved = True
        self.state.history_totals = load_totals(self.cfg)
        self.state._dirty = True

    def _print_exit(self) -> None:
        # Live has left the alternate screen; a small normal-screen summary is
        # useful when the session ends.
        rec = self.state.result_record
        if rec:
            self.console.print(f"[bold]{rec.get('grade_text', '')}[/bold]")
            p = self.state.saved_paths.get("session")
            if p:
                self.console.print(f"[dim]成绩已写入 {p}[/dim]")
        elif self.state.session.pos:
            self.console.print("[dim]本次未保存（Ctrl+S 可保存，Esc 退出会尝试自动保存）[/dim]")


# ---------------------------------------------------------------------------
# Headless simulation / snapshot helpers
# ---------------------------------------------------------------------------


def make_sim_events_for_text(text: str, start: float, interval: float = 0.085) -> list[KeyEvent]:
    events: list[KeyEvent] = []
    seq = 1
    t = start
    for ch in text:
        key = "space" if ch == " " else ch.lower()
        vk = 0x20 if ch == " " else 0
        events.append(KeyEvent(seq, t, True, vk, 0, ch, key))
        seq += 1
        events.append(KeyEvent(seq, t + 0.012, False, vk, 0, ch, key))
        seq += 1
        t += interval
    return events


def make_demo_chord_events(engine: CodeInputEngine, text: str, start: float) -> list[KeyEvent]:
    """Build synthetic key events for the bundled demo scheme."""
    # Reverse: word -> one chord that produces its code.
    word_to_chord: dict[str, tuple[str, ...]] = {}
    for fs, code in engine.chord_map.mapping.items():
        for word in engine.table.lookup(code):
            word_to_chord.setdefault(word, tuple(sorted(fs)))
    events: list[KeyEvent] = []
    seq = 1
    t = start
    pos = 0
    while pos < len(text):
        found = None
        for w in sorted(word_to_chord, key=len, reverse=True):
            if text.startswith(w, pos):
                found = w
                break
        if not found:
            found = text[pos]
            keys = (found.lower(),)
        else:
            keys = word_to_chord[found]
        # Key downs nearly together, then key ups nearly together.
        for i, k in enumerate(keys):
            events.append(KeyEvent(seq, t + i * 0.006, True, 0, 0, k, k))
            seq += 1
        for i, k in enumerate(keys):
            events.append(KeyEvent(seq, t + 0.05 + i * 0.004, False, 0, 0, k, k))
            seq += 1
        t += 0.18
        pos += len(found)
    return events
