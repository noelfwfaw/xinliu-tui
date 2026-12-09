from __future__ import annotations

from dataclasses import dataclass, field
import time

from .articles import Article
from .chords import ChordStats, ChordTracker, Stroke
from .config import Config
from .events import KeyEvent
from .schemes.engine import CodeInputEngine, EngineResult
from .themes import Palette
from .typing import TypingSession


@dataclass(slots=True)
class Hit:
    """Clickable rectangle in screen cells (0-based, inclusive start/exclusive end)."""

    x0: int
    y0: int
    x1: int
    y1: int
    action: str
    payload: object | None = None

    def contains(self, x: int, y: int) -> bool:
        return self.x0 <= x < self.x1 and self.y0 <= y < self.y1


@dataclass
class AppState:
    article: Article
    segment: str
    segment_index: int
    segment_total: int
    session: TypingSession
    tracker: ChordTracker
    config: Config
    palette: Palette
    mode: str = "direct"
    scheme_name: str = "direct"
    engine: CodeInputEngine | None = None
    now: float = 0.0
    started_wall: float = field(default_factory=time.time)
    started_perf: float = field(default_factory=time.perf_counter)
    paused: bool = False
    auto_paused: bool = False
    pause_started: float | None = None
    pause_total: float = 0.0
    last_activity: float = 0.0
    finished: bool = False
    overlay: str | None = None
    message: str = ""
    message_until: float = 0.0
    ime_warning: bool = False
    text_only: bool = False
    hook_warning: bool = False
    words_available: bool = False
    hook_active: bool = False
    last_engine: EngineResult | None = None
    last_stroke: Stroke | None = None
    stats: ChordStats = field(default_factory=ChordStats)
    speed_series: list[float] = field(default_factory=list)
    jijian_series: list[float] = field(default_factory=list)
    keyacc_series: list[float] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)
    history_detail: dict | None = None
    pending_article: Article | None = None
    pending_full: bool = False
    pending_size: int = 200
    pending_total: int = 0
    pending_resume: bool = False
    pending_progress: dict | None = None
    run_full: bool = False
    run_segment_chars: int = 0
    segment_offset: int = 0
    progress_key: str = ""
    history_totals: dict = field(
        default_factory=lambda: {"days": 0, "total": 0, "today": 0}
    )
    raw_events: list[KeyEvent] = field(default_factory=list)
    hits: list[Hit] = field(default_factory=list)
    prompt_geom: dict = field(default_factory=dict)
    selection_anchor: int | None = None
    selection_focus: int | None = None
    selecting: bool = False
    prompt_scroll: int = 0
    divider_body_h: int = 0
    divider_prompt_h: int = 0
    dragging_divider: bool = False
    drag_start_y: int = 0
    drag_start_prompt: int = 0
    history_offset: int = 0
    articles: list = field(default_factory=list)
    library_articles: list = field(default_factory=list)
    web_articles: list = field(default_factory=list)
    web_url: str = ""
    web_status: str = ""
    web_busy: bool = False
    random_status: str = ""
    hint_words: dict = field(default_factory=dict)
    hint_max_len: int = 1
    hint_enabled: bool = True
    hint_name: str = ""
    dict_files: list = field(default_factory=list)
    dict_cursor: int = 0
    dict_dir: str = ""
    article_cursor: int = 0
    article_scroll: int = 0
    chord_offset: int = 0
    input_name: str = "windows"
    saved_paths: dict = field(default_factory=dict)
    result_record: dict | None = None
    _sample_index: int = 0
    _dirty: bool = True

    @property
    def chord_capture(self) -> bool:
        return self.input_name in ("windows", "windows+hook", "simulated")

    def elapsed(self) -> float:
        if self.session.first_key_t is not None:
            end = self.session.finished_at if self.session.finished_at else self.now
            live = max(0.0, end - self.session.first_key_t - self.pause_total)
            if self.paused and self.pause_started:
                live -= max(0.0, self.now - self.pause_started)
            return max(0.0, live)
        return 0.0

    def total_elapsed(self) -> float:
        end = self.now if not self.paused else (self.pause_started or self.now)
        return max(0.0, end - self.started_perf - self.pause_total)

    def speed(self) -> float:
        sec = self.elapsed()
        return self.session.correct_chars / sec * 60.0 if sec > 0 else 0.0

    def jijian(self) -> float:
        sec = self.elapsed()
        return self.session.input_count / sec if sec > 0 else 0.0

    def set_message(self, text: str, seconds: float = 3.0) -> None:
        self.message = text
        self.message_until = time.monotonic() + seconds
        self._dirty = True

    def message_text(self) -> str:
        if self.message and time.monotonic() <= self.message_until:
            return self.message
        return ""

    def selection_range(self) -> tuple[int, int] | None:
        if self.selection_anchor is None or self.selection_focus is None:
            return None
        a, b = self.selection_anchor, self.selection_focus
        if a > b:
            a, b = b, a
        if a == b:
            return None
        limit = len(self.segment)
        a = max(0, min(a, limit))
        b = max(0, min(b + 1, limit))
        return (a, b) if b > a else None

    def clear_selection(self) -> None:
        self.selection_anchor = None
        self.selection_focus = None
        self.selecting = False

    def refresh_stats(self) -> None:
        self.stats = ChordStats.compute(
            self.tracker.completed,
            self.session.key_times,
            max(1, len(self.session.typed)),
            self.config.chord_gap_ms,
            self.config.chord_max_span_ms,
        )
        # 并击/码表输入按“击”计；普通串击仍按物理键计，因为一串就是 1 击。
        # Chord data can also come from the console backend when the hook is
        # unavailable, so a session with any chord is stroke-based too.
        self.session.stroke_based = (
            self.hook_active or self.engine is not None or self.stats.chords > 0
        )
        self.session.stroke_count = self.stats.strokes
        self._dirty = True

    def tick(self, now: float) -> None:
        self.now = now
        # One point per second of active typing; a finished result screen is
        # static and must not schedule redraws.
        if (
            self.session.first_key_t is not None
            and not self.paused
            and not self.finished
            and self.session.finished_at is None
        ):
            idx = int(max(0.0, now - self.session.first_key_t))
            if idx > self._sample_index:
                self._sample_index = idx
                self.speed_series.append(self.speed())
                self.jijian_series.append(self.jijian())
                self.keyacc_series.append(self.session.key_accuracy())
                if len(self.speed_series) > 600:
                    del self.speed_series[:100]
                    del self.jijian_series[:100]
                    del self.keyacc_series[:100]
                self._dirty = True

    def reset_run(self, segment: str, index: int) -> None:
        self.segment = segment
        self.segment_index = index
        self.session = TypingSession(target=segment)
        self.tracker.reset()
        self.stats = ChordStats()
        self.last_engine = None
        self.last_stroke = None
        self.raw_events.clear()
        self.speed_series.clear()
        self.jijian_series.clear()
        self.keyacc_series.clear()
        self.finished = False
        self.overlay = None
        self.saved_paths = {}
        self.result_record = None
        self.history_detail = None
        self.paused = False
        self.auto_paused = False
        self.pause_started = None
        self.pause_total = 0.0
        self.last_activity = 0.0
        self.prompt_scroll = 0
        self.selection_anchor = None
        self.selection_focus = None
        self.selecting = False
        self.history_offset = 0
        self.article_cursor = 0
        self.article_scroll = 0
        self.chord_offset = 0
        self.ime_warning = False
        self.text_only = False
        self.hook_warning = False
        self.words_available = False
        self.hook_active = False
        self._sample_index = 0
        self._dirty = True
        if self.engine:
            self.engine.reset()
