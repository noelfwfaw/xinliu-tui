"""Per-article typing progress, used by long novels split into segments."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from .articles import Article
from .config import Config, _expand


def progress_path(cfg: Config) -> Path:
    return Path(_expand(cfg.data_dir)) / "article_progress.json"


def article_key(article: Article) -> str:
    key = (article.article_id or "").strip()
    return key or (article.title or "").strip()


def load_progress(cfg: Config) -> dict[str, dict]:
    path = progress_path(cfg)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    articles = data.get("articles") if isinstance(data, dict) else None
    if not isinstance(articles, dict):
        return {}
    return {str(k): v for k, v in articles.items() if isinstance(v, dict)}


def get_progress(cfg: Config, key: str) -> dict | None:
    if not key:
        return None
    return load_progress(cfg).get(key)


def save_progress(
    cfg: Config,
    key: str,
    *,
    index: int,
    offset: int,
    segment_chars: int,
    total: int,
    mode: str,
    title: str,
) -> None:
    """Store the next segment to type for this article."""
    if not key:
        return
    data = {"articles": load_progress(cfg)}
    data["articles"][key] = {
        "index": max(0, int(index)),
        "offset": max(0, int(offset)),
        "segment_chars": max(50, int(segment_chars)),
        "total": max(0, int(total)),
        "mode": "full" if mode == "full" else "segment",
        "title": str(title),
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    path = progress_path(cfg)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, path)
    except OSError:
        # Progress is a convenience; a read-only home must not break typing.
        pass


def progress_index(progress: dict | None, segments: list[str], size: int) -> int:
    """Resume at the saved segment, remapping by offset if the size changed."""
    if not progress or not segments:
        return 0
    index = int(progress.get("index") or 0)
    saved_size = int(progress.get("segment_chars") or 0)
    total = int(progress.get("total") or 0)
    done = total > 0 and index >= total
    if done:
        return 0
    if saved_size == size and 0 <= index < len(segments):
        return index
    offset = int(progress.get("offset") or 0)
    used = 0
    for i, segment in enumerate(segments):
        if offset < used + len(segment):
            return i
        used += len(segment)
    return max(0, min(index, len(segments) - 1))
