"""Target/attempt comparison and typing statistics."""

from __future__ import annotations

from dataclasses import dataclass, field
import statistics

_PUNCT_ALIASES = {
    ",": "，",
    ".": "。",
    "?": "？",
    "!": "！",
    ":": "：",
    ";": "；",
    "(": "（",
    ")": "）",
    "[": "【",
    "]": "】",
    "<": "《",
    ">": "》",
    "~": "～",
    '"': "“”",
    "'": "‘’",
}


def _match_punctuation(ch: str, expected: str) -> str:
    """Treat an ASCII punctuation key as the Chinese mark the target expects."""
    options = _PUNCT_ALIASES.get(ch)
    if not options:
        return ch
    if expected == options or (expected and expected in options):
        return expected
    return ch


@dataclass(slots=True)
class CharEvent:
    t: float
    typed: str
    expected: str
    correct: bool
    pos: int
    via: str = "key"


@dataclass(slots=True)
class TypingSession:
    target: str
    typed: list[str] = field(default_factory=list)
    events: list[CharEvent] = field(default_factory=list)
    first_key_t: float | None = None
    last_t: float | None = None
    finished_at: float | None = None
    backspaces: int = 0
    huigai: int = 0
    huiche: int = 0
    key_presses: int = 0
    stroke_count: int = 0
    stroke_based: bool = False
    key_counts: dict[str, int] = field(default_factory=dict)
    key_times: list[float] = field(default_factory=list)
    combo: int = 0
    max_combo: int = 0
    pace_timeline: list[tuple[float, int]] = field(default_factory=list)
    word_commits: list[dict] = field(default_factory=list)
    daci_chars: int = 0
    char_intervals: list[tuple[str, float]] = field(default_factory=list)
    text_only: bool = False
    daci_override: int | None = None
    daci_chars_override: int = 0

    # -- basics --------------------------------------------------------
    @property
    def target_len(self) -> int:
        return len(self.target)

    @property
    def pos(self) -> int:
        return len(self.typed)

    @property
    def finished(self) -> bool:
        return self.finished_at is not None

    @property
    def correct_chars(self) -> int:
        return sum(
            1
            for i, ch in enumerate(self.typed)
            if i < len(self.target) and ch == self.target[i]
        )

    @property
    def wrong_final(self) -> int:
        n = min(len(self.typed), len(self.target))
        return sum(1 for i in range(n) if self.typed[i] != self.target[i])

    @property
    def typed_len(self) -> int:
        return len(self.typed)

    @property
    def errors(self) -> int:
        return sum(1 for e in self.events if not e.correct)

    @property
    def correct_events(self) -> int:
        return sum(1 for e in self.events if e.correct)

    def elapsed(self, now: float) -> float:
        if self.first_key_t is None:
            return 0.0
        end = self.finished_at if self.finished_at is not None else now
        return max(0.0, end - self.first_key_t)

    def speed(self, now: float) -> float:
        sec = self.elapsed(now)
        if sec <= 0:
            return 0.0
        return self.correct_chars / sec * 60.0

    @property
    def input_count(self) -> int:
        """Inputs used for 击键/码长: one chord counts once.

        In 并击 a single input (一击) may be 2-6 physical keys.  Counting raw
        keydowns would multiply 码长 and 击键 by the keys per chord, so hook
        and code-table sessions switch to stroke counts.
        """
        return self.stroke_count if self.stroke_based else self.key_presses

    def jijian(self, now: float) -> float:
        sec = self.elapsed(now)
        return self.input_count / sec if sec > 0 else 0.0

    def machang(self) -> float:
        return self.input_count / self.typed_len if self.typed_len else 0.0

    def key_accuracy(self) -> float:
        total = len(self.events)
        return 100.0 * self.correct_events / total if total else 100.0

    def accuracy(self) -> float:
        total = max(1, min(self.typed_len, self.target_len))
        return 100.0 * self.correct_chars / total

    def cpm_wpm(self, now: float) -> tuple[float, float]:
        cpm = self.speed(now)
        return cpm, cpm / 5.0

    # -- input ---------------------------------------------------------
    def note_key(self, key: str, t: float) -> None:
        if self.first_key_t is None:
            self.first_key_t = t
        self.last_t = t
        self.key_presses += 1
        self.key_counts[key] = self.key_counts.get(key, 0) + 1
        self.key_times.append(t)

    def type_char(self, ch: str, t: float, via: str = "key") -> bool:
        if not ch:
            return False
        if self.finished:
            # Keep the result screen stable; backspace re-opens it.
            return False
        if self.first_key_t is None:
            self.first_key_t = t
        pos = len(self.typed)
        expected = self.target[pos] if pos < len(self.target) else ""
        if expected and ch != expected:
            ch = _match_punctuation(ch, expected)
        correct = bool(expected) and ch == expected
        self.typed.append(ch)
        self.events.append(CharEvent(t, ch, expected, correct, pos, via))
        self.last_t = t
        if correct:
            self.combo += 1
            self.max_combo = max(self.max_combo, self.combo)
            if self.events[:-1]:
                prev = self.events[:-1][-1]
                if prev.t is not None:
                    gap = t - prev.t
                    if 0 <= gap <= 30:
                        self.char_intervals.append((ch, gap))
        else:
            self.combo = 0
        self.pace_timeline.append((max(0.0, t - (self.first_key_t or t)), self.correct_chars))
        if len(self.typed) >= self.target_len and self.finished_at is None:
            self.finished_at = t
        return correct

    def type_text(self, text: str, t: float, via: str = "key", word: str | None = None) -> int:
        correct = 0
        for i, ch in enumerate(text):
            if self.type_char(ch, t, via):
                correct += 1
        if word:
            self.word_commits.append(
                {
                    "t": round(t, 6),
                    "word": word,
                    "len": len(word),
                    "correct": correct,
                }
            )
            if len(word) >= 2:
                self.daci_chars += len(word)
        return correct

    def backspace(self, t: float) -> bool:
        if not self.typed:
            return False
        idx = len(self.typed) - 1
        removed = self.typed.pop()
        self.backspaces += 1
        if idx < len(self.target) and removed == self.target[idx]:
            self.huigai += 1
        self.combo = 0
        self.last_t = t
        if self.finished_at is not None:
            self.finished_at = None
        return True

    def enter(self, t: float) -> None:
        self.huiche += 1
        self.last_t = t

    def finish(self, t: float | None = None) -> None:
        if self.finished_at is None:
            self.finished_at = t if t is not None else (self.last_t or 0.0)

    def reset(self) -> None:
        self.typed.clear()
        self.events.clear()
        self.first_key_t = None
        self.last_t = None
        self.finished_at = None
        self.backspaces = 0
        self.huigai = 0
        self.huiche = 0
        self.key_presses = 0
        self.stroke_count = 0
        self.key_counts.clear()
        self.key_times.clear()
        self.combo = 0
        self.max_combo = 0
        self.pace_timeline.clear()
        self.word_commits.clear()
        self.daci_chars = 0
        self.char_intervals.clear()
        self.text_only = False
        self.daci_override = None
        self.daci_chars_override = 0

    # -- derived -------------------------------------------------------
    def slow_chars(self, limit: int = 5, threshold: float = 0.8) -> list[tuple[str, float]]:
        if not self.char_intervals:
            return []
        items = [(c, g) for c, g in self.char_intervals if g >= threshold]
        items.sort(key=lambda x: x[1], reverse=True)
        return items[:limit]

    def wrong_chars(self, limit: int = 12) -> list[dict]:
        out = []
        n = min(len(self.typed), len(self.target))
        for i in range(n):
            if self.typed[i] != self.target[i]:
                out.append(
                    {
                        "pos": i,
                        "expected": self.target[i],
                        "got": self.typed[i],
                    }
                )
                if len(out) >= limit:
                    break
        return out

    def progress(self, now: float) -> float:
        if not self.target_len:
            return 1.0
        return min(1.0, len(self.typed) / self.target_len)

    def stability(self) -> float:
        gaps = [g for _, g in self.char_intervals]
        if len(gaps) < 2:
            return 0.0
        m = statistics.fmean(gaps)
        if m <= 0:
            return 0.0
        return statistics.pstdev(gaps) / m

    def summary(self, now: float) -> dict:
        cpm, wpm = self.cpm_wpm(now)
        return {
            "speed": round(cpm, 2),
            "wpm": round(wpm, 2),
            "jijian": round(self.jijian(now), 3),
            "machang": round(self.machang(), 3),
            "accuracy": round(self.accuracy(), 2),
            "key_accuracy": round(self.key_accuracy(), 2),
            "length": self.target_len,
            "typed": self.typed_len,
            "correct": self.correct_chars,
            "wrong": self.wrong_final,
            "errors": self.errors,
            "backspaces": self.backspaces,
            "huigai": self.huigai,
            "huiche": self.huiche,
            "key_presses": self.key_presses,
            "strokes": self.stroke_count,
            "stroke_based": self.stroke_based,
            "max_combo": self.max_combo,
            "daci": (
                self.daci_override
                if self.daci_override is not None
                else sum(1 for w in self.word_commits if w.get("len", 0) >= 2)
            ),
            "daci_chars": (
                self.daci_chars_override
                if self.daci_override is not None
                else self.daci_chars
            ),
            "daci_rate": round(
                100.0
                * (
                    self.daci_chars_override
                    if self.daci_override is not None
                    else self.daci_chars
                )
                / self.target_len
                if self.target_len
                else 0.0,
                2,
            ),
            "daci_available": self.daci_override is not None or bool(self.word_commits),
            "time": round(self.elapsed(now), 3),
            "finished": self.finished,
            "rhythm_cv": round(self.stability(), 4),
            "text_only": self.text_only,
        }
