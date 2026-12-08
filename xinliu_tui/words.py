"""Dictionary-based word segmentation for 打词 statistics.

The external IME does not expose word boundaries.  When the user points us at
their own 速录宝/空明码 dictionary we can still count multi-character words:
the target text is segmented with a maximum-match pass, and a word counts once
the corresponding characters have been typed correctly.

This module does not implement an input method; it only reads words for
analysis.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from .schemes.chordmap import CodeTable

_CJK = re.compile(r"[\u3400-\u9fff]")


def _is_word(text: str) -> bool:
    return len(text) >= 2 and bool(_CJK.search(text)) and not any(
        ch.isspace() for ch in text
    )


@dataclass(slots=True)
class WordHit:
    start: int
    end: int
    word: str


class WordSegmenter:
    def __init__(
        self,
        words: set[str] | None = None,
        max_len: int = 8,
        *,
        table: CodeTable | None = None,
        text: str | None = None,
    ):
        self.words = {w for w in (words or set()) if _is_word(w)}
        self.max_len = max_len
        self.table = table
        self.text = text

    @classmethod
    def from_code_table(
        cls, table: CodeTable, text: str | None = None
    ) -> "WordSegmenter":
        words: set[str] = set()
        for candidates in table.entries.values():
            for word in candidates:
                if (
                    _is_word(word)
                    and len(word) <= 12
                    and (text is None or word in text)
                ):
                    words.add(word)
        max_len = max((len(w) for w in words), default=8)
        return cls(words, max(2, min(16, max_len)), table=table, text=text)

    def for_text(self, text: str) -> "WordSegmenter":
        if self.table is None:
            return self
        return WordSegmenter.from_code_table(self.table, text)

    @classmethod
    def from_file(cls, path: str | Path) -> "WordSegmenter":
        words = set()
        for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            for token in line.replace("\t", " ").split():
                if _is_word(token):
                    words.add(token)
        return cls(words)

    def segment(self, text: str) -> list[WordHit]:
        out: list[WordHit] = []
        i = 0
        n = len(text)
        while i < n:
            found = False
            low = min(self.max_len, n - i)
            for length in range(low, 1, -1):
                word = text[i : i + length]
                if word in self.words:
                    out.append(WordHit(i, i + length, word))
                    i += length
                    found = True
                    break
            if not found:
                i += 1
        return out

    def typed_word_stats(self, target: str, typed: str) -> tuple[int, int]:
        """Return (multi-character words fully typed, characters in them)."""
        hits = self.segment(target)
        words = 0
        chars = 0
        for hit in hits:
            if typed[hit.start : hit.end] == target[hit.start : hit.end]:
                words += 1
                chars += hit.end - hit.start
        return words, chars
