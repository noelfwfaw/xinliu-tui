"""On-demand web article fetching (memory only).

The TUI never crawls by itself.  A fetch only happens when the user types or
pastes a URL in the 网络 panel.  The fetched text is kept in memory for the
current session and is not written to the article folder or to history text.
"""

from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
import html
import os
from pathlib import Path
import queue
import random
import re
import ssl
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .articles import Article, normalize_text

try:  # prefer the bundled CA store when the interpreter lacks one
    import certifi

    _SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
except Exception:  # pragma: no cover - certifi is optional
    _SSL_CONTEXT = ssl.create_default_context()

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "XinLiuTUI/0.7"
)
_MAX_BYTES = 2_000_000
_BLOCK_TAGS = {
    "p",
    "h1",
    "h2",
    "h3",
    "h4",
    "li",
    "blockquote",
    "article",
    "section",
    "div",
    "br",
}
_SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "footer", "form"}
_MIDDLE_DOTS = "·•・‧∙⋅"
_BOILERPLATE_MARKERS = (
    "分享让更多人看到",
    "人民日报社概况",
    "责任编辑：",
    "原标题：",
    "扫一扫",
    "为了更好的保护作品版权",
    "请您至“纵横小说App”",
)
# Footer/navigation text that must never become typing material.  These are
# searched near the end of a page so a legitimate phrase early in an article
# is not truncated.
_FOOTER_MARKERS = (
    "审批码",
    "审批编号",
    "审批号",
    "网站标识码",
    "ICP备",
    "备案号",
    "公网安备",
    "版权所有",
    "版权声明",
    "Copyright",
    "主办：",
    "主办单位",
    "承办：",
    "承办单位",
    "技术支持",
    "网站地图",
    "联系我们",
    "违法和不良信息举报",
    "举报电话",
    "举报邮箱",
    "邮政编码",
    "邮编",
    "访问量",
    "浏览次数",
    "经营许可证",
    "营业执照",
)
_URL_RE = re.compile(
    r"(?:https?://|www\.)[^\s，。；：！？、）】」』》\"'<>\u4e00-\u9fff]+",
    re.I,
)
_LITERARY_LABELS = (
    "抒情散文",
    "情感文章",
    "爱情散文",
    "心情故事",
    "爱情故事",
    "人生感悟",
    "情感故事",
    "经典散文",
    "散文诗",
    "哲理文章",
    "励志文章",
    "校园文章",
    "亲情文章",
    "友情文章",
)


def clean_web_text(text: str) -> str:
    """Drop separator dots, URLs and common page boilerplate from fetched text."""
    for char in _MIDDLE_DOTS:
        text = text.replace(char, " ")
    text = _URL_RE.sub(" ", text)
    for marker in _BOILERPLATE_MARKERS:
        index = text.find(marker)
        if index > 60:
            text = text[:index]
            break
    # A footer marker is only trusted in the latter part of the page.
    cutoff = max(60, int(len(text) * 0.55))
    footer_at = len(text)
    for marker in _FOOTER_MARKERS:
        index = text.find(marker, cutoff)
        if index != -1:
            footer_at = min(footer_at, index)
    if footer_at < len(text):
        text = text[:footer_at]
    stripped = text.lstrip()
    for label in _LITERARY_LABELS:
        if stripped.startswith(label):
            text = stripped[len(label) :].lstrip(" ：:·-")
            break
    text = normalize_text(text)
    # Remove layout spaces.  Only spaces between two Latin letters survive so
    # English phrases stay readable; Chinese, numbers and punctuation join up.
    text = re.sub(r"(?<![A-Za-z])\s+|\s+(?![A-Za-z])", "", text)
    return text


def clean_novel_title(title: str) -> str:
    title = re.split(r"\s*[_–—]\s*", title, maxsplit=1)[0].strip()
    return title


def clean_novel_text(text: str) -> str:
    """Remove promo/watermark fragments that novel sites put around chapters."""
    text = re.sub(
        r"^\*?本书[^。！？!?]{0,40}?(?:免|免费)[。！？!?]?", "", text
    ).strip()
    # 小说阅读网 prefixes chapters with "分类+字数", e.g. 仙侠奇缘65.85万.
    text = re.sub(r"^[\u4e00-\u9fff]{2,10}\d+(?:\.\d+)?万", "", text).strip()
    # Some sites repeat a watermark to defeat copy/paste.
    text = re.sub(r"[下载载纵横小说看全文]{10,}", "", text)
    return text.strip()


class _TextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.blocks: list[str] = []
        self.p_blocks: list[str] = []
        self._buf: list[str] = []
        self._in_title = False
        self._skip = 0
        self._p_depth = 0

    def _flush(self) -> None:
        text = normalize_text("".join(self._buf))
        self._buf.clear()
        if text:
            self.blocks.append(text)
            if self._p_depth:
                self.p_blocks.append(text)

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in _SKIP_TAGS:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "p":
            self._p_depth += 1
            self._flush()
        elif tag in _BLOCK_TAGS:
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS:
            if self._skip:
                self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag == "p":
            self._flush()
            self._p_depth = max(0, self._p_depth - 1)
        elif tag in _BLOCK_TAGS:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._in_title:
            self.title += data
        self._buf.append(data)

    def close(self) -> None:
        super().close()
        self._flush()


def html_to_text(source: str) -> tuple[str, str]:
    parser = _TextParser()
    parser.feed(source)
    parser.close()
    title = clean_web_text(parser.title)
    # Prefer real <p> paragraphs (article body) over navigation/boilerplate.
    blocks = (
        parser.p_blocks
        if sum(len(b) for b in parser.p_blocks) >= 80
        else parser.blocks
    )
    text = clean_web_text(" ".join(blocks))
    return title, text


def _decode(raw: bytes, content_type: str) -> str:
    charset = ""
    match = re.search(r"charset=([\w-]+)", content_type or "", re.I)
    if match:
        charset = match.group(1)
    if not charset:
        head = raw[:4096].decode("ascii", errors="ignore")
        match = re.search(r"<meta[^>]+charset=[\"']?([\w-]+)", head, re.I)
        if match:
            charset = match.group(1)
    for encoding in (charset, "utf-8", "gb18030", "big5"):
        if not encoding:
            continue
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def fetch_article(url: str, timeout: float = 10.0) -> Article:
    """Fetch one http(s) URL and extract its readable text."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("只支持 http/https 链接")
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": _UA,
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )
    with urllib.request.urlopen(
        request, timeout=timeout, context=_SSL_CONTEXT
    ) as response:
        raw = response.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raw = raw[:_MAX_BYTES]
        content_type = response.headers.get("Content-Type", "")
    text = _decode(raw, content_type)
    if "html" in content_type.lower() or "<html" in text[:2000].lower():
        title, body = html_to_text(text)
    else:
        title, body = "", clean_web_text(text)
    if not body.strip():
        raise ValueError("没有提取到正文")
    title = clean_web_text(title).strip() or parsed.netloc
    return Article(
        title=title,
        text=body,
        source=url,
        category="web",
        article_id="web",
    )


# Public RSS feeds used when 随机 is asked to fetch from the web.  They are a
# starting point, not a crawler: one feed and one article are fetched per draw.
PRESET_FEEDS: tuple[str, ...] = (
    "https://www.chinanews.com.cn/rss/scroll-news.xml",
    "https://www.chinanews.com.cn/rss/china.xml",
    "https://www.chinanews.com.cn/rss/world.xml",
    "https://www.chinanews.com.cn/rss/society.xml",
    "https://www.chinanews.com.cn/rss/culture.xml",
    "https://www.chinanews.com.cn/rss/finance.xml",
    "https://www.people.com.cn/rss/culture.xml",
    "https://www.people.com.cn/rss/politics.xml",
)

# Chinese essays, culture and long-form feeds curated from
# https://github.com/xiangyugongzuoliu/awesome-rss-feeds-list
# (cn-essays / cn-lifestyle / cn-newsletters OPML files).  A small subset is
# shipped so a draw stays quick; users can import a whole OPML file through
# ~/.xinliu-tui/web_sources.txt with an ``opml:path`` line.
CURATED_FEEDS: tuple[str, ...] = (
    "https://www.ruanyifeng.com/blog/atom.xml",
    "https://yihui.org/cn/index.xml",
    "https://www.changhai.org/feed.xml",
    "https://www.physixfan.com/feed",
    "https://headsalon.org/feed",
    "https://www.wangpei.net/feed",
    "https://www.biede.com/feed",
    "https://www.digforfire.net/?feed=rss2",
    "https://www.yystv.cn/rss/feed",
    "https://www.solidot.org/index.rss",
    "https://www.loyhome.com/feed",
    "https://www.kuact.com/index.xml",
    "https://www.imalun.com/atom.xml",
)

# Essay / short-story listings (读文斋).  Their article links are /wenwz/<id>.html.
LITERARY_LISTINGS: tuple[str, ...] = (
    "https://www.duwenz.com/sanwen/",   # 散文
    "https://www.duwenz.com/gushi/",    # 故事 / 短篇小说
    "https://www.duwenz.com/wenzhang/", # 文章
)


@dataclass(frozen=True, slots=True)
class NovelSource:
    """A public web-novel listing whose book pages expose chapter links."""

    label: str
    book_pattern: str
    chapter_pattern: str


# Serialized fiction ("水文") adds longer, plainer narrative to the random
# pool.  Only listing/chapter links are followed; text stays in memory.
NOVEL_SOURCES: dict[str, NovelSource] = {
    "https://www.readnovel.com/": NovelSource(
        label="小说阅读网",
        book_pattern=r"/book/\d+",
        chapter_pattern=r"/chapter/\d+/\d+",
    ),
    "https://mduanpian.bookresource.qq.com/": NovelSource(
        label="起点短篇",
        book_pattern=r"/book/\d+/?",
        chapter_pattern=r"/chapter/\d+/\d+/?",
    ),
    "https://www.zongheng.com/": NovelSource(
        label="纵横小说",
        book_pattern=r"/book/\d+\.html",
        chapter_pattern=r"/chapter/\d+/\d+\.html",
    ),
}
_NOVEL_WEIGHT = 4

_SOURCES_FILE = (
    Path(os.environ.get("XINLIU_HOME", Path.home() / ".xinliu-tui"))
    / "web_sources.txt"
)


def _strip_html(text: str) -> str:
    text = html.unescape(text or "")
    _, body = html_to_text(text)
    return body


def _get_text(url: str, timeout: float) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": _UA,
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )
    with urllib.request.urlopen(
        request, timeout=timeout, context=_SSL_CONTEXT
    ) as response:
        raw = response.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raw = raw[:_MAX_BYTES]
        content_type = response.headers.get("Content-Type", "")
    return _decode(raw, content_type)


def load_opml_sources(path: str | os.PathLike[str]) -> list[str]:
    """Return every xmlUrl in an OPML file (for web_sources.txt imports)."""
    try:
        root = ET.parse(Path(path).expanduser()).getroot()
    except (OSError, ET.ParseError):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for outline in root.iter("outline"):
        url = (outline.get("xmlUrl") or "").strip()
        if url and url not in seen and url.startswith(("http://", "https://")):
            seen.add(url)
            out.append(url)
    return out


def preset_sources() -> list[str]:
    # Weight literary listings and serialized fiction higher so random draws
    # are not all news.
    sources = (
        list(PRESET_FEEDS)
        + list(CURATED_FEEDS)
        + list(LITERARY_LISTINGS) * 5
        + list(NOVEL_SOURCES) * _NOVEL_WEIGHT
    )
    try:
        if _SOURCES_FILE.is_file():
            for line in _SOURCES_FILE.read_text(
                encoding="utf-8", errors="replace"
            ).splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.lower().startswith("opml:"):
                    sources.extend(load_opml_sources(line[5:].strip()))
                elif line.lower().endswith(".opml") and not line.lower().startswith(
                    ("http://", "https://")
                ):
                    sources.extend(load_opml_sources(line))
                else:
                    sources.append(line)
    except OSError:
        pass
    return sources


def _fetch_from_novel(
    source: str,
    timeout: float,
    rng: random.Random,
    target: int,
    deadline: float,
) -> Article | None:
    """Pick a random chapter from a public serialized-fiction listing."""
    spec = NOVEL_SOURCES[source]

    def request_timeout() -> float:
        return max(1.0, min(timeout, deadline - time.monotonic()))

    try:
        listing = _get_text(source, request_timeout())
    except Exception:
        return None
    books: list[str] = []
    for href in re.findall(r'href="([^"]+)"', listing):
        full = urllib.parse.urljoin(source, href)
        if re.search(spec.book_pattern, full) and full not in books:
            books.append(full)
    if not books:
        return None
    rng.shuffle(books)
    for book in books[:2]:
        if time.monotonic() > deadline:
            break
        try:
            book_text = _get_text(book, request_timeout())
        except Exception:
            continue
        chapters: list[str] = []
        for href in re.findall(r'href="([^"]+)"', book_text):
            full = urllib.parse.urljoin(book, href)
            if re.search(spec.chapter_pattern, full) and full not in chapters:
                chapters.append(full)
        if not chapters:
            continue
        rng.shuffle(chapters)
        for chapter in chapters[:3]:
            if time.monotonic() > deadline:
                break
            try:
                article = fetch_article(chapter, request_timeout())
            except Exception:
                continue
            article.title = clean_novel_title(article.title)
            article.text = clean_novel_text(article.text)
            if len(article.text) >= max(60, int(target * 0.5)):
                return article
    return None


def _fetch_from_listing(
    url: str, timeout: float, rng: random.Random
) -> Article | None:
    """Pick a random /wenwz/<id>.html article from a 读文斋 listing page."""
    try:
        text = _get_text(url, timeout)
    except Exception:
        return None
    links = re.findall(
        r'href=["\']?(/wenwz/\d+\.html)["\']?[^>]*>(.*?)</a>',
        text,
        re.S | re.I,
    )
    items: list[tuple[str, str]] = []
    seen: set[str] = set()
    for href, raw_title in links:
        full = urllib.parse.urljoin(url, href)
        if full in seen:
            continue
        seen.add(full)
        items.append((_strip_html(raw_title), full))
    if not items:
        return None
    rng.shuffle(items)
    best: Article | None = None
    for title, link in items[:2]:
        try:
            article = fetch_article(link, timeout)
        except Exception:
            continue
        if title:
            article.title = title
        if best is None or len(article.text) > len(best.text):
            best = article
        if best is not None and len(best.text) >= 200:
            break
    return best


def _parse_feed(text: str) -> list[tuple[str, str, str]]:
    items: list[tuple[str, str, str]] = []
    try:
        root = ET.fromstring(text)
        for node in root.iter():
            if node.tag.split("}")[-1].lower() not in ("item", "entry"):
                continue
            title = link = desc = ""
            for child in node:
                tag = child.tag.split("}")[-1].lower()
                if tag == "title":
                    title = child.text or ""
                elif tag == "link":
                    link = (child.text or child.attrib.get("href", "")).strip()
                elif tag in ("description", "summary", "content"):
                    desc = child.text or ""
            if link:
                items.append(
                    (
                        _strip_html(title),
                        link,
                        clean_web_text(_strip_html(desc)),
                    )
                )
    except ET.ParseError:
        # Fallback for slightly malformed RSS.
        for block in re.findall(r"<item[^>]*>(.*?)</item>", text, re.S | re.I):
            title = re.search(r"<title[^>]*>(.*?)</title>", block, re.S | re.I)
            link = re.search(r"<link[^>]*>(.*?)</link>", block, re.S | re.I)
            desc = re.search(
                r"<description[^>]*>(.*?)</description>", block, re.S | re.I
            )
            if link:
                items.append(
                    (
                        _strip_html(title.group(1) if title else ""),
                        link.group(1).strip(),
                        clean_web_text(
                            _strip_html(desc.group(1) if desc else "")
                        ),
                    )
                )
    return items


def fetch_random_web_article(
    chars: int = 100,
    rng: random.Random | None = None,
    timeout: float = 8.0,
) -> Article:
    """Fetch a random passage-sized article from a preset public source.

    Tries a random feed, prefers its item description (fast, usually a full
    lead), and falls back to the linked article page.  No text is written to
    disk by this function.
    """
    rng = rng or random.Random()
    target = max(20, int(chars or 100))
    desc_accept = max(70, int(target * 0.8))
    article_accept = max(40, int(target * 0.8))
    sources = preset_sources()
    rng.shuffle(sources)
    errors: list[str] = []
    best: Article | None = None

    def consider(article: Article, threshold: int) -> bool:
        nonlocal best
        if best is None or len(article.text) > len(best.text):
            best = article
        return len(article.text) >= threshold

    deadline = time.monotonic() + max(10.0, timeout * 3.0)
    for source in sources[:3]:
        if time.monotonic() > deadline:
            break
        if source in NOVEL_SOURCES:
            article = _fetch_from_novel(
                source, timeout, rng, target, deadline
            )
            if article is not None and consider(article, article_accept):
                return article
            continue
        if source in LITERARY_LISTINGS:
            article = _fetch_from_listing(source, timeout, rng)
            if article is not None and consider(article, article_accept):
                return article
            continue
        try:
            text = _get_text(source, timeout)
        except Exception as exc:
            errors.append(str(exc))
            continue
        if "<rss" not in text[:2000].lower() and "<feed" not in text[:2000].lower():
            try:
                article = fetch_article(source, timeout)
            except Exception as exc:
                errors.append(str(exc))
                continue
            if consider(article, article_accept):
                return article
            continue
        items = _parse_feed(text)
        if not items:
            errors.append("feed empty")
            continue
        rng.shuffle(items)
        for title, link, desc in items[:4]:
            if time.monotonic() > deadline:
                break
            if len(desc) >= desc_accept:
                return Article(
                    title=title or link,
                    text=desc,
                    source=link,
                    category="web",
                    article_id="web",
                )
            if desc:
                consider(
                    Article(
                        title=title or link,
                        text=desc,
                        source=link,
                        category="web",
                        article_id="web",
                    ),
                    article_accept,
                )
            try:
                article = fetch_article(link, timeout)
            except Exception as exc:
                errors.append(str(exc))
                continue
            if title:
                article.title = title
            if consider(article, article_accept):
                return article
    if best is not None:
        return best
    detail = errors[-1] if errors else "没有可用来源"
    raise RuntimeError(f"联网抓取失败：{detail[:120]}")


@dataclass(slots=True)
class WebResult:
    article: Article | None = None
    error: str | None = None
    random: bool = False


class WebFetcher:
    """Fetch a URL on a worker thread and hand the result to the UI loop."""

    def __init__(self) -> None:
        self._results: queue.Queue[WebResult] = queue.Queue()
        self._thread: threading.Thread | None = None
        self.busy = False

    def start(self, url: str, timeout: float = 10.0) -> bool:
        if self.busy:
            return False
        self.busy = True

        def work() -> None:
            try:
                self._results.put(WebResult(article=fetch_article(url, timeout)))
            except Exception as exc:  # network errors are shown in the UI
                self._results.put(WebResult(error=str(exc)))

        self._thread = threading.Thread(target=work, name="xinliu-web", daemon=True)
        self._thread.start()
        return True

    def start_random(self, chars: int = 100, timeout: float = 8.0) -> bool:
        if self.busy:
            return False
        self.busy = True

        def work() -> None:
            try:
                article = fetch_random_web_article(chars, timeout=timeout)
                self._results.put(WebResult(article=article, random=True))
            except Exception as exc:
                self._results.put(WebResult(error=str(exc), random=True))

        self._thread = threading.Thread(
            target=work, name="xinliu-web-random", daemon=True
        )
        self._thread.start()
        return True

    def poll(self) -> WebResult | None:
        try:
            result = self._results.get_nowait()
        except queue.Empty:
            return None
        self.busy = False
        return result
