"""Stroke / chord segmentation and 并击 statistics.

A *stroke* (击) is a group of keys pressed in one action.  A *chord* (并击)
is a stroke that contains two or more keys pressed together.  Because the
Windows back end reports key-down and key-up separately, "pressed together"
is measured as actual overlap, not guessed from character arrival order.

Definitions used throughout the app and the exported records:

* stroke / 击      : one key-down .. key-up envelope, possibly several keys
* chord / 并击     : a stroke with >= 2 keys within ``max_span_ms``
* 并击率           : chords / strokes
* 键数             : non-modifier key-down count
* 一键/二键/...    : distribution of keys per stroke
* 连击 (combo)     : consecutive correctly typed characters (owned by typing)
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import math
from typing import Iterable

from .events import (
    MODIFIER_KEYS,
    chord_sort_key,
    display_key,
    key_finger,
    key_hand,
)


@dataclass(slots=True)
class StrokeKey:
    key: str
    vk: int
    scan: int
    char: str
    down_t: float
    up_t: float | None = None
    repeat: bool = False

    @property
    def held_ms(self) -> float:
        if self.up_t is None:
            return 0.0
        return max(0.0, (self.up_t - self.down_t) * 1000.0)


@dataclass(slots=True)
class Stroke:
    id: int
    keys: list[StrokeKey]
    start_t: float
    end_t: float
    overlap: bool
    codes: list[str] = field(default_factory=list)
    committed: str = ""
    source: str = "physical"

    @property
    def n_keys(self) -> int:
        return len(self.keys)

    @property
    def keys_text(self) -> str:
        return "".join(k.key for k in sorted(self.keys, key=lambda k: chord_sort_key(k.key)))

    @property
    def keys_display(self) -> str:
        return "".join(display_key(k.key) for k in sorted(self.keys, key=lambda k: chord_sort_key(k.key)))

    @property
    def span_ms(self) -> float:
        if not self.keys:
            return 0.0
        downs = [k.down_t for k in self.keys]
        return max(0.0, (max(downs) - min(downs)) * 1000.0)

    @property
    def hold_ms(self) -> float:
        if not self.keys:
            return 0.0
        return max(0.0, (self.end_t - self.start_t) * 1000.0)

    @property
    def left_keys(self) -> int:
        return sum(1 for k in self.keys if key_hand(k.key) == "left")

    @property
    def right_keys(self) -> int:
        return sum(1 for k in self.keys if key_hand(k.key) == "right")

    @property
    def space_keys(self) -> int:
        return sum(1 for k in self.keys if key_hand(k.key) == "thumb")

    @property
    def hand_kind(self) -> str:
        left, right = self.left_keys, self.right_keys
        if left and right:
            return "both"
        if left:
            return "left"
        if right:
            return "right"
        if self.space_keys:
            return "space"
        return "none"

    @property
    def both_hands(self) -> bool:
        return self.left_keys > 0 and self.right_keys > 0

    def is_chord(self, gap_ms: float, max_span_ms: float) -> bool:
        return (
            self.n_keys >= 2
            and self.span_ms <= max_span_ms
            and (self.overlap or self.span_ms <= gap_ms)
        )

    def to_dict(self, gap_ms: float, max_span_ms: float) -> dict:
        return {
            "id": self.id,
            "start_t": round(self.start_t, 6),
            "end_t": round(self.end_t, 6),
            "keys": [k.key for k in sorted(self.keys, key=lambda k: chord_sort_key(k.key))],
            "keys_display": self.keys_display,
            "n_keys": self.n_keys,
            "span_ms": round(self.span_ms, 3),
            "hold_ms": round(self.hold_ms, 3),
            "overlap": self.overlap,
            "is_chord": self.is_chord(gap_ms, max_span_ms),
            "hand": self.hand_kind,
            "both_hands": self.both_hands,
            "left_keys": self.left_keys,
            "right_keys": self.right_keys,
            "space_keys": self.space_keys,
            "codes": self.codes,
            "committed": self.committed,
            "source": self.source,
        }


class ChordTracker:
    """Turn a raw key stream into strokes.

    Modifier keys and auto-repeat records are not part of a stroke.  A key-up
    for a key we never saw (for example because the app started while a key
    was held) is ignored.
    """

    def __init__(self, gap_ms: float = 60.0, max_span_ms: float = 120.0):
        self.gap_ms = gap_ms
        self.max_span_ms = max_span_ms
        self._current: Stroke | None = None
        self._next_id = 1
        self._last_end = 0.0
        self._last_event_t = 0.0
        self.completed: list[Stroke] = []

    def feed(self, ev) -> Stroke | None:
        """Feed a KeyEvent.  Returns a completed stroke, if this event closes one."""
        if ev.is_modifier or ev.repeat:
            return None
        self._last_event_t = ev.t
        if ev.down:
            return self._down(ev)
        return self._up(ev)

    def expire(self, now: float, timeout_ms: float = 2500) -> Stroke | None:
        """Close a stroke whose key-up never arrived (lost focus/IME/keyup).

        A real typing key is never held for seconds.  Without this guard a
        missed key-up leaves ``_current`` open forever, so all following keys
        join the dead stroke and nothing reaches the code engine.
        """
        if self._current is None:
            return None
        limit = max(100, timeout_ms) / 1000.0
        if not any(
            k.up_t is None and now - k.down_t > limit for k in self._current.keys
        ):
            return None
        return self.flush(now)

    def reset_current(self) -> None:
        self._current = None

    def _down(self, ev) -> Stroke | None:
        if self._current is None:
            self._current = Stroke(
                id=self._next_id,
                keys=[],
                start_t=ev.t,
                end_t=ev.t,
                overlap=False,
            )
            self._next_id += 1
        stroke = self._current
        # If this key is already in the stroke, keep one record only.
        for k in stroke.keys:
            if k.key == ev.key and k.up_t is None:
                return None
        stroke.keys.append(
            StrokeKey(
                key=ev.key,
                vk=ev.vk,
                scan=ev.scan,
                char=ev.char,
                down_t=ev.t,
            )
        )
        if len(stroke.keys) > 1:
            stroke.overlap = True
        stroke.end_t = max(stroke.end_t, ev.t)
        ev.stroke_id = stroke.id
        return None

    def _up(self, ev) -> Stroke | None:
        stroke = self._current
        if stroke is None:
            return None
        target = None
        for k in stroke.keys:
            if k.key == ev.key and k.up_t is None:
                target = k
                break
        if target is None:
            return None
        target.up_t = ev.t
        stroke.end_t = max(stroke.end_t, ev.t)
        ev.stroke_id = stroke.id
        if all(k.up_t is not None for k in stroke.keys):
            self._current = None
            self._last_end = stroke.end_t
            self.completed.append(stroke)
            return stroke
        return None

    def flush(self, now: float | None = None) -> Stroke | None:
        """Close an unfinished stroke (used on quit / pause)."""
        stroke = self._current
        if stroke is None:
            return None
        for k in stroke.keys:
            if k.up_t is None:
                k.up_t = now if now is not None else k.down_t
        stroke.end_t = max(stroke.end_t, now if now is not None else stroke.end_t)
        self._current = None
        self._last_end = stroke.end_t
        self.completed.append(stroke)
        return stroke

    @property
    def busy(self) -> bool:
        """True while at least one key of the current stroke is still held."""
        return self._current is not None

    @property
    def last_stroke(self) -> Stroke | None:
        return self._current or (self.completed[-1] if self.completed else None)

    def reset(self) -> None:
        self._current = None
        self.completed.clear()
        self._next_id = 1
        self._last_end = 0.0
        self._last_event_t = 0.0


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    vals = sorted(values)
    if len(vals) == 1:
        return vals[0]
    idx = (len(vals) - 1) * p
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return vals[lo]
    return vals[lo] * (hi - idx) + vals[hi] * (idx - lo)


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _std(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    m = _mean(values)
    return math.sqrt(sum((v - m) ** 2 for v in values) / len(values))


@dataclass(slots=True)
class ChordStats:
    strokes: int = 0
    singles: int = 0
    chords: int = 0
    chord_rate: float = 0.0
    keys: int = 0
    keys_in_chords: int = 0
    avg_keys_per_stroke: float = 0.0
    avg_keys_per_chord: float = 0.0
    max_chord_keys: int = 0
    max_chord: str = ""
    histogram: dict[str, int] = field(default_factory=dict)
    span_mean_ms: float = 0.0
    span_p50_ms: float = 0.0
    span_p90_ms: float = 0.0
    span_p99_ms: float = 0.0
    span_max_ms: float = 0.0
    hold_mean_ms: float = 0.0
    chord_interval_mean_ms: float = 0.0
    chord_interval_cv: float = 0.0
    both_hands: int = 0
    left_only: int = 0
    right_only: int = 0
    space_only: int = 0
    both_hands_rate: float = 0.0
    left_keys: int = 0
    right_keys: int = 0
    space_keys: int = 0
    finger_counts: dict[str, int] = field(default_factory=dict)
    hand_counts: dict[str, int] = field(default_factory=dict)
    key_counts: dict[str, int] = field(default_factory=dict)
    top_chords: list[tuple[str, int]] = field(default_factory=list)
    top_keys: list[tuple[str, int]] = field(default_factory=list)
    peak_kps: float = 0.0
    peak_sps: float = 0.0
    near_pairs: int = 0
    equiv_interval_ms: float = 0.0
    equiv_jijian: float = 0.0
    equiv_keys: float = 0.0
    equiv_machang: float = 0.0
    rhythm_cv: float = 0.0
    span_histogram: dict[str, int] = field(default_factory=dict)

    @classmethod
    def compute(
        cls,
        strokes: Iterable[Stroke],
        key_times: Iterable[float],
        char_count: int,
        gap_ms: float,
        max_span_ms: float,
    ) -> "ChordStats":
        sl = list(strokes)
        times = sorted(key_times)
        out = cls()
        out.strokes = len(sl)
        out.keys = len(times)
        out.histogram = {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0, "6+": 0}
        out.span_histogram = {
            "0-10": 0,
            "10-20": 0,
            "20-30": 0,
            "30-50": 0,
            "50-80": 0,
            "80-120": 0,
            "120+": 0,
        }
        chord_starts: list[float] = []
        spans: list[float] = []
        holds: list[float] = []
        chord_counter: Counter[str] = Counter()
        key_counter: Counter[str] = Counter()
        finger_counter: Counter[str] = Counter()
        hand_counter: Counter[str] = Counter()

        for s in sl:
            n = s.n_keys
            bucket = "6+" if n >= 6 else str(max(1, n))
            out.histogram[bucket] = out.histogram.get(bucket, 0) + 1
            for k in s.keys:
                key_counter[k.key] += 1
                finger_counter[key_finger(k.key)] += 1
                hand_counter[key_hand(k.key)] += 1
            if s.is_chord(gap_ms, max_span_ms):
                out.chords += 1
                out.keys_in_chords += s.n_keys
                chord_starts.append(s.start_t)
                spans.append(s.span_ms)
                holds.append(s.hold_ms)
                chord_counter[s.keys_text] += 1
                if s.n_keys > out.max_chord_keys:
                    out.max_chord_keys = s.n_keys
                    out.max_chord = s.keys_display
                if s.both_hands:
                    out.both_hands += 1
                elif s.hand_kind == "left":
                    out.left_only += 1
                elif s.hand_kind == "right":
                    out.right_only += 1
                elif s.hand_kind == "space":
                    out.space_only += 1
            else:
                out.singles += 1
                if n >= 2:
                    # Multi-key but too slow: still record its span for the
                    # "串击" picture, but it does not count as a chord.
                    spans.append(s.span_ms)
                    chord_starts.append(s.start_t)
            for k in s.keys:
                h = key_hand(k.key)
                if h == "left":
                    out.left_keys += 1
                elif h == "right":
                    out.right_keys += 1
                elif h == "thumb":
                    out.space_keys += 1
            # Count "serial chord" pairs: one key released before the next
            # key of the same stroke went down.
            ordered = sorted(s.keys, key=lambda k: k.down_t)
            prev_up: float | None = None
            for k in ordered:
                if prev_up is not None and k.down_t > prev_up:
                    out.near_pairs += 1
                if k.up_t is not None:
                    prev_up = max(prev_up or 0.0, k.up_t)
            out.span_histogram[_span_bucket(s.span_ms)] += 1

        out.chord_rate = 100.0 * out.chords / out.strokes if out.strokes else 0.0
        stroke_keys = sum(s.n_keys for s in sl)
        out.avg_keys_per_stroke = stroke_keys / out.strokes if out.strokes else 0.0
        out.avg_keys_per_chord = (
            out.keys_in_chords / out.chords if out.chords else 0.0
        )
        out.both_hands_rate = 100.0 * out.both_hands / out.chords if out.chords else 0.0
        out.span_mean_ms = _mean(spans)
        out.span_p50_ms = _pct(spans, 0.50)
        out.span_p90_ms = _pct(spans, 0.90)
        out.span_p99_ms = _pct(spans, 0.99)
        out.span_max_ms = max(spans) if spans else 0.0
        out.hold_mean_ms = _mean(holds)
        gaps = [
            (b - a) * 1000.0
            for a, b in zip(chord_starts, chord_starts[1:])
            if 0 <= (b - a) * 1000.0 <= 5000
        ]
        out.chord_interval_mean_ms = _mean(gaps)
        out.chord_interval_cv = (
            _std(gaps) / out.chord_interval_mean_ms
            if out.chord_interval_mean_ms
            else 0.0
        )
        out.key_counts = dict(key_counter.most_common())
        out.finger_counts = dict(finger_counter)
        out.hand_counts = dict(hand_counter)
        out.top_chords = chord_counter.most_common(6)
        out.top_keys = key_counter.most_common(6)
        out.peak_kps = peak_keys_per_second(times)
        out.peak_sps = peak_keys_per_second([s.start_t for s in sl])
        # Equivalent metrics (interval-based, same idea as Hyper's records).
        diffs = [
            (b - a) * 1000.0
            for a, b in zip(times, times[1:])
            if 0 <= (b - a) * 1000.0 <= 2000
        ]
        out.equiv_interval_ms = _mean(diffs)
        out.equiv_jijian = (
            1000.0 / out.equiv_interval_ms if out.equiv_interval_ms else 0.0
        )
        out.rhythm_cv = (
            _std(diffs) / out.equiv_interval_ms if out.equiv_interval_ms else 0.0
        )
        if times and out.equiv_interval_ms and char_count > 0:
            span_s = max(0.0, times[-1] - times[0])
            out.equiv_keys = span_s * 1000.0 / out.equiv_interval_ms
            out.equiv_machang = out.equiv_keys / char_count
        return out

    def label(self) -> str:
        return (
            f"并击{self.chords} 并击率{self.chord_rate:.1f}% "
            f"均击{self.avg_keys_per_stroke:.2f} 峰击{self.peak_kps:.1f}"
        )

    def to_dict(self) -> dict:
        d = {
            "strokes": self.strokes,
            "singles": self.singles,
            "chords": self.chords,
            "chord_rate": round(self.chord_rate, 4),
            "keys": self.keys,
            "keys_in_chords": self.keys_in_chords,
            "avg_keys_per_stroke": round(self.avg_keys_per_stroke, 4),
            "avg_keys_per_chord": round(self.avg_keys_per_chord, 4),
            "max_chord_keys": self.max_chord_keys,
            "max_chord": self.max_chord,
            "histogram": self.histogram,
            "span_histogram": self.span_histogram,
            "span_mean_ms": round(self.span_mean_ms, 3),
            "span_p50_ms": round(self.span_p50_ms, 3),
            "span_p90_ms": round(self.span_p90_ms, 3),
            "span_p99_ms": round(self.span_p99_ms, 3),
            "span_max_ms": round(self.span_max_ms, 3),
            "hold_mean_ms": round(self.hold_mean_ms, 3),
            "chord_interval_mean_ms": round(self.chord_interval_mean_ms, 3),
            "chord_interval_cv": round(self.chord_interval_cv, 4),
            "both_hands": self.both_hands,
            "left_only": self.left_only,
            "right_only": self.right_only,
            "space_only": self.space_only,
            "both_hands_rate": round(self.both_hands_rate, 4),
            "left_keys": self.left_keys,
            "right_keys": self.right_keys,
            "space_keys": self.space_keys,
            "finger_counts": self.finger_counts,
            "hand_counts": self.hand_counts,
            "key_counts": self.key_counts,
            "top_chords": self.top_chords,
            "top_keys": self.top_keys,
            "peak_kps": round(self.peak_kps, 4),
            "peak_sps": round(self.peak_sps, 4),
            "near_pairs": self.near_pairs,
            "equiv_interval_ms": round(self.equiv_interval_ms, 3),
            "equiv_jijian": round(self.equiv_jijian, 4),
            "equiv_keys": round(self.equiv_keys, 4),
            "equiv_machang": round(self.equiv_machang, 4),
            "rhythm_cv": round(self.rhythm_cv, 4),
        }
        return d


def _span_bucket(ms: float) -> str:
    if ms < 10:
        return "0-10"
    if ms < 20:
        return "10-20"
    if ms < 30:
        return "20-30"
    if ms < 50:
        return "30-50"
    if ms < 80:
        return "50-80"
    if ms < 120:
        return "80-120"
    return "120+"


def peak_keys_per_second(times: list[float], window: float = 1.0) -> float:
    if not times:
        return 0.0
    best = 0
    left = 0
    for right, t in enumerate(times):
        while t - times[left] > window:
            left += 1
        best = max(best, right - left + 1)
    return float(best)


def combo_from_events(correct_flags: Iterable[bool]) -> int:
    best = cur = 0
    for ok in correct_flags:
        if ok:
            cur += 1
            best = max(best, cur)
        else:
            cur = 0
    return best


def summarize_hands(stats: ChordStats) -> str:
    total = max(1, stats.left_keys + stats.right_keys + stats.space_keys)
    return (
        f"左{100 * stats.left_keys / total:.0f} "
        f"右{100 * stats.right_keys / total:.0f} "
        f"空格{100 * stats.space_keys / total:.0f}"
    )


def hand_balance_best(stats: ChordStats) -> str:
    l = stats.left_keys
    r = stats.right_keys
    if not l and not r:
        return "—"
    ratio = min(l, r) / max(l, r)
    if ratio >= 0.9:
        return "左右均衡"
    return "左手多" if l > r else "右手多"


def unused_keys_warning(stats: ChordStats) -> str:
    """A small hint: the six least-used fingers, useful for 并击 practice."""
    order = ["pinky", "ring", "middle", "index", "thumb"]
    counts = {f: stats.finger_counts.get(f, 0) for f in order}
    missing = [f for f in order if counts[f] == 0]
    return "未用: " + ",".join(missing) if missing else ""
