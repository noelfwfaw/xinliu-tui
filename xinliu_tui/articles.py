"""Article loading and normalization.

The built-in samples are original text written for this project.  User text
files are never bundled with the program; they are read from the configured
folder (UTF-8 / GB18030 / UTF-16 are auto-detected).
"""

from __future__ import annotations

from dataclasses import dataclass
import glob
import os
import random
from pathlib import Path
import re
import unicodedata

try:  # Apache-2.0 OpenCC dictionaries (optional at runtime)
    from opencc import OpenCC

    _T2S = OpenCC("t2s")
except Exception:  # pragma: no cover - keep working without the package
    _T2S = None

_ZW = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u200e\u200f\ufeff"), None)
_WS_RE = re.compile(r"\s+")
_SENTENCE_ENDS = "。！？!?…"
_CLAUSE_ENDS = "，,；;：:、"
SEGMENT_SIZES = (50, 100, 200, 300, 500, 1000, 2000)
_CJK_PUNCT = set("，。！？；：、（）【】《》“”‘’…—～")
_ASCII_PUNCT = {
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
}


def _is_cjk(ch: str) -> bool:
    if not ch:
        return False
    code = ord(ch)
    return (
        0x3400 <= code <= 0x9FFF
        or 0xF900 <= code <= 0xFAFF
        or 0x20000 <= code <= 0x2FA1F
    )


def normalize_punctuation(text: str) -> str:
    """Convert ASCII punctuation to Chinese forms in Chinese context.

    English sentences, decimals, clock times and thousands separators are
    left alone; a mark is only converted when it touches Chinese text (or
    Chinese punctuation).
    """
    out: list[str] = []
    quote_open = True
    size = len(text)
    for i, ch in enumerate(text):
        prev = text[i - 1] if i > 0 else ""
        nxt = text[i + 1] if i + 1 < size else ""
        context = (
            _is_cjk(prev)
            or _is_cjk(nxt)
            or prev in _CJK_PUNCT
            or nxt in _CJK_PUNCT
        )
        if ch == '"' and context:
            out.append("“" if quote_open else "”")
            quote_open = not quote_open
            continue
        mapped = _ASCII_PUNCT.get(ch)
        if not mapped or not context:
            out.append(ch)
            continue
        # Keep decimals, clock times and thousands separators.
        if ch in (".", ":", ",") and prev.isdigit() and nxt.isdigit():
            out.append(ch)
        elif ch == "." and nxt == ".":
            out.append(ch)
        else:
            out.append(mapped)
    return "".join(out)


def closest_segment_size(value: int | float | str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = 200
    number = max(50, number)
    return min(SEGMENT_SIZES, key=lambda size: abs(size - number))



def normalize_text(text: str, *, keep_paragraphs: bool = False) -> str:
    text = unicodedata.normalize("NFC", text).translate(_ZW)
    if _T2S is not None:
        text = _T2S.convert(text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    text = normalize_punctuation(text)
    if keep_paragraphs:
        text = re.sub(r"[ \u3000]+\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()
    # A follow-typing target is one logical stream; line breaks become spaces
    # so the player never has to press Enter to advance a line.
    text = text.replace("\n", " ")
    text = _WS_RE.sub(" ", text)
    return text.strip()


@dataclass(slots=True)
class Article:
    title: str
    text: str
    source: str = "builtin"
    category: str = ""
    article_id: str = ""

    @property
    def length(self) -> int:
        return len(self.text)

    def segments(self, max_chars: int = 320) -> list[str]:
        return split_segments(self.text, max_chars)


def split_segments(text: str, max_chars: int = 320) -> list[str]:
    text = normalize_text(text)
    if len(text) <= max_chars:
        return [text] if text else []
    # Prefer to break after sentence-final punctuation.
    parts: list[str] = []
    buf = ""
    for ch in text:
        buf += ch
        if len(buf) >= max_chars:
            cut = max(
                buf.rfind("。"),
                buf.rfind("！"),
                buf.rfind("？"),
                buf.rfind("；"),
                buf.rfind("，"),
            )
            if cut >= max_chars // 2:
                parts.append(buf[: cut + 1].strip())
                buf = buf[cut + 1 :]
            else:
                parts.append(buf.strip())
                buf = ""
    if buf.strip():
        parts.append(buf.strip())
    return [p for p in parts if p]


def random_passage(
    articles: list[Article] | tuple[Article, ...],
    chars: int = 100,
    rng: random.Random | None = None,
) -> tuple[Article, str] | None:
    """Pick a random ~chars-long passage from a random article.

    Starts and ends on sentence boundaries where possible, so the target is a
    readable excerpt rather than a cut through the middle of a sentence.
    """
    rng = rng or random.Random()
    target = max(20, min(5000, int(chars or 100)))
    pool = [a for a in articles if a.text and len(a.text) >= max(20, target // 2)]
    if not pool:
        pool = [a for a in articles if a.text.strip()]
    if not pool:
        return None
    article = rng.choice(pool)
    text = article.text
    n = len(text)
    if n <= target:
        return article, text

    starts = [0]
    for i, ch in enumerate(text):
        if ch in _SENTENCE_ENDS and i + 1 < n:
            j = i + 1
            while j < n and text[j] == " ":
                j += 1
            if j < n:
                starts.append(j)
    room = max(20, int(target * 0.6))
    valid = [s for s in starts if n - s >= room]
    start = rng.choice(valid) if valid else 0

    ideal = start + target
    ends = [
        i + 1
        for i, ch in enumerate(text)
        if ch in _SENTENCE_ENDS and i + 1 > start
    ]
    choices = [e for e in ends if start + room <= e <= start + int(target * 1.6)]
    if choices:
        end = min(choices, key=lambda e: abs(e - ideal))
    else:
        end = min(n, max(start + room, ideal))
    passage = text[start:end].strip()
    if len(passage) < room:
        passage = text[start : min(n, start + target)].strip()
    return article, passage


def _decode(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    for enc in ("utf-8", "gb18030", "big5"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def load_text_file(path: str | os.PathLike[str]) -> Article:
    p = Path(path)
    raw = p.read_bytes()
    text = _decode(raw)
    stem = p.stem
    lines = text.splitlines()
    title = stem
    # A short first line is a natural title; the rest is the body.
    if lines and 0 < len(lines[0].strip()) <= 40 and len(lines) > 1:
        title = lines[0].strip().lstrip("#").strip() or stem
        body = "\n".join(lines[1:])
    else:
        body = text
    return Article(
        title=title,
        text=normalize_text(body),
        source=str(p),
        category="file",
        article_id=p.stem,
    )


BUILTIN: list[Article] = [
    Article(
        title="并击的节奏",
        category="练习",
        article_id="builtin-rhythm",
        text=normalize_text(
            "并击的要点不是用力，而是让两只手像鼓点一样同时落下。"
            "刚开始练习时，先把每一组键位拆开看清楚，再慢慢加快。"
            "手腕放松，指尖轻触，按下去要齐，抬起来也要齐。"
            "当一组键位能够在同一瞬间完成，击键数会下降，速度却会上升。"
            "记录每一次并击的间隔，比单纯追求快更有意义。"
            "稳定的节奏来自重复，也来自对错误的耐心修正。"
            "今天比昨天少一次多余的抬手，就是进步。"
        ),
    ),
    Article(
        title="清晨的练习",
        category="散文",
        article_id="builtin-morning",
        text=normalize_text(
            "清晨的窗台上有一层很薄的光，键盘的声音在房间里显得格外清楚。"
            "我把昨天出错最多的几个字挑出来，重新打了一遍。"
            "第一遍还是有些犹豫，第二遍手指已经记住了位置。"
            "练习并不总是有趣的，但每一次准确的落键都会留下痕迹。"
            "等到文章打完，杯子里的水已经凉了，屏幕上的数字却比昨天好看。"
            "我关掉计时器，活动了一下手腕，准备开始新的一天。"
        ),
    ),
    Article(
        title="小路与远山",
        category="散文",
        article_id="builtin-path",
        text=normalize_text(
            "村口有一条窄窄的小路，路两旁长着不知名的野草。"
            "下雨之后，泥土的气息会一直飘到院子里。"
            "沿着小路往远处走，可以看见一座颜色很淡的山。"
            "山并不高，却总在傍晚的时候挡住最后一缕阳光。"
            "小时候我以为走到路的尽头就能摸到山，后来才知道路会转弯。"
            "很多年以后再回来，小路还在，山也还在，只是走路的人换了一批。"
            "我在路口站了一会儿，听见远处传来收工回家的脚步声。"
        ),
    ),
    Article(
        title="A Quiet Keyboard",
        category="English",
        article_id="builtin-english",
        text=normalize_text(
            "A quiet keyboard does not mean a slow one. "
            "The best rhythm is the one you can keep for an hour without tension. "
            "Press each key with the least force that still registers, "
            "and let the hands return to their home position. "
            "Accuracy first, then speed, then speed again with accuracy. "
            "A short daily session beats a long session once a week."
        ),
    ),
    Article(
        title="并击演示",
        category="演示",
        article_id="demo",
        text=normalize_text("我们一起练习并击节奏每天进步键盘声音准确快慢好"),
    ),
]


class ArticleLibrary:
    def __init__(self, dirs: list[str | os.PathLike[str]] | None = None):
        self.articles: list[Article] = list(BUILTIN)
        self.dirs = [Path(d) for d in (dirs or [])]
        for d in self.dirs:
            self._load_dir(d)

    def _load_dir(self, directory: Path) -> None:
        if not directory.is_dir():
            return
        for path in sorted(directory.glob("*.txt")):
            try:
                art = load_text_file(path)
            except OSError:
                continue
            if art.text:
                self.articles.append(art)

    def list(self) -> list[Article]:
        return list(self.articles)

    def get(self, name: str) -> Article | None:
        if not name:
            return None
        key = name.lower()
        for art in self.articles:
            if art.article_id.lower() == key or art.title.lower() == key:
                return art
            if art.article_id and key in art.article_id.lower():
                return art
            if key in art.title.lower():
                return art
        return None

    def pick(self, rng: random.Random | None = None, category: str | None = None) -> Article:
        pool = self.articles
        if category:
            pool = [a for a in self.articles if a.category == category]
            if not pool:
                pool = self.articles
        rng = rng or random.Random()
        return rng.choice(pool)


def discover_dirs(extra: list[str] | None = None) -> list[Path]:
    here = Path(__file__).resolve().parent.parent
    dirs = [here / "articles"]
    env = os.environ.get("XINLIU_ARTICLES")
    if env:
        dirs.append(Path(env))
    if extra:
        dirs.extend(Path(p) for p in extra if str(p).strip())
    seen: set[str] = set()
    out: list[Path] = []
    for d in dirs:
        key = str(d.resolve()) if d.exists() else str(d)
        if key in seen:
            continue
        seen.add(key)
        out.append(d)
    return out
