"""Small formatting and scoring helpers used by the renderer and exports."""

from __future__ import annotations

from .chords import ChordStats
from .typing import TypingSession

_BLOCKS = "▁▂▃▄▅▆▇█"


def fmt_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    m, s = divmod(seconds, 60)
    if m >= 60:
        h, m = divmod(m, 60)
        return f"{int(h):02d}:{int(m):02d}:{int(s):02d}"
    return f"{int(m):02d}:{s:05.2f}"


def fmt_ms(ms: float) -> str:
    if ms >= 1000:
        return f"{ms / 1000:.2f}s"
    return f"{ms:.0f}ms"


def bar(value: float, maximum: float, width: int, fill: str = "█", empty: str = "░") -> str:
    if width <= 0:
        return ""
    ratio = 0.0 if maximum <= 0 else max(0.0, min(1.0, value / maximum))
    n = int(round(ratio * width))
    return fill * n + empty * (width - n)


def sparkline(values: list[float], width: int = 24) -> str:
    if not values:
        return ""
    vals = values[-width:]
    lo, hi = min(vals), max(vals)
    if hi <= lo:
        return _BLOCKS[3] * len(vals)
    out = []
    for v in vals:
        idx = int((v - lo) / (hi - lo) * (len(_BLOCKS) - 1))
        out.append(_BLOCKS[max(0, min(len(_BLOCKS) - 1, idx))])
    return "".join(out)


def histogram_text(hist: dict[str, int], width: int = 18) -> list[tuple[str, str, int]]:
    maxv = max(hist.values()) if hist else 0
    out = []
    for label, value in hist.items():
        out.append((label, bar(value, maxv, width), value))
    return out


def grade_line(
    summary: dict,
    stats: ChordStats,
    *,
    segment: int = 1,
    target_speed: float | None = None,
) -> str:
    speed = summary["speed"]
    target = f"/{target_speed:.2f}" if target_speed else ""
    return (
        f"第{segment}段 速度{speed:.2f}{target} ({summary['wpm']:.2f}WPM) "
        f"击键{summary['jijian']:.2f} 码长{summary['machang']:.2f} "
        f"键准{summary['key_accuracy']:.2f}% 并击{stats.chords} "
        f"并击率{stats.chord_rate:.1f}% 键数{summary['key_presses']}"
    )


def compact_stats_line(session: TypingSession, stats: ChordStats, now: float) -> str:
    s = session.summary(now)
    return (
        f"{s['speed']:.0f}字/分 {s['jijian']:.2f}键/秒 "
        f"{s['machang']:.2f}码长 并击{stats.chords} "
        f"({stats.chord_rate:.0f}%) 连击{s['max_combo']}"
    )


def progress_bar(done: int, total: int, width: int) -> str:
    return bar(done, total, width, "━", "─")


def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))
