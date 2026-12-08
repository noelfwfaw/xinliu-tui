"""Code-hint dictionaries (word -> code).

These files are only used to show a typing hint; they never drive input.
Expected format is one entry per line::

    一下<TAB>y`
    一个<TAB>Uy

Both ``word<TAB>code`` and ``word code`` are accepted.  A UTF-8 BOM is
ignored, and GB18030 files are decoded too.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DICT_DIR = PROJECT_ROOT / "dicts"

_LINE_SPLIT = re.compile(r"\t+|\s{2,}")


@dataclass(slots=True)
class CodeHint:
    word: str
    code: str


class HintDict:
    def __init__(
        self, words: dict[str, str] | None = None, name: str = ""
    ) -> None:
        self.words = {w: c for w, c in (words or {}).items() if w and c}
        self.max_len = max((len(w) for w in self.words), default=1)
        self.name = name

    @classmethod
    def load(cls, path: str | Path) -> "HintDict":
        p = Path(path)
        raw = p.read_bytes()
        text = None
        for encoding in ("utf-8-sig", "gb18030", "big5"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = raw.decode("utf-8", errors="replace")
        words: dict[str, str] = {}
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("//"):
                continue
            if "\t" in line:
                word, code = line.split("\t", 1)
            else:
                parts = line.split(None, 1)
                if len(parts) != 2:
                    continue
                word, code = parts
            word = word.strip()
            code = code.strip()
            if word and code:
                words[word] = code
        return cls(words, name=p.name)

    def hint_at(self, text: str, pos: int) -> CodeHint | None:
        """Find a dictionary word at/covering ``pos`` and return its code."""
        return _lookup(text, pos, self.words, self.max_len)


def _lookup(
    text: str, pos: int, words: dict[str, str], max_len: int
) -> CodeHint | None:
    if not words or pos < 0 or pos >= len(text):
        return None
    lower = max(0, pos - max_len + 1)
    # First prefer a word starting exactly at the current position.
    for length in range(min(max_len, len(text) - pos), 0, -1):
        word = text[pos : pos + length]
        code = words.get(word)
        if code:
            return CodeHint(word, code)
    # If we are in the middle of a word, look backwards for a match that
    # still covers the current position.
    for start in range(pos - 1, lower - 1, -1):
        for length in range(min(max_len, len(text) - start), 0, -1):
            if start + length <= pos:
                continue
            word = text[start : start + length]
            code = words.get(word)
            if code:
                return CodeHint(word, code)
    return None


def discover_dict_files(directory: str | Path | None = None) -> list[Path]:
    d = Path(directory) if directory else DEFAULT_DICT_DIR
    if not d.is_dir():
        return []
    files = [
        p
        for p in sorted(d.glob("*.txt"))
        if p.is_file() and p.name.lower() not in ("readme.txt",)
    ]
    return files


def code_hint(
    text: str, pos: int, words: dict[str, str], max_len: int = 0
) -> CodeHint | None:
    if not words:
        return None
    if not max_len:
        max_len = max((len(w) for w in words), default=1)
    return _lookup(text, pos, words, max_len)


def word_spans(
    text: str, words: dict[str, str], max_len: int = 0
) -> list[tuple[int, int]]:
    """Greedy longest-match, non-overlapping dictionary word spans."""
    if not words or not text:
        return []
    if not max_len:
        max_len = max((len(w) for w in words), default=1)
    spans: list[tuple[int, int]] = []
    pos = 0
    size = len(text)
    while pos < size:
        found = None
        for length in range(min(max_len, size - pos), 0, -1):
            if text[pos : pos + length] in words:
                found = (pos, pos + length)
                break
        if found:
            spans.append(found)
            pos = found[1]
        else:
            pos += 1
    return spans


def word_color_styles(
    text: str,
    words: dict[str, str],
    max_len: int = 0,
    colors: int = 6,
) -> dict[int, str]:
    """Map character positions of dictionary words to rotating word styles.

    Consecutive word spans never share a color; the recent three colors are
    avoided so two nearby words are easy to tell apart.
    """
    styles: dict[int, str] = {}
    recent: list[int] = []
    for start, end in word_spans(text, words, max_len):
        for color in range(colors):
            if color not in recent:
                break
        else:
            color = 0
        recent.append(color)
        recent = recent[-3:]
        style = f"word{color}"
        for i in range(start, end):
            styles[i] = style
    return styles
