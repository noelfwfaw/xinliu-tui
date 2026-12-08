"""Compatibility readers for user-supplied 速录宝-style scheme files.

Nothing from a third-party package is shipped here.  The app only reads files
the user already has (for example their own 空明码 dictionary and key map) and
uses them at runtime.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

from ..events import LEFT_KEYS, RIGHT_KEYS, SPACE_KEYS


def _read_text(path: str | os.PathLike[str]) -> str:
    raw = Path(path).read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", errors="replace")


@dataclass(slots=True)
class DecodedStroke:
    codes: list[str]
    matched: bool
    full_match: bool = False
    left_match: bool = False
    right_match: bool = False
    keys: tuple[str, ...] = ()


class ChordMap:
    """Map a set of simultaneously held keys to one or two code symbols.

    The user's key map contains entries such as ``sv=S`` and ``j.=J``.  A
    physical stroke can contain a left-hand chord and a right-hand chord at the
    same time; when no entry exists for the whole set, each hand is looked up
    independently and the outputs are concatenated left-to-right.
    """

    def __init__(self, mapping: dict[frozenset[str], str] | None = None):
        self.mapping = mapping or {}
        self.duplicates: list[tuple[str, str, str]] = []

    @classmethod
    def load(cls, path: str | os.PathLike[str]) -> "ChordMap":
        cm = cls()
        for lineno, line in enumerate(_read_text(path).splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#") or line.startswith(";;"):
                continue
            if "=" not in line:
                continue
            left, right = line.split("=", 1)
            keys = tuple(ch.lower() for ch in left.strip() if not ch.isspace())
            if not keys:
                continue
            fs = frozenset(keys)
            if fs in cm.mapping and cm.mapping[fs] != right:
                cm.duplicates.append(("".join(keys), cm.mapping[fs], right))
                continue
            cm.mapping[fs] = right
        return cm

    def __len__(self) -> int:
        return len(self.mapping)

    def decode(self, keys: list[str] | tuple[str, ...]) -> DecodedStroke:
        filtered = tuple(
            k for k in keys if k not in ("shift", "ctrl", "alt", "win", "capslock")
        )
        fs = frozenset(filtered)
        if fs in self.mapping:
            out = self.mapping[fs]
            return DecodedStroke([out], True, full_match=True, keys=filtered)
        left = frozenset(k for k in filtered if k in LEFT_KEYS)
        right = frozenset(k for k in filtered if k in RIGHT_KEYS)
        space = frozenset(k for k in filtered if k in SPACE_KEYS)
        codes: list[str] = []
        lm = rm = False
        if left and left in self.mapping:
            codes.append(self.mapping[left])
            lm = True
        if space and space in self.mapping:
            codes.append(self.mapping[space])
        if right and right in self.mapping:
            codes.append(self.mapping[right])
            rm = True
        return DecodedStroke(
            codes=codes,
            matched=bool(codes),
            left_match=lm,
            right_match=rm,
            keys=filtered,
        )

    def chords_by_length(self) -> dict[int, int]:
        out: dict[int, int] = {}
        for fs in self.mapping:
            out[len(fs)] = out.get(len(fs), 0) + 1
        return dict(sorted(out.items()))


class CodeTable:
    """A ``code word1 word2 ...`` table, with fast exact and prefix lookups."""

    def __init__(self, entries: dict[str, list[str]] | None = None):
        self.entries = entries or {}
        self.codes = sorted(self.entries)
        self.max_code_len = max((len(c) for c in self.codes), default=0)

    @classmethod
    def load(cls, path: str | os.PathLike[str], *, limit: int = 0) -> "CodeTable":
        entries: dict[str, list[str]] = {}
        count = 0
        for line in _read_text(path).splitlines():
            line = line.strip()
            if not line or line.startswith(";;") or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            code, words = parts[0], parts[1:]
            entries.setdefault(code, []).extend(words)
            count += 1
            if limit and count >= limit:
                break
        return cls(entries)

    def __len__(self) -> int:
        return len(self.entries)

    def lookup(self, code: str) -> list[str]:
        return self.entries.get(code, [])

    def has_prefix(self, code: str) -> bool:
        """True when a strictly longer code starts with ``code``."""
        if not code:
            return bool(self.codes)
        import bisect

        i = bisect.bisect_left(self.codes, code)
        while i < len(self.codes) and self.codes[i] == code:
            i += 1
        return i < len(self.codes) and self.codes[i].startswith(code)

    def prefix_candidates(self, code: str, limit: int = 8) -> list[str]:
        """Words for the shortest codes that extend ``code`` (best effort)."""
        import bisect

        out: list[str] = []
        i = bisect.bisect_left(self.codes, code)
        while i < len(self.codes) and len(out) < limit:
            c = self.codes[i]
            if not c.startswith(code):
                break
            for w in self.entries.get(c, []):
                if w not in out:
                    out.append(w)
                if len(out) >= limit:
                    break
            i += 1
        return out


def find_sulubao_scheme(root: str | os.PathLike[str]) -> tuple[str, str] | None:
    """Locate a dictionary and key map inside a user's 速录宝 directory.

    This is a convenience for interoperability; the program does not modify or
    redistribute those files.
    """
    root = Path(root)
    if not root.exists():
        return None
    if (root / "MasterDit.shp").is_file():
        dicts = [root / "MasterDit.shp"]
    else:
        dicts = list(root.glob("dict/**/MasterDit.shp"))
    if not dicts:
        return None
    preferred = [p for p in dicts if "空明码" in str(p)]
    dict_path = preferred[0] if preferred else dicts[0]

    zf_roots = [root / "zf", root.parent / "zf", root.parent.parent / "zf"]
    maps: list[Path] = []
    for z in zf_roots:
        if z.is_dir():
            maps.extend(z.glob("*键位*.txt"))
            maps.extend(z.glob("*.txt"))
            if maps:
                break
    map_path = None
    if maps:
        preferred_maps = [p for p in maps if "空明" in p.name]
        map_path = preferred_maps[0] if preferred_maps else maps[0]
    if map_path is None:
        # Some schemes embed a textual map in the dict folder.
        for name in ("map.txt", "map.shp"):
            candidate = dict_path.parent / name
            if candidate.is_file():
                map_path = candidate
                break
    if map_path is None:
        return None
    return str(dict_path), str(map_path)
