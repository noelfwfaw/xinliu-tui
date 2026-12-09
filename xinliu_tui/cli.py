"""Command line entry point."""

from __future__ import annotations

import argparse
import io
import json
import logging
from pathlib import Path
import sys
import time

from rich.console import Console
from rich.table import Table

from . import __app_name__, __version__
from .app import App, make_demo_chord_events, make_sim_events_for_text
from .articles import ArticleLibrary, discover_dirs, load_text_file
from .config import Config, load_config, load_saved_layout
from .history import load_index
from .input import open_input
from .input.base import FakeInput, InputUnavailable
from .render import build_layout
from .schemes import ChordMap, find_sulubao_scheme, load_engine
from .state import AppState
from .themes import PALETTES, get_palette, rich_theme
from .typing import TypingSession
from .chords import ChordTracker


def _console(cfg: Config) -> Console:
    # Enable VT before Rich detects the terminal.  Otherwise Rich caches
    # legacy_windows=True and Live(screen=True) does a full redraw every frame.
    legacy_windows = None
    if sys.platform == "win32":
        try:
            from .input.windows import enable_vt_output

            if enable_vt_output():
                legacy_windows = False
        except Exception:
            pass
    return Console(
        theme=rich_theme(get_palette(cfg.theme)),
        highlight=False,
        soft_wrap=False,
        legacy_windows=legacy_windows,
    )


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="xinliu",
        description="心流跟打器 / XinLiu TUI — a follow-typing trainer with chord telemetry",
    )
    p.add_argument("--version", action="version", version=f"xinliu-tui {__version__}")
    p.add_argument("--config", metavar="PATH", help="配置文件路径")
    p.add_argument("--init-config", action="store_true", help="写入默认配置并退出")
    p.add_argument("--article", metavar="NAME|PATH", help="文章标题、ID 或 txt 路径")
    p.add_argument("--articles", action="append", default=[], metavar="DIR", help="额外文章目录，可重复")
    p.add_argument("--random", action="store_true", help="随机选择内置文章")
    p.add_argument("--mode", choices=["direct", "demo", "chord"], default=None, help="输入模式")
    p.add_argument("--demo", action="store_true", help="等价于 --mode demo --article 并击演示")
    p.add_argument("--sulubao", metavar="ROOT", help="读取本机速录宝键位，用于给外接输入法的物理击标注码元")
    p.add_argument("--dict", dest="dict_path", metavar="PATH", help="词库/码表文件（code word...）")
    p.add_argument("--map", dest="map_path", metavar="PATH", help="并击键位文件（chord=code），仅用于标注")
    p.add_argument("--no-hook", action="store_true", help="禁用底层键盘 hook（只保留文本模式）")
    p.add_argument("--hook-all", action="store_true", help="不检查前台窗口标题，记录所有物理按键（排障用）")
    p.add_argument("--auto-commit", metavar="LIST", help="前缀短码延迟上屏的码长，例如 1,3,4")
    p.add_argument("--auto-delay", type=int, metavar="MS", help="前缀短码等待下一击的毫秒数（默认 500）")
    p.add_argument("--ime-gap", type=int, metavar="MS", help="连续上屏字符合并为一个词的时间窗（默认 200ms）")
    p.add_argument("--max-candidates", type=int, help="候选显示数量")
    p.add_argument("--theme", choices=sorted(PALETTES), help="配色")
    p.add_argument("--prompt-rows", type=int, metavar="N", help="跟打框固定高度（行，0=自动）")
    p.add_argument("--input-rows", type=int, metavar="N", help="输入框固定高度（行，0=自动）")
    p.add_argument("--gap", type=int, help="并击合并阈值（毫秒）")
    p.add_argument("--max-span", type=int, help="并击允许的最大按下跨度（毫秒）")
    p.add_argument("--segment-chars", type=int, help="每段最大字数（最低 50）")
    p.add_argument("--auto-pause", type=int, metavar="N", help="连续 N 秒未输入自动暂停（0=关闭，默认 3）")
    p.add_argument("--random-chars", type=int, metavar="N", help="随机文段目标字数（默认 100）")
    p.add_argument("--hint-dict", metavar="NAME|PATH", help="编码提示词库文件（dicts/ 下的文件名或路径）")
    p.add_argument("--no-hints", action="store_true", help="关闭编码提示")
    p.add_argument("--dict-dir", metavar="DIR", help="编码提示词库目录（默认项目下的 dicts/）")
    p.add_argument("--target-speed", type=float, help="目标速度（字/分），用于成绩行")
    p.add_argument("--data-dir", metavar="DIR", help="历史与配置目录")
    p.add_argument("--no-save", action="store_true", help="不写入历史")
    p.add_argument("--no-raw", action="store_true", help="不写原始按键回放")
    p.add_argument("--list", action="store_true", help="列出文章")
    p.add_argument("--history", action="store_true", help="列出历史成绩")
    p.add_argument("--report", metavar="SESSION.json", help="查看某次会话的并击明细")
    p.add_argument("--clear-history", action="store_true", help="清空本程序的历史")
    p.add_argument("--simulate", nargs="?", const="auto", choices=["auto", "direct", "chord"], help="无交互生成快照")
    p.add_argument("--snapshot", metavar="PATH", help="快照输出前缀（配合 --simulate）")
    p.add_argument("--svg", metavar="PATH", help="输出 SVG 快照（配合 --simulate）")
    p.add_argument("--width", type=int, default=120, help="快照宽度（仅 --simulate，不影响实时 TUI）")
    p.add_argument("--height", type=int, default=38, help="快照高度（仅 --simulate，不影响实时 TUI）")
    p.add_argument("--check", action="store_true", help="检查运行环境")
    p.add_argument("--debug", action="store_true", help="写入按键/码表/会话调试日志")
    return p


def _apply_args(cfg: Config, args: argparse.Namespace) -> Config:
    # Layout remembered from in-TUI resizing sits between config.toml and CLI.
    cfg = load_saved_layout(cfg)
    if args.theme:
        cfg.theme = args.theme
    if args.gap:
        cfg.chord_gap_ms = args.gap
    if args.max_span:
        cfg.chord_max_span_ms = args.max_span
    if args.segment_chars:
        cfg.segment_chars = args.segment_chars
    if args.auto_pause is not None:
        cfg.auto_pause_seconds = args.auto_pause
    if args.random_chars is not None:
        cfg.random_chars = args.random_chars
    if args.hint_dict:
        cfg.hint_dict = args.hint_dict
    if args.no_hints:
        cfg.hint_enabled = False
    if args.dict_dir:
        cfg.dict_dir = args.dict_dir
    if args.target_speed is not None:
        cfg.target_speed = args.target_speed
    if args.data_dir:
        cfg.data_dir = args.data_dir
    if args.no_save:
        cfg.save_history = False
    if args.no_raw:
        cfg.record_raw = False
    if args.dict_path:
        cfg.dict_path = args.dict_path
    if args.map_path:
        cfg.map_path = args.map_path
    if args.auto_commit:
        cfg.auto_commit_lengths = [
            int(x) for x in args.auto_commit.replace(" ", ",").split(",") if x.strip()
        ]
    if args.auto_delay:
        cfg.auto_commit_delay_ms = args.auto_delay
    if args.ime_gap:
        cfg.ime_word_gap_ms = args.ime_gap
    if args.prompt_rows is not None:
        cfg.prompt_rows = args.prompt_rows
    if args.input_rows is not None:
        cfg.input_rows = args.input_rows
    if args.max_candidates:
        cfg.max_candidates = args.max_candidates
    return cfg.normalized()


def _load_article(args: argparse.Namespace, cfg: Config, console: Console):
    dirs = discover_dirs([cfg.articles_dir, *args.articles])
    library = ArticleLibrary(dirs)
    article = None
    if args.article:
        p = Path(args.article)
        if p.is_file():
            article = load_text_file(p)
            if not library.get(article.title):
                library.articles.append(article)
        else:
            article = library.get(args.article)
            if article is None:
                console.print(f"[red]找不到文章：{args.article}[/red]")
                return library, None
    elif args.mode == "demo":
        article = library.get("并击演示") or library.get("demo")
    if article is None:
        article = library.pick()
    return library, article


def _load_scheme(
    args: argparse.Namespace, cfg: Config, console: Console, target_text: str = ""
):
    """Load either external-IME reference data or the optional built-in engine.

    Returns (engine, mode, scheme_name, word_segmenter, chord_map).
    ``--sulubao`` without ``--mode chord`` is the normal path for using 速录宝
    as the input method: it only loads words/key maps for statistics.
    """
    explicit = args.mode
    requested = explicit or ("direct" if args.sulubao else (cfg.scheme or "direct"))
    dict_path, map_path = cfg.dict_path, cfg.map_path
    if args.sulubao:
        found = find_sulubao_scheme(args.sulubao)
        if not found:
            console.print("[red]没有在该目录找到 MasterDit.shp / 键位文件[/red]")
            return None, "direct", "direct", None, None
        dict_path, map_path = found
    if args.dict_path:
        dict_path = args.dict_path
    if args.map_path:
        map_path = args.map_path

    if requested == "demo":
        from .schemes import demo_paths

        d = demo_paths()
        dict_path, map_path = d.dict_path, d.map_path
        cfg.auto_commit_lengths = [1]
        engine = load_engine(
            dict_path, map_path, cfg.auto_commit_lengths, cfg.max_candidates,
            cfg.auto_commit_delay_ms,
        )
        return engine, "chord", "demo", None, engine.chord_map

    if requested == "chord":
        if not dict_path or not map_path:
            console.print("[red]内置码表模式需要 --dict 和 --map（或 --sulubao）[/red]")
            return None, "chord", "chord", None, None
        scheme_name = Path(dict_path).parent.name or "chord"
        console.print(f"[dim]加载码表 {dict_path} …[/dim]")
        try:
            engine = load_engine(
                dict_path, map_path, cfg.auto_commit_lengths,
                cfg.max_candidates, cfg.auto_commit_delay_ms,
            )
        except Exception as exc:  # noqa: BLE001
            console.print(f"[red]加载码表失败：{exc}[/red]")
            return None, "chord", scheme_name, None, None
        console.print(
            f"[dim]码表 {len(engine.table)} 条，键位 {len(engine.chord_map)} 条[/dim]"
        )
        return engine, "chord", scheme_name, None, engine.chord_map

    # External IME mode: 打词 is detected from multi-character IME commits;
    # the key map is only for annotating chord codes.
    chord_map = None
    scheme_name = "direct"
    if dict_path:
        scheme_name = Path(dict_path).parent.name or "external"
    if map_path:
        try:
            chord_map = ChordMap.load(map_path)
            console.print(f"[dim]键位映射 {len(chord_map)} 条（仅用于并击标注）[/dim]")
        except Exception as exc:  # noqa: BLE001
            console.print(f"[yellow]键位加载失败，并击码将为空：{exc}[/yellow]")
    return None, "direct", scheme_name, None, chord_map


def _print_articles(library: ArticleLibrary, console: Console) -> None:
    table = Table(title="文章", box=None, padding=(0, 1))
    table.add_column("ID", style="dim")
    table.add_column("标题", style="accent2")
    table.add_column("字数", justify="right")
    table.add_column("分类", style="dim")
    for a in library.list():
        table.add_row(a.article_id or "-", a.title, str(a.length), a.category)
    console.print(table)


def _report(path: str, console: Console) -> int:
    p = Path(path).expanduser()
    if not p.is_file():
        console.print(f"[red]找不到会话文件：{path}[/red]")
        return 2
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        console.print(f"[red]读取失败：{exc}[/red]")
        return 2
    summary = data.get("summary", {})
    stats = data.get("chord_stats", {})
    text_only = bool(data.get("text_only") or summary.get("text_only"))
    meta = Table.grid(padding=(0, 2))
    meta.add_column(style="label")
    meta.add_column(style="value")
    meta.add_row("文章", str(data.get("title", "")))
    meta.add_row("模式", f"{data.get('mode', '')} / {data.get('scheme', '')}")
    meta.add_row("时间", str(data.get("started_at", "")))
    meta.add_row("阈值", f"gap {data.get('chord_gap_ms', '?')}ms · max span {data.get('chord_max_span_ms', '?')}ms")
    console.print(meta)
    if text_only:
        console.print(
            "[yellow]外部输入法文本模式：未捕获物理键，"
            "并击/键位/码长/打词不可用。[/yellow]"
        )

    perf = Table(box=None, padding=(0, 1))
    perf.add_column("指标", style="label")
    perf.add_column("值", justify="right", style="value")
    for k, v in (
        ("速度", f"{summary.get('speed', 0):.2f} 字/分"),
        ("击键", f"{summary.get('jijian', 0):.2f} 键/秒"),
        ("码长", f"{summary.get('machang', 0):.2f}"),
        ("键准", f"{summary.get('key_accuracy', 0):.2f}%"),
        ("连击", summary.get("max_combo", 0)),
        ("并击", stats.get("chords", 0)),
        ("并击率", f"{stats.get('chord_rate', 0):.1f}%"),
        ("均击", f"{stats.get('avg_keys_per_stroke', 0):.2f}"),
        ("键数", stats.get("keys", 0)),
    ):
        perf.add_row(str(k), str(v))
    hist = stats.get("histogram", {})
    console.print(perf)
    console.print(
        "键数分布: "
        + "  ".join(f"{k}键={v}" for k, v in hist.items())
    )

    rows = data.get("chords") or data.get("strokes") or []
    table = Table(title="并击明细", box=None, padding=(0, 1))
    table.add_column("#", width=4, style="dim", justify="right")
    table.add_column("键", style="chord")
    table.add_column("跨度", justify="right")
    table.add_column("按住", justify="right")
    table.add_column("手", style="dim")
    table.add_column("码", style="accent2")
    table.add_column("上屏", style="correct")
    for c in rows[:200]:
        table.add_row(
            str(c.get("id", "")),
            str(c.get("keys_display") or "".join(c.get("keys", []))),
            f"{c.get('span_ms', 0):.1f}ms",
            f"{c.get('hold_ms', 0):.1f}ms",
            str(c.get("hand", "")),
            " ".join(c.get("codes", [])),
            str(c.get("committed", "")),
        )
    if rows:
        console.print(table)
    return 0


def _print_history(cfg: Config, console: Console) -> None:
    rows = load_index(cfg, 50)
    table = Table(title="历史成绩", box=None, padding=(0, 1))
    table.add_column("时间", style="dim")
    table.add_column("文章", style="accent2")
    table.add_column("速度", justify="right")
    table.add_column("击键", justify="right")
    table.add_column("并击", justify="right")
    table.add_column("并击率", justify="right")
    table.add_column("键准", justify="right")
    for r in rows:
        table.add_row(
            str(r.get("started_at", ""))[:19],
            str(r.get("title", ""))[:30],
            f"{float(r.get('speed') or 0):.2f}",
            f"{float(r.get('jijian') or 0):.2f}",
            str(r.get("chords", "—")),
            f"{float(r.get('chord_rate') or 0):.1f}%",
            f"{float(r.get('key_accuracy') or 0):.1f}%",
        )
    if not rows:
        console.print("[dim]还没有历史成绩。[/dim]")
        return
    console.print(table)


def _make_state(
    cfg: Config,
    article,
    engine,
    mode: str,
    scheme_name: str,
    width: int,
    height: int,
) -> AppState:
    segs = article.segments(cfg.segment_chars)
    segment = segs[0] if segs else ""
    return AppState(
        article=article,
        segment=segment,
        segment_index=0,
        segment_total=len(segs) or 1,
        session=TypingSession(target=segment),
        tracker=ChordTracker(cfg.chord_gap_ms, cfg.chord_max_span_ms),
        config=cfg,
        palette=get_palette(cfg.theme),
        mode=mode,
        scheme_name=scheme_name,
        engine=engine,
        input_name="fake",
    )


def _simulate(
    cfg: Config,
    article,
    engine,
    mode: str,
    scheme_name: str,
    args: argparse.Namespace,
    console: Console,
) -> int:
    cfg.save_history = False  # snapshots must never pollute real history
    width = max(60, args.width)
    height = max(20, args.height)
    state = _make_state(cfg, article, engine, mode, scheme_name, width, height)
    app = App(
        console,
        cfg,
        article,
        state.segment,
        state.segment_index,
        state.segment_total,
        engine=engine,
        mode=mode,
        scheme_name=scheme_name,
        backend=FakeInput((width, height)),
    )
    state = app.state
    start = time.perf_counter()
    state.started_perf = start
    if mode == "chord" and engine is not None:
        events = make_demo_chord_events(engine, state.segment, start)
    else:
        events = make_sim_events_for_text(state.segment, start)
    # Feed roughly 60% of the events, snapshot a running frame, then finish.
    cut = int(len(events) * 0.6)
    for ev in events[:cut]:
        state.now = ev.t
        app.handle(ev, ev.t)
    state.now = max(ev.t for ev in events) if events else start
    state.tick(state.now)
    running_paths = _write_snapshots(
        state, args, width, height, suffix="running", console=console
    )
    for ev in events[cut:]:
        state.now = ev.t
        app.handle(ev, ev.t)
    state.now = max(ev.t for ev in events) if events else start
    state.tick(state.now)
    # Keep the result in memory only; do not write a simulation to history.
    app.state.now = state.now
    state.overlay = None
    result_paths = _write_snapshots(
        state, args, width, height, suffix="result", console=console
    )
    # The result page is gone; the bottom history strip is the entry point.
    state.history_detail = state.result_record
    state.overlay = "detail"
    detail_paths = _write_snapshots(
        state, args, width, height, suffix="detail", console=console
    )
    s = state.session.summary(state.now)
    st = state.stats
    console.print(
        f"[bold]速度 {s['speed']:.2f} 字/分  击键 {s['jijian']:.2f}  "
        f"码长 {s['machang']:.2f}  键准 {s['key_accuracy']:.2f}%[/bold]"
    )
    console.print(
        f"[dim]并击 {st.chords} 次（{st.chord_rate:.1f}%），"
        f"均击 {st.avg_keys_per_stroke:.2f} 键/击，"
        f"最大 {st.max_chord_keys} 键，跨度中位 {st.span_p50_ms:.1f}ms[/dim]"
    )
    for p in running_paths + result_paths + detail_paths:
        console.print(f"[dim]快照: {p}[/dim]")
    return 0


def _write_snapshots(
    state: AppState,
    args: argparse.Namespace,
    width: int,
    height: int,
    suffix: str,
    console: Console,
) -> list[str]:
    paths: list[str] = []
    palette = get_palette(state.config.theme)
    if args.snapshot:
        path = Path(args.snapshot)
        if suffix:
            path = path.with_name(f"{path.stem}.{suffix}{path.suffix or '.txt'}")
        buf = io.StringIO()
        c = Console(
            file=buf,
            width=width,
            height=height,
            theme=rich_theme(palette),
            color_system=None,
            force_terminal=False,
            legacy_windows=False,
            highlight=False,
        )
        c.print(build_layout(state, width, height))
        text = buf.getvalue()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        paths.append(str(path))
    if args.svg:
        path = Path(args.svg)
        if suffix:
            path = path.with_name(f"{path.stem}.{suffix}{path.suffix or '.svg'}")
        c = Console(
            record=True,
            width=width,
            height=height,
            theme=rich_theme(palette),
            force_terminal=True,
        )
        c.print(build_layout(state, width, height))
        path.parent.mkdir(parents=True, exist_ok=True)
        c.save_svg(str(path), title=f"{__app_name__} {__version__}")
        paths.append(str(path))
    return paths


def _check(cfg: Config, console: Console) -> int:
    console.print(f"[bold]{__app_name__} {__version__}[/bold]")
    console.print(f"Python: {sys.version.split()[0]}")
    console.print(f"Platform: {sys.platform}")
    console.print(f"Config: {cfg.config_path}")
    console.print(f"History: {cfg.history_dir}")
    try:
        backend = open_input()
        size = backend.size()
        backend.close()
        console.print(f"Input backend: {backend.__class__.__name__} {size}")
        if getattr(backend, "synthetic", False):
            console.print("[yellow]当前后端没有 key-up，并击重叠数据将受限。[/yellow]")
        else:
            console.print("[green]原生 keydown/keyup 可用。[/green]")
    except InputUnavailable as exc:
        console.print(f"[red]输入不可用：{exc}[/red]")
    console.print(f"文章目录: {[str(p) for p in discover_dirs([cfg.articles_dir])]}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.demo:
        args.mode = "demo"
        if not args.article:
            args.article = "并击演示"
    cfg = _apply_args(load_config(args.config), args)
    if args.debug:
        log_path = Path(cfg.data_dir) / "debug.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            filename=str(log_path),
            level=logging.DEBUG,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
            encoding="utf-8",
        )
        logging.getLogger("xinliu").debug("debug logging enabled: %s", log_path)
    console = _console(cfg)

    if args.init_config:
        p = cfg.save(args.config)
        console.print(f"[green]已写入配置：{p}[/green]")
        return 0
    if args.check:
        return _check(cfg, console)
    if args.report:
        return _report(args.report, console)
    if args.clear_history:
        from .history import clear_history

        clear_history(cfg)
        console.print("[yellow]已清空本程序的历史记录。[/yellow]")
        return 0

    library, article = _load_article(args, cfg, console)
    if article is None:
        return 2
    if args.list:
        _print_articles(library, console)
        return 0
    if args.history:
        _print_history(cfg, console)
        return 0

    segs = article.segments(cfg.segment_chars)
    segment = segs[0] if segs else ""
    engine, mode, scheme_name, word_segmenter, chord_map = _load_scheme(
        args, cfg, console, segment
    )
    if mode != "direct" and engine is None:
        return 2

    if args.simulate:
        if args.simulate in ("direct", "chord"):
            mode = args.simulate
            if mode == "chord":
                from .schemes import demo_paths

                d = demo_paths()
                engine = load_engine(d.dict_path, d.map_path, [1], cfg.max_candidates)
                scheme_name = "demo"
                article = library.get("并击演示") or article
            else:
                engine = None
                scheme_name = "direct"
        return _simulate(cfg, article, engine, mode, scheme_name, args, console)

    try:
        backend = open_input()
        backend.start()
    except (InputUnavailable, OSError) as exc:
        console.print(f"[red]无法打开交互输入：{exc}[/red]")
        console.print("[dim]请在 Windows Terminal / 控制台中运行，或使用 --simulate 生成快照。[/dim]")
        return 2
    hook = None
    if engine is None and sys.platform == "win32" and not args.no_hook:
        try:
            from .input.hook import KeyboardHook

            hook = KeyboardHook(focus_only=not args.hook_all)
        except Exception as exc:  # noqa: BLE001
            console.print(f"[yellow]键盘 hook 不可用：{exc}[/yellow]")
    app = App(
        console,
        cfg,
        article,
        segment,
        0,
        len(segs) or 1,
        engine=engine,
        mode=mode,
        scheme_name=scheme_name,
        backend=backend,
        library=library,
        hook=hook,
        chord_map=chord_map,
    )
    app.state.now = time.perf_counter()
    app.state.started_perf = app.state.now
    app.state.started_wall = time.time()
    try:
        app.run()
    except KeyboardInterrupt:
        app.close()
        app.save(auto=True)
        return 130
    except InputUnavailable as exc:
        console.print(f"[red]输入中断：{exc}[/red]")
        return 2
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
