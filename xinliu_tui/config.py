from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import tomllib


APP_DIR = Path(os.environ.get("XINLIU_HOME", Path.home() / ".xinliu-tui"))
LAYOUT_FILE = APP_DIR / "layout.json"


def _expand(p: str) -> str:
    if not p:
        return ""
    return os.path.expanduser(os.path.expandvars(p))


@dataclass
class Config:
    # 并击 / chord capture
    chord_gap_ms: int = 60
    chord_max_span_ms: int = 120
    stroke_timeout_ms: int = 2500
    ime_word_gap_ms: int = 200
    auto_pause_seconds: int = 3  # 0 = off; pause when no typing for this long
    # ui
    theme: str = "classic"
    show_side_panel: bool = True
    refresh_hz: int = 20
    prompt_rows: int = 0  # 0 = auto; fixed 跟打框 height
    input_rows: int = 0  # 0 = auto; fixed 输入框 height
    # text
    articles_dir: str = ""
    target_speed: float = 0.0
    segment_chars: int = 200
    article_mode: str = "segment"  # full | segment
    random_chars: int = 100
    hint_dict: str = ""
    hint_enabled: bool = True
    dict_dir: str = ""
    # input scheme
    scheme: str = "direct"  # direct | demo | chord
    dict_path: str = ""
    map_path: str = ""
    auto_commit_lengths: list[int] = field(default_factory=lambda: [1, 2, 3, 4])
    auto_commit_delay_ms: int = 500
    max_candidates: int = 8
    # storage
    data_dir: str = str(APP_DIR)
    save_history: bool = True
    record_raw: bool = True
    export_hyper: bool = True


    @property
    def history_dir(self) -> Path:
        return Path(_expand(self.data_dir)) / "history"

    @property
    def replay_dir(self) -> Path:
        return self.history_dir / "replays"

    @property
    def session_dir(self) -> Path:
        return self.history_dir / "sessions"

    @property
    def config_path(self) -> Path:
        return Path(_expand(self.data_dir)) / "config.toml"

    def normalized(self) -> "Config":
        self.dict_path = _expand(self.dict_path)
        self.map_path = _expand(self.map_path)
        self.articles_dir = _expand(self.articles_dir)
        self.data_dir = _expand(self.data_dir)
        self.chord_gap_ms = max(10, min(300, int(self.chord_gap_ms)))
        self.chord_max_span_ms = max(
            self.chord_gap_ms, min(600, int(self.chord_max_span_ms))
        )
        self.stroke_timeout_ms = max(500, min(10000, int(self.stroke_timeout_ms)))
        self.ime_word_gap_ms = max(20, min(1000, int(self.ime_word_gap_ms)))
        self.auto_pause_seconds = max(
            0, min(300, int(self.auto_pause_seconds))
        )
        self.random_chars = max(20, min(5000, int(self.random_chars)))
        self.segment_chars = max(50, min(20000, int(self.segment_chars)))
        self.article_mode = "full" if str(self.article_mode) == "full" else "segment"
        self.dict_dir = _expand(self.dict_dir) if self.dict_dir else ""
        self.refresh_hz = max(5, min(60, int(self.refresh_hz)))
        self.prompt_rows = max(0, min(80, int(self.prompt_rows)))
        self.input_rows = max(0, min(40, int(self.input_rows)))
        self.max_candidates = max(3, min(12, int(self.max_candidates)))
        self.auto_commit_lengths = sorted(
            {int(x) for x in self.auto_commit_lengths if int(x) > 0}
        )
        self.auto_commit_delay_ms = max(50, min(5000, int(self.auto_commit_delay_ms)))
        return self

    def to_toml(self) -> str:
        def q(value: str) -> str:
            return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'

        lines: list[str] = [
            "# 心流跟打器配置",
            "[typing]",
            f"chord_gap_ms = {self.chord_gap_ms}",
            f"chord_max_span_ms = {self.chord_max_span_ms}",
            f"stroke_timeout_ms = {self.stroke_timeout_ms}",
            f"ime_word_gap_ms = {self.ime_word_gap_ms}",
            f"auto_pause_seconds = {self.auto_pause_seconds}",
            f"segment_chars = {self.segment_chars}",
            f"article_mode = {q(self.article_mode)}",
            f"random_chars = {self.random_chars}",
            f"hint_dict = {q(self.hint_dict)}",
            f"hint_enabled = {str(self.hint_enabled).lower()}",
            f"dict_dir = {q(self.dict_dir)}",
            f"target_speed = {self.target_speed}",
            f"articles_dir = {q(self.articles_dir)}",
            "",
            "[ui]",
            f"theme = {q(self.theme)}",
            f"show_side_panel = {str(self.show_side_panel).lower()}",
            f"refresh_hz = {self.refresh_hz}",
            f"prompt_rows = {self.prompt_rows}",
            f"input_rows = {self.input_rows}",
            "",
            "[scheme]",
            f"mode = {q(self.scheme)}",
            f"dict = {q(self.dict_path)}",
            f"map = {q(self.map_path)}",
            "auto_commit_lengths = [" + ", ".join(map(str, self.auto_commit_lengths)) + "]",
            f"auto_commit_delay_ms = {self.auto_commit_delay_ms}",
            f"max_candidates = {self.max_candidates}",
            "",
            "[storage]",
            f"data_dir = {q(self.data_dir)}",
            f"save_history = {str(self.save_history).lower()}",
            f"record_raw = {str(self.record_raw).lower()}",
            f"export_hyper = {str(self.export_hyper).lower()}",
        ]
        return "\n".join(lines) + "\n"

    def save(self, path: str | os.PathLike[str] | None = None) -> Path:
        p = Path(path) if path else self.config_path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(self.to_toml(), encoding="utf-8")
        return p


def _read_layout() -> dict:
    if not LAYOUT_FILE.is_file():
        return {}
    try:
        data = json.loads(LAYOUT_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_saved_layout(cfg: Config) -> Config:
    """Apply panel heights remembered from in-TUI resizing."""
    data = _read_layout()
    if data.get("prompt_rows") is not None:
        cfg.prompt_rows = int(data["prompt_rows"])
    if data.get("input_rows") is not None:
        cfg.input_rows = int(data["input_rows"])
    if data.get("random_chars") is not None:
        cfg.random_chars = int(data["random_chars"])
    if data.get("segment_chars") is not None:
        cfg.segment_chars = int(data["segment_chars"])
    if data.get("article_mode") is not None:
        cfg.article_mode = str(data["article_mode"])
    if data.get("hint_dict") is not None:
        cfg.hint_dict = str(data["hint_dict"])
    if data.get("hint_enabled") is not None:
        cfg.hint_enabled = bool(data["hint_enabled"])
    return cfg.normalized()


def load_saved_window() -> tuple[int, int] | None:
    """Return the last terminal size remembered in layout.json."""
    data = _read_layout()
    try:
        cols = int(data["window_cols"])
        rows = int(data["window_rows"])
    except (KeyError, TypeError, ValueError):
        return None
    if cols < 20 or rows < 10:
        return None
    return cols, rows


def save_layout(
    cfg: Config, window: tuple[int, int] | None = None
) -> Path:
    """Remember panel and window sizes adjusted inside the TUI."""
    data = _read_layout()
    data["prompt_rows"] = int(cfg.prompt_rows)
    data["input_rows"] = int(cfg.input_rows)
    data["random_chars"] = int(cfg.random_chars)
    data["segment_chars"] = int(cfg.segment_chars)
    data["article_mode"] = str(cfg.article_mode)
    data["hint_dict"] = str(cfg.hint_dict)
    data["hint_enabled"] = bool(cfg.hint_enabled)
    if window is not None:
        data["window_cols"] = max(20, int(window[0]))
        data["window_rows"] = max(10, int(window[1]))
    LAYOUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    LAYOUT_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return LAYOUT_FILE


def load_config(path: str | os.PathLike[str] | None = None) -> Config:
    cfg = Config()
    p = Path(path) if path else cfg.config_path
    if not p.is_file():
        return cfg.normalized()
    try:
        raw = tomllib.loads(p.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return cfg.normalized()
    typing = raw.get("typing", {})
    ui = raw.get("ui", {})
    scheme = raw.get("scheme", {})
    storage = raw.get("storage", {})
    cfg.chord_gap_ms = int(typing.get("chord_gap_ms", cfg.chord_gap_ms))
    cfg.chord_max_span_ms = int(typing.get("chord_max_span_ms", cfg.chord_max_span_ms))
    cfg.stroke_timeout_ms = int(typing.get("stroke_timeout_ms", cfg.stroke_timeout_ms))
    cfg.ime_word_gap_ms = int(typing.get("ime_word_gap_ms", cfg.ime_word_gap_ms))
    cfg.auto_pause_seconds = int(
        typing.get("auto_pause_seconds", cfg.auto_pause_seconds)
    )
    cfg.segment_chars = int(typing.get("segment_chars", cfg.segment_chars))
    cfg.article_mode = str(typing.get("article_mode", cfg.article_mode))
    cfg.random_chars = int(typing.get("random_chars", cfg.random_chars))
    cfg.hint_dict = str(typing.get("hint_dict", cfg.hint_dict))
    cfg.hint_enabled = bool(typing.get("hint_enabled", cfg.hint_enabled))
    cfg.dict_dir = str(typing.get("dict_dir", cfg.dict_dir))
    cfg.target_speed = float(typing.get("target_speed", cfg.target_speed))
    cfg.articles_dir = str(typing.get("articles_dir", cfg.articles_dir))
    cfg.theme = str(ui.get("theme", cfg.theme))
    cfg.show_side_panel = bool(ui.get("show_side_panel", cfg.show_side_panel))
    cfg.refresh_hz = int(ui.get("refresh_hz", cfg.refresh_hz))
    cfg.prompt_rows = int(ui.get("prompt_rows", cfg.prompt_rows))
    cfg.input_rows = int(ui.get("input_rows", cfg.input_rows))
    cfg.scheme = str(scheme.get("mode", cfg.scheme))
    cfg.dict_path = str(scheme.get("dict", cfg.dict_path))
    cfg.map_path = str(scheme.get("map", cfg.map_path))
    if "auto_commit_lengths" in scheme:
        cfg.auto_commit_lengths = [
            int(x) for x in scheme.get("auto_commit_lengths", cfg.auto_commit_lengths)
        ]
    cfg.auto_commit_delay_ms = int(
        scheme.get("auto_commit_delay_ms", cfg.auto_commit_delay_ms)
    )
    cfg.max_candidates = int(scheme.get("max_candidates", cfg.max_candidates))
    cfg.data_dir = str(storage.get("data_dir", cfg.data_dir))
    cfg.save_history = bool(storage.get("save_history", cfg.save_history))
    cfg.record_raw = bool(storage.get("record_raw", cfg.record_raw))
    cfg.export_hyper = bool(storage.get("export_hyper", cfg.export_hyper))
    return cfg.normalized()
