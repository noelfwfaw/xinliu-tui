"""Session storage.

Two records are written for every completed run:

* a readable JSON session + JSONL replay in the app's own format;
* a pickle-compatible ``hyper_compatible.db`` whose keys/fields mirror the
  local history format used by Hyper-style 跟打器, extended with ``chords``
  and ``chord_stats``.  It is an interoperability export, not a copy of any
  third-party code or data.

Only the user's own session data is stored.  No dictionaries, key maps or
other third-party assets are ever written into the repository.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import pickle
import platform
import re
import time
from typing import Iterable

from . import __version__
from .chords import ChordStats, Stroke
from .config import Config
from .events import KeyEvent, finger_id, hyper_key_name
from .articles import Article
from .typing import TypingSession


def _stamp(dt: datetime | None = None) -> str:
    return (dt or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")


def _file_stamp(dt: datetime | None = None) -> str:
    return (dt or datetime.now()).strftime("%Y%m%d-%H%M%S")


def _safe_name(title: str) -> str:
    title = re.sub(r"[\\/:*?\"<>|\s]+", "-", title).strip("-")
    return (title[:40] or "session")


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _stroke_dict(s: Stroke, gap_ms: float, max_span_ms: float) -> dict:
    return s.to_dict(gap_ms, max_span_ms)


def build_record(
    *,
    article: Article,
    segment: str,
    segment_index: int,
    session: TypingSession,
    stats: ChordStats,
    strokes: Iterable[Stroke],
    raw_events: Iterable[KeyEvent],
    cfg: Config,
    mode: str,
    scheme_name: str,
    speed_series: list[float],
    jijian_series: list[float],
    jianzhun_series: list[float],
    started_at: datetime | None = None,
    now: float | None = None,
) -> dict:
    now = now if now is not None else time.perf_counter()
    summary = session.summary(now)
    stroke_list = list(strokes)
    events = list(raw_events)
    chord_dicts = [
        _stroke_dict(s, cfg.chord_gap_ms, cfg.chord_max_span_ms)
        for s in stroke_list
    ]
    chord_only = [d for d in chord_dicts if d["is_chord"]]
    finger_counts: dict[int, int] = {}
    for key, count in session.key_counts.items():
        fid = finger_id(key)
        if fid is not None:
            finger_counts[fid] = finger_counts.get(fid, 0) + count
    key_press_count = {
        hyper_key_name(k): v for k, v in session.key_counts.items()
    }
    text_only = bool(session.text_only)
    if text_only:
        grade = (
            f"第{segment_index + 1}段 速度{summary['speed']:.2f} "
            f"({summary['wpm']:.2f}WPM) 字数{summary['length']} "
            f"正确率{summary['accuracy']:.2f}% "
            f"[文本模式：未捕获物理键，并击/键位/码长/打词不可用]"
        )
    else:
        grade = (
            f"第{segment_index + 1}段 速度{summary['speed']:.2f} "
            f"({summary['wpm']:.2f}WPM) 击键{summary['jijian']:.2f} "
            f"码长{summary['machang']:.2f} 键准{summary['key_accuracy']:.2f}% "
            f"并击{stats.chords} 并击率{stats.chord_rate:.1f}% "
            f"键数{summary['key_presses']} 连击{summary['max_combo']}"
        )
    stamp = _stamp(started_at)
    web = getattr(article, "category", "") == "web"
    record = {
        # Hyper-compatible core fields
        "speed": summary["speed"],
        "jijian": summary["jijian"],
        "machang": summary["machang"],
        "jianzhun": summary["key_accuracy"],
        "length": summary["length"],
        "jianshu": summary["key_presses"],
        "huigai": summary["huigai"],
        "tuige": summary["backspaces"],
        "huiche": summary["huiche"],
        "wrong": summary["wrong"],
        "daci": summary["daci"],
        "daci_rate": summary["daci_rate"],
        "max_combo": summary["max_combo"],
        "top_speed": round(summary["speed"], 2),
        "top_jijian": round(stats.peak_kps, 2),
        "top_machang": round(stats.avg_keys_per_stroke, 3),
        "key_press_count": key_press_count,
        "finger_press_counts": finger_counts,
        "left_count": stats.left_keys,
        "right_count": stats.right_keys,
        "space_count": stats.space_keys,
        "wrong_chars": [] if web else session.wrong_chars(20),
        "slow_words": [],
        "pace_timeline": [(round(t, 4), n) for t, n in session.pace_timeline],
        "speed_series": [round(x, 3) for x in speed_series],
        "jijian_series": [round(x, 3) for x in jijian_series],
        "jianzhun_series": [round(x, 3) for x in jianzhun_series],
        "equivalent_interval_ms": stats.equiv_interval_ms,
        "equivalent_jijian": stats.equiv_jijian,
        "equivalent_keys": stats.equiv_keys,
        "equivalent_machang": stats.equiv_machang,
        "equivalent_rhythm_cv": stats.rhythm_cv,
        # 并击 extension
        "text_only": text_only,
        "sticky": stats.chords,
        "chords": chord_only,
        "strokes": chord_dicts,
        "chord_stats": {
            **stats.to_dict(),
            "available": not text_only,
            "reason": "external_ime_text" if text_only else "",
        },
        "daci_available": bool(summary.get("daci_available")),
        "chord_gap_ms": cfg.chord_gap_ms,
        "chord_max_span_ms": cfg.chord_max_span_ms,
        # context
        "article": "" if web else segment,
        "raw_text": "" if web else segment,
        "title": article.title,
        "article_hash": ""
        if web
        else hashlib.sha1(segment.encode("utf-8")).hexdigest()[:8],
        "category": "web" if web else "local",
        "source": "web" if web else "xinliu-tui",
        "web": web,
        "time": summary["time"],
        "summary": summary,
        "grade_text": grade,
        "mode": mode,
        "scheme": scheme_name,
        "segment": segment_index + 1,
        "started_at": stamp,
        "saved_at": _stamp(),
        "app": f"xinliu-tui {__version__}",
        "platform": platform.platform(),
        "replay_data": []
        if web
        else ([e.to_dict() for e in events] if cfg.record_raw else []),
    }
    return record


def index_entry(record: dict, session_file: str = "") -> dict:
    """Build one compact history-index row from a full session record."""
    return {
        "saved_at": record.get("saved_at"),
        "started_at": record.get("started_at"),
        "title": record.get("title"),
        "mode": record.get("mode"),
        "scheme": record.get("scheme"),
        "speed": record.get("speed"),
        "jijian": record.get("jijian"),
        "machang": record.get("machang"),
        "key_accuracy": record.get("jianzhun"),
        "chords": record.get("sticky"),
        "chord_rate": record.get("chord_stats", {}).get("chord_rate"),
        "text_only": record.get("text_only"),
        "length": record.get("length"),
        "typed": (record.get("summary") or {}).get("typed", record.get("length")),
        "time": record.get("time"),
        "huigai": record.get("huigai"),
        "tuige": record.get("tuige"),
        "wrong": record.get("wrong"),
        "daci": record.get("daci"),
        "daci_available": record.get("daci_available"),
        "daci_rate": record.get("daci_rate"),
        "jianshu": record.get("jianshu"),
        "max_combo": record.get("max_combo"),
        "stroke_based": (record.get("summary") or {}).get("stroke_based"),
        "session_file": session_file,
    }


def save_session(
    cfg: Config,
    record: dict,
    events: Iterable[KeyEvent],
    *,
    started_at: datetime | None = None,
    save_raw: bool = True,
) -> dict[str, str]:
    cfg.history_dir.mkdir(parents=True, exist_ok=True)
    cfg.session_dir.mkdir(parents=True, exist_ok=True)
    cfg.replay_dir.mkdir(parents=True, exist_ok=True)
    fstamp = _file_stamp(started_at)
    title = _safe_name(str(record.get("title", "session")))
    base = f"{fstamp}-{title}"
    if (cfg.session_dir / f"{base}.json").exists():
        n = 2
        while (cfg.session_dir / f"{base}-{n}.json").exists():
            n += 1
        base = f"{base}-{n}"
    paths: dict[str, str] = {}

    # 1) readable JSON
    session_path = cfg.session_dir / f"{base}.json"
    atomic_write_text(
        session_path,
        json.dumps(record, ensure_ascii=False, indent=2, default=str),
    )
    paths["session"] = str(session_path)

    # 2) JSONL replay (web articles intentionally keep no text/replay)
    if save_raw and not record.get("web"):
        replay_path = cfg.replay_dir / f"{base}.jsonl"
        lines = [
            json.dumps(
                {
                    "type": "session",
                    "started_at": record.get("started_at"),
                    "title": record.get("title"),
                    "mode": record.get("mode"),
                    "scheme": record.get("scheme"),
                    "target": record.get("article"),
                },
                ensure_ascii=False,
            )
        ]
        for ev in events:
            lines.append(json.dumps(ev.to_dict(), ensure_ascii=False))
        atomic_write_text(replay_path, "\n".join(lines) + "\n")
        paths["replay"] = str(replay_path)

    # 3) append-only index
    index_path = cfg.history_dir / "index.jsonl"
    entry = index_entry(record, str(session_path))
    with index_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    paths["index"] = str(index_path)

    # 4) Hyper-compatible pickle history
    if cfg.export_hyper:
        hyper_path = cfg.history_dir / "hyper_compatible.db"
        data: dict = {}
        if hyper_path.is_file():
            try:
                with hyper_path.open("rb") as f:
                    loaded = pickle.load(f)
                if isinstance(loaded, dict):
                    data = loaded
            except Exception:
                data = {}
        key = record.get("started_at") or _stamp()
        if key in data:
            key = f"{key} #{len(data) + 1}"
        data[key] = {
            k: v
            for k, v in record.items()
            if k not in ("summary",)
        }
        atomic_write_bytes(hyper_path, pickle.dumps(data, protocol=4))
        paths["hyper"] = str(hyper_path)

    return paths


def _enrich_index_entry(entry: dict) -> None:
    """Fill columns added after older index rows were written."""
    need = (
        entry.get("daci_rate") is None
        or entry.get("daci") is None
        or entry.get("jianshu") is None
        or entry.get("machang") is None
        or entry.get("huigai") is None
        or entry.get("tuige") is None
        or entry.get("wrong") is None
        or entry.get("stroke_based") is None
        or entry.get("stroke_based") is False
    )
    if not need:
        return
    path = entry.get("session_file")
    if not path:
        return
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    summary = data.get("summary") or {}
    for key in (
        "daci",
        "daci_available",
        "daci_rate",
        "jianshu",
        "max_combo",
        "machang",
        "huigai",
        "tuige",
        "wrong",
    ):
        if entry.get(key) is None and data.get(key) is not None:
            entry[key] = data[key]
    if entry.get("stroke_based") is None:
        entry["stroke_based"] = summary.get("stroke_based")
    # Older rows stored 击键/码长 as physical keys. Recompute them from the
    # recorded strokes so the history matches the current 并击 definition.
    chord_stats = data.get("chord_stats") or {}
    strokes = chord_stats.get("strokes")
    seconds = data.get("time")
    length = data.get("length")
    if (
        not data.get("text_only")
        and chord_stats.get("available", True)
        and int(chord_stats.get("chords") or 0) > 0
        and strokes
        and seconds
        and length
    ):
        entry["jijian"] = round(float(strokes) / float(seconds), 3)
        entry["machang"] = round(float(strokes) / float(length), 3)
        entry["stroke_based"] = True


def load_index(cfg: Config, limit: int = 30) -> list[dict]:
    path = cfg.history_dir / "index.jsonl"
    if not path.is_file():
        return []
    out: list[dict] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    except OSError:
        return []
    rows = list(reversed(out))[:limit]
    for entry in rows:
        _enrich_index_entry(entry)
    return rows


def load_totals(cfg: Config) -> dict[str, int]:
    """Count distinct typing days, total typed characters and today's count."""
    path = cfg.history_dir / "index.jsonl"
    days: set[str] = set()
    total = 0
    today = 0
    today_key = datetime.now().strftime("%Y-%m-%d")
    if not path.is_file():
        return {"days": 0, "total": 0, "today": 0}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {"days": 0, "total": 0, "today": 0}
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        day = str(entry.get("started_at") or "")[:10]
        if len(day) == 10:
            days.add(day)
        try:
            chars = int(entry.get("typed") or entry.get("length") or 0)
        except (TypeError, ValueError):
            chars = 0
        if chars < 0:
            chars = 0
        total += chars
        if day == today_key:
            today += chars
    return {"days": len(days), "total": total, "today": today}


def clear_history(cfg: Config) -> None:
    """Remove the app's own history files (never touches article folders)."""
    for name in ("index.jsonl", "hyper_compatible.db"):
        p = cfg.history_dir / name
        if p.is_file():
            p.unlink()
    for sub in (cfg.session_dir, cfg.replay_dir):
        if sub.is_dir():
            for p in sub.glob("*"):
                if p.is_file():
                    p.unlink()
