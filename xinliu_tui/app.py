"""Application loop and event handling."""

from __future__ import annotations

from datetime import datetime
import time

from rich.console import Console
from rich.live import Live

from .articles import Article, ArticleLibrary
from .chords import ChordTracker
from .config import Config
from .events import KeyEvent, ResizeEvent, is_printable_char
from .history import build_record, load_index, save_session
from .input.base import FakeInput, InputBackend, InputUnavailable
from .render import build_layout
from .schemes.engine import CodeInputEngine, EngineResult
from .state import AppState
from .themes import get_palette
from .typing import TypingSession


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
    ):
        self.console = console
        self.cfg = cfg
        self.library = library
        self.palette = get_palette(cfg.theme)
        self.backend = backend
        input_name = "simulated" if isinstance(backend, FakeInput) else (
            "fallback" if getattr(backend, "synthetic", False) else "windows"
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
        )
        self._quit = False
        self._saved = False
        self._last_render = 0.0
        self._pending_width = 0
        self._pending_height = 0

    # -- public --------------------------------------------------------
    def run(self) -> None:
        if self.backend is None:
            raise InputUnavailable("no input backend")
        if hasattr(self.backend, "start"):
            self.backend.start()
        width, height = self.backend.size()
        self._pending_width, self._pending_height = width, height
        layout = build_layout(self.state, width, height)
        live = Live(
            layout,
            console=self.console,
            screen=True,
            auto_refresh=False,
            transient=False,
            redirect_stderr=False,
            vertical_overflow="crop",
        )
        try:
            with live:
                live.refresh()
                while not self._quit:
                    events = self.backend.poll(timeout=0.02)
                    now = time.perf_counter()
                    self.state.tick(now)
                    for ev in events:
                        self.handle(ev, now)
                    if self.state.finished and not self._saved:
                        self.save(auto=True)
                    if self.state.paused and self.state.overlay is None:
                        # Keep the clock from drifting while paused.
                        pass
                    # Redraw on real state changes, plus a slow timer tick for
                    # elapsed time.  A continuous 10-20 fps redraw makes some
                    # Windows console hosts look like they are flickering.
                    timer_due = (
                        now - self._last_render > 1.0
                        and self.state.session.first_key_t is not None
                        and not self.state.finished
                        and not self.state.paused
                        and self.state.overlay is None
                    )
                    min_interval = 1.0 / max(1, self.cfg.refresh_hz)
                    dirty = (self.state._dirty or timer_due) and (
                        now - self._last_render >= min_interval
                    )
                    if dirty:
                        w, h = self.backend.size()
                        if (w, h) != (self._pending_width, self._pending_height):
                            self._pending_width, self._pending_height = w, h
                        layout = build_layout(self.state, self._pending_width, self._pending_height)
                        self.state._dirty = False
                        self._last_render = now
                        live.update(layout, refresh=True)
        finally:
            self.backend.close()
            live.stop()
        self._print_exit()

    def close(self) -> None:
        self._quit = True

    # -- events --------------------------------------------------------
    def handle(self, ev: KeyEvent | ResizeEvent, now: float) -> None:
        if isinstance(ev, ResizeEvent):
            self._pending_width = ev.width
            self._pending_height = ev.height
            self.state._dirty = True
            return
        self.state.raw_events.append(ev)
        if self._global(ev, now):
            return
        if self.state.overlay in ("help", "history"):
            return
        if self.state.overlay == "results":
            self._results_key(ev, now)
            return
        if self.state.paused:
            return
        if ev.key in ("shift", "ctrl", "alt", "win", "capslock", "numlock", "menu"):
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

    def _global(self, ev: KeyEvent, now: float) -> bool:
        if not ev.down or ev.repeat:
            return False
        key = ev.key
        if key == "esc":
            if self.state.overlay in ("help", "history"):
                self.state.overlay = None
            elif self.state.overlay == "results":
                self._quit = True
            elif self.state.paused:
                self.resume(now)
            else:
                if self.state.session.pos and not self._saved:
                    self.save(auto=True)
                self._quit = True
            self.state._dirty = True
            return True
        if key == "f1":
            self.state.overlay = None if self.state.overlay == "help" else "help"
            self.state._dirty = True
            return True
        if key == "f3":
            if self.state.overlay == "history":
                self.state.overlay = None
            else:
                self.state.history = load_index(self.cfg)
                self.state.overlay = "history"
            self.state._dirty = True
            return True
        if key == "f2":
            self.advance()
            return True
        if key == "tab":
            self.restart()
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
        if (key == "q" and ev.ctrl) or (key == "c" and ev.ctrl):
            if self.state.session.pos and not self._saved:
                self.save(auto=True)
            self._quit = True
            return True
        return False

    def _results_key(self, ev: KeyEvent, now: float) -> None:
        if not ev.down or ev.repeat:
            return
        if ev.key == "r":
            self.restart()
        elif ev.key == "n":
            self.advance()
        elif ev.key == "h":
            self.state.history = load_index(self.cfg)
            self.state.overlay = "history"
        elif ev.key == "s":
            self.save(auto=False)
        elif ev.key == "f1":
            self.state.overlay = "help"
        self.state._dirty = True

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
        eng = self.state.engine
        if eng is None:
            return
        if len(stroke.keys) == 1 and stroke.keys[0].key in (
            "space",
            "backspace",
            "enter",
            "esc",
            "tab",
        ):
            return
        res = eng.feed_stroke([k.key for k in stroke.keys])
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
        self.state.refresh_stats()
        if self.state.session.finished and not self.state.finished:
            self.state.finished = True
            self.state.overlay = "results"
            if not self._saved:
                self.save(auto=True)
        self.state._dirty = True

    # -- actions -------------------------------------------------------
    def restart(self) -> None:
        self.state.reset_run(self.state.segment, self.state.segment_index)
        self.state.started_wall = time.time()
        self.state.started_perf = time.perf_counter()
        self.state.now = self.state.started_perf
        self._saved = False
        self.state.set_message("已重打本段")

    def advance(self) -> None:
        """Go to the next segment of this article, else pick a new article."""
        segs = self.state.article.segments(self.cfg.segment_chars)
        nxt = self.state.segment_index + 1
        if nxt < len(segs):
            self.state.segment_total = len(segs)
            self.state.reset_run(segs[nxt], nxt)
            self.state.started_wall = time.time()
            self.state.started_perf = time.perf_counter()
            self.state.now = self.state.started_perf
            self._saved = False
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

    def load_article(self, article: Article) -> None:
        segs = article.segments(self.cfg.segment_chars)
        if not segs:
            self.state.set_message("文章为空")
            return
        self.state.article = article
        self.state.segment_total = len(segs)
        self.state.reset_run(segs[0], 0)
        self.state.started_wall = time.time()
        self.state.started_perf = time.perf_counter()
        self.state.now = self.state.started_perf
        self._saved = False
        self.state.set_message(f"已载入：{article.title}")

    def pause(self, now: float) -> None:
        self.state.paused = True
        self.state.pause_started = now
        self.state.set_message("已暂停")

    def resume(self, now: float) -> None:
        if self.state.pause_started is not None:
            self.state.pause_total += max(0.0, now - self.state.pause_started)
        self.state.paused = False
        self.state.pause_started = None
        self.state.set_message("继续")

    def save(self, auto: bool = False) -> None:
        if self._saved:
            if not auto:
                self.state.set_message("本次成绩已经保存")
            return
        if self.state.session.pos == 0:
            return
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
        else:
            self.state.set_message("模拟模式（不写历史）")
        self._saved = True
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
