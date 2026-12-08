"""A small code-table input engine for 并击 practice.

The engine deliberately implements only what a follow-typing trainer needs:
map a stroke to code symbols, accumulate codes, look up candidates, commit on
scheme-defined lengths or on Space, and support digit selection and Backspace.
Scheme-specific extras (candidate paging, tone keys, etc.) are out of scope.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import time

from .chordmap import ChordMap, CodeTable

PUNCT = set(",.;:!?，。、；：！？…—～《》〈〉“”‘’（）【】「」『』")
_COMMANDS = {
    "{BACKSPACE}": "backspace",
    "{ENTER}": "enter",
    "{TAB}": "tab",
    "{ESC}": "esc",
    "{LEFT}": "left",
    "{RIGHT}": "right",
    "{UP}": "up",
    "{DOWN}": "down",
    "{HOME}": "home",
    "{END}": "end",
}


@dataclass
class EngineResult:
    committed: str = ""
    code: str = ""
    action: str = ""
    candidates: list[str] = field(default_factory=list)
    buffer: str = ""
    steps: int = 0
    unknown: bool = False
    message: str = ""
    codes: list[str] = field(default_factory=list)

    @property
    def pending(self) -> bool:
        return bool(self.buffer) and not self.committed and not self.action


class CodeInputEngine:
    def __init__(
        self,
        table: CodeTable,
        chord_map: ChordMap,
        auto_commit_lengths: list[int] | None = None,
        max_candidates: int = 8,
        auto_commit_delay_ms: int = 500,
    ):
        self.table = table
        self.chord_map = chord_map
        # These lengths auto-commit only when the code is a prefix of a longer
        # code, and only after a short pause.  Terminal codes always commit.
        self.auto_commit_lengths = set(
            [1, 2, 3, 4] if auto_commit_lengths is None else auto_commit_lengths
        )
        self.auto_commit_delay = max(0.05, auto_commit_delay_ms / 1000.0)
        self.max_candidates = max_candidates
        self.tokens: list[str] = []
        self.candidates: list[str] = []
        self.last_code = ""
        self.last_word = ""
        self.unknown_chords: dict[str, int] = {}
        self.history: list[tuple[str, str]] = []
        self._pending_deadline: float | None = None
        self._pending_code = ""
        self._pending_candidates: list[str] = []
        self._pending_codes: list[str] = []

    @property
    def buffer(self) -> str:
        return "".join(self.tokens)

    @property
    def steps(self) -> int:
        return len(self.tokens)

    def reset(self) -> None:
        self.tokens.clear()
        self.candidates.clear()
        self.last_code = ""
        self.last_word = ""
        self._clear_pending()

    def _clear_pending(self) -> None:
        self._pending_deadline = None
        self._pending_code = ""
        self._pending_candidates = []
        self._pending_codes = []

    def tick(self, now: float | None = None) -> EngineResult | None:
        """Commit a deferred prefix code when the user has paused."""
        if self._pending_deadline is None:
            return None
        now = time.perf_counter() if now is None else now
        if now < self._pending_deadline:
            return None
        code = self._pending_code
        candidates = self._pending_candidates
        codes = self._pending_codes
        self._clear_pending()
        self.candidates = list(candidates)
        if not candidates:
            return None
        result = self._commit(0)
        result.code = code
        result.codes = list(codes)
        return result

    def feed_stroke(
        self, keys: list[str] | tuple[str, ...], now: float | None = None
    ) -> EngineResult:
        self._clear_pending()
        decoded = self.chord_map.decode(keys)
        if not decoded.matched:
            key_text = "".join(sorted(keys))
            self.unknown_chords[key_text] = self.unknown_chords.get(key_text, 0) + 1
            return EngineResult(unknown=True, message=f"未知键位 {key_text}")
        action = ""
        for tok in decoded.codes:
            if tok.startswith("{") and tok.endswith("}"):
                action = _COMMANDS.get(tok, "")
                if not action:
                    return EngineResult(message=f"未实现命令 {tok}")
                continue
            if tok.startswith("$"):
                # 速录宝 command codes; not needed for follow typing.
                continue
            self.tokens.append(tok)
        if action in ("backspace",):
            if not self.tokens:
                return EngineResult(action="backspace", buffer="")
            self.tokens.pop()
        if action:
            result = EngineResult(
                action=action,
                buffer=self.buffer,
                steps=self.steps,
                candidates=list(self.candidates),
                codes=list(decoded.codes),
            )
            return result
        result = self._maybe_commit(now)
        result.codes = list(decoded.codes)
        return result

    # -- actions -------------------------------------------------------
    def space(self) -> EngineResult:
        self._clear_pending()
        if self.buffer:
            exact = self.table.lookup(self.buffer)
            if exact:
                self.candidates = exact[: self.max_candidates]
                return self._commit(0)
            if len(self.buffer) == 1 and self.buffer in PUNCT:
                return self._commit_literal(self.buffer)
            if self.table.has_prefix(self.buffer):
                return EngineResult(
                    buffer=self.buffer,
                    steps=self.steps,
                    candidates=list(self.candidates),
                    message="编码未完成",
                )
            bad = self.buffer
            self.reset()
            return EngineResult(unknown=True, message=f"码表无此码 {bad}")
        if self.candidates:
            return self._commit(0)
        return EngineResult()

    def select(self, index: int) -> EngineResult:
        self._clear_pending()
        if 0 <= index < len(self.candidates):
            return self._commit(index)
        return EngineResult(message="没有这个候选")

    def backspace(self) -> EngineResult:
        self._clear_pending()
        if self.tokens:
            self.tokens.pop()
            self._evaluate(clear_on_miss=False)
            return EngineResult(buffer=self.buffer, steps=self.steps, candidates=list(self.candidates))
        return EngineResult(action="backspace")

    def cancel(self) -> EngineResult:
        had = bool(self.buffer)
        self.reset()
        return EngineResult(message="已清除编码" if had else "")

    # -- internals -----------------------------------------------------
    def _evaluate(self, clear_on_miss: bool = True) -> None:
        code = self.buffer
        if not code:
            self.candidates.clear()
            return
        exact = self.table.lookup(code)
        prefix = self.table.has_prefix(code)
        if exact:
            self.candidates = exact[: self.max_candidates]
        elif prefix:
            self.candidates = self.table.prefix_candidates(code, self.max_candidates)
        else:
            self.candidates = []
            if clear_on_miss and not (len(code) == 1 and code in PUNCT):
                self.tokens.clear()

    def _maybe_commit(self, now: float | None = None) -> EngineResult:
        code = self.buffer
        if not code:
            return EngineResult()
        exact = self.table.lookup(code)
        prefix = self.table.has_prefix(code)
        if exact:
            self.candidates = exact[: self.max_candidates]
            if not prefix:
                # The code cannot be extended: commit it immediately.  This is
                # what makes 简码/一简 and complete 二字词/四字词 feel direct.
                return self._commit(0)
            if len(code) in self.auto_commit_lengths:
                # A valid short code that is also the prefix of a longer one.
                # Do not consume it immediately: wait a moment for the next
                # chord, otherwise a full code can never be typed.
                now = time.perf_counter() if now is None else now
                self._pending_deadline = now + self.auto_commit_delay
                self._pending_code = code
                self._pending_candidates = list(self.candidates)
                self._pending_codes = list(self.tokens)
                return EngineResult(
                    buffer=code,
                    steps=self.steps,
                    candidates=list(self.candidates),
                )
            return EngineResult(
                buffer=code,
                steps=self.steps,
                candidates=list(self.candidates),
            )
        if prefix:
            self.candidates = self.table.prefix_candidates(code, self.max_candidates)
            return EngineResult(
                buffer=code,
                steps=self.steps,
                candidates=list(self.candidates),
            )
        if len(code) == 1 and code in PUNCT:
            return self._commit_literal(code)
        bad = code
        self.tokens.clear()
        self.candidates.clear()
        return EngineResult(unknown=True, message=f"码表无此码 {bad}")

    def _commit(self, index: int) -> EngineResult:
        if not self.candidates:
            return EngineResult()
        word = self.candidates[index]
        code = self.buffer
        self.last_code = code
        self.last_word = word
        self.history.append((code, word))
        self.tokens.clear()
        self.candidates.clear()
        self._clear_pending()
        return EngineResult(committed=word, code=code, buffer="", steps=0)

    def _commit_literal(self, text: str) -> EngineResult:
        self.last_code = text
        self.last_word = text
        self.history.append((text, text))
        self.tokens.clear()
        self.candidates.clear()
        self._clear_pending()
        return EngineResult(committed=text, code=text, buffer="", steps=0)

    def pending_text(self) -> str:
        if not self.buffer:
            return ""
        cand = "/".join(self.candidates[:5]) if self.candidates else "…"
        return f"{self.buffer}  {cand}"


def load_engine(
    dict_path: str,
    map_path: str,
    auto_commit_lengths: list[int] | None = None,
    max_candidates: int = 8,
    auto_commit_delay_ms: int = 500,
) -> CodeInputEngine:
    table = CodeTable.load(dict_path)
    chord_map = ChordMap.load(map_path)
    return CodeInputEngine(
        table,
        chord_map,
        auto_commit_lengths,
        max_candidates,
        auto_commit_delay_ms,
    )


@dataclass
class DemoPaths:
    dict_path: str
    map_path: str


def demo_paths() -> DemoPaths:
    from pathlib import Path

    here = Path(__file__).resolve().parent
    return DemoPaths(
        dict_path=str(here / "demo" / "dict.txt"),
        map_path=str(here / "demo" / "map.txt"),
    )
