"""Rich-based renderer.

The layout intentionally follows the familiar 跟打器 arrangement: a metric
strip on top, a large prompt area, a separate attempt area, and a compact
telemetry column for 并击 data.  Every widget is drawn with Rich; no Qt or
third-party UI assets are used.
"""

from __future__ import annotations

from rich import box
from rich.align import Align
from rich.console import Group, RenderableType
from rich.layout import Layout
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.cells import cell_len

from . import __app_name__, __app_name_en__, __tagline__
from .chords import ChordStats, summarize_hands, hand_balance_best
from .scoring import bar, fmt_ms, fmt_time, grade_line, sparkline
from .state import AppState

_BREAK_CHARS = set(" ，。！？；：、,.!?;:）】」』”’\n")
_SIDE_MIN_WIDTH = 98
_SIDE_WIDTH = 36


def _key_chip(key: str) -> Text:
    return Text(f" {key} ", style="chord")


def _metric(label: str, value: str, unit: str = "", style: str = "value") -> Text:
    t = Text()
    t.append(label, style="label")
    t.append("\n")
    t.append(value, style=style)
    if unit:
        t.append(" " + unit, style="dim")
    return t


def wrap_positions(text: str, width: int) -> list[tuple[int, int]]:
    if width <= 1:
        width = 2
    n = len(text)
    out: list[tuple[int, int]] = []
    start = 0
    while start < n:
        col = 0
        end = start
        last_break = -1
        while end < n:
            w = cell_len(text[end])
            if col + w > width and end > start:
                break
            col += w
            end += 1
            if text[end - 1] in _BREAK_CHARS:
                last_break = end
        if end < n and last_break > start + max(2, width // 3):
            end = last_break
        if end <= start:
            end = min(n, start + 1)
        out.append((start, end))
        start = end
    return out or [(0, 0)]


def _current_line(lines: list[tuple[int, int]], pos: int) -> int:
    for i, (_, end) in enumerate(lines):
        if pos < end:
            return i
    return max(0, len(lines) - 1)


def _prompt_text(
    state: AppState,
    start: int,
    end: int,
    width: int,
    *,
    prefix: bool,
    is_current: bool,
) -> Text:
    target = state.segment
    typed = state.session.typed
    pos = state.session.pos
    t = Text()
    if prefix:
        t.append("▌ " if is_current else "  ", style="current" if is_current else "dim")
    for i in range(start, end):
        ch = target[i]
        shown = "·" if ch == " " else ch
        if i < len(typed):
            if typed[i] == ch:
                style = "correct"
            else:
                style = "wrong"
        elif i == pos:
            style = "current"
            if ch == " ":
                shown = "␣"
        else:
            style = "dim"
        t.append(shown, style=style)
    if pos >= end and is_current:
        t.append("▌", style="current")
    return t


def _attempt_text(state: AppState, start: int, end: int) -> Text:
    target = state.segment
    typed = state.session.typed
    pos = state.session.pos
    t = Text()
    caret_done = False
    for i in range(start, min(end, max(end, len(typed)))):
        if i == pos and not caret_done:
            t.append("▌", style="current")
            caret_done = True
        if i < len(typed):
            ch = typed[i]
            if i < len(target) and ch == target[i]:
                t.append(ch if ch != " " else "·", style="correct")
            else:
                t.append(ch if ch != " " else "·", style="wrong")
        else:
            t.append("·" if i < len(target) and target[i] == " " else " ", style="dim")
    if not caret_done:
        t.append("▌", style="current")
    return t


def _header(state: AppState, width: int) -> RenderableType:
    grid = Table.grid(expand=True, padding=(0, 1))
    grid.add_column(ratio=1)
    grid.add_column(justify="right", no_wrap=True)
    left = Text()
    left.append(__app_name__, style="title")
    left.append(f"  {__app_name_en__} ", style="dim")
    left.append("  ")
    left.append(state.article.title, style="accent2")
    left.append(f"  第{state.segment_index + 1}/{state.segment_total}段", style="dim")
    mode = "直打" if state.mode == "direct" else f"码表·{state.scheme_name}"
    left.append(f"  [{mode}]", style="warning")
    if state.engine is not None and state.engine.buffer:
        left.append(f"  {state.engine.pending_text()}", style="chord")
    right = Text()
    right.append(f"{fmt_time(state.elapsed())}", style="value")
    right.append("  ")
    done = state.session.pos
    total = max(1, len(state.segment))
    pct = 100.0 * min(done, total) / total
    right.append(f"{done}/{total}  {pct:5.1f}%", style="dim")
    grid.add_row(left, right)
    return grid


def _progress(state: AppState, width: int) -> RenderableType:
    total = max(1, len(state.segment))
    done = min(state.session.pos, total)
    w = max(8, width - 16)
    t = Text()
    t.append(bar(done, total, w, "━", "─"), style="accent")
    t.append(f" {done}/{total}  ", style="dim")
    t.append(f"{100.0 * done / total:5.1f}%", style="value")
    return t


def metric_columns(width: int) -> int:
    if width >= 110:
        return 5
    if width >= 78:
        return 4
    if width >= 60:
        return 3
    return 2


def _metrics(state: AppState, width: int) -> RenderableType:
    s = state.session
    st = state.stats
    values = [
        ("速度", f"{state.speed():.1f}", "字/分"),
        ("击键", f"{state.jijian():.2f}", "键/秒"),
        ("键准", f"{s.key_accuracy():.1f}", "%"),
        ("码长", f"{s.machang():.2f}", "键/字"),
        ("连击", f"{s.max_combo}", "x"),
        ("并击", f"{st.chords}", "次"),
        ("并击率", f"{st.chord_rate:.1f}", "%"),
        ("均击", f"{st.avg_keys_per_stroke:.2f}", "键/击"),
        ("峰击", f"{st.peak_kps:.1f}", "键/秒"),
        ("键数", f"{s.key_presses}", "键"),
    ]
    cols = metric_columns(width)
    table = Table.grid(expand=True, padding=(0, 2))
    for _ in range(cols):
        table.add_column(ratio=1)
    for i in range(0, len(values), cols):
        row = values[i : i + cols]
        cells = []
        for label, value, unit in row:
            style = "chord" if label in ("并击", "并击率", "均击", "峰击") else "value"
            cells.append(_metric(label, value, unit, style))
        while len(cells) < cols:
            cells.append(Text(""))
        table.add_row(*cells)
    return table


def _prompt_panel(state: AppState, width: int, height: int) -> Panel:
    content_width = max(12, width - 4)
    # Reserve one cell for the current-line marker.
    lines = wrap_positions(state.segment, content_width - 2)
    pos = min(state.session.pos, len(state.segment))
    cur = _current_line(lines, pos)
    max_lines = max(2, height - 2)
    start_line = max(0, cur - max_lines // 2)
    end_line = min(len(lines), start_line + max_lines)
    if end_line - start_line < max_lines:
        start_line = max(0, end_line - max_lines)
    texts: list[RenderableType] = []
    if start_line > 0:
        texts.append(Text("  …", style="dim"))
    for li in range(start_line, end_line):
        a, b = lines[li]
        texts.append(
            _prompt_text(
                state,
                a,
                b,
                content_width,
                prefix=True,
                is_current=(li == cur),
            )
        )
    if end_line < len(lines):
        texts.append(Text("  …", style="dim"))
    if not texts:
        texts.append(Text("（无文本）", style="dim"))
    title = Text()
    title.append("跟打", style="title")
    title.append("  ")
    title.append(state.article.category or "练习", style="dim")
    body = Group(*texts)
    return Panel(
        body,
        title=title,
        title_align="left",
        border_style="accent",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _attempt_panel(state: AppState, width: int, height: int) -> Panel:
    content_width = max(12, width - 4)
    lines = wrap_positions(state.segment, content_width - 2)
    pos = min(state.session.pos, len(state.segment))
    cur = _current_line(lines, pos)
    a, b = lines[cur] if lines else (0, 0)
    # Show the current line, plus a little of the typed overflow.
    end = min(len(state.segment), max(b, pos))
    body: list[RenderableType] = []
    body.append(_attempt_text(state, a, end))
    if state.engine is not None:
        eng = state.engine
        code = Text()
        code.append("编码 ", style="label")
        code.append(eng.buffer or "—", style="chord")
        if eng.candidates:
            code.append("   候选 ", style="label")
            code.append(" / ".join(eng.candidates[:6]), style="accent2")
        elif eng.buffer:
            code.append("   …", style="dim")
        body.append(code)
    title = Text("输入", style="title")
    title.append("  ")
    if state.session.finished:
        title.append("完成", style="ok")
    elif state.paused:
        title.append("暂停", style="warning")
    else:
        title.append("Esc退出 · Tab重打", style="dim")
    return Panel(
        Group(*body),
        title=title,
        title_align="left",
        border_style="border",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _last_chord_panel(state: AppState) -> Panel:
    st = state.stats
    s = state.last_stroke
    lines: list[RenderableType] = []
    if s is None:
        lines.append(Text("等待第一击…", style="dim"))
        lines.append(Text(""))
    else:
        keys = Text()
        keys.append("最近一击  ", style="label")
        for k in sorted(s.keys, key=lambda x: x.down_t):
            keys.append(f" {k.key} ", style="chord")
            keys.append(" ")
        if s.n_keys >= 2:
            keys.append(" 并击", style="chord")
        lines.append(keys)
        detail = Text()
        detail.append(f"跨度 {s.span_ms:5.1f}ms  ", style="dim")
        detail.append(f"按住 {s.hold_ms:5.1f}ms  ", style="dim")
        hand = {"both": "双手", "left": "左手", "right": "右手", "space": "空格"}.get(
            s.hand_kind, "—"
        )
        detail.append(hand, style="accent2" if s.both_hands else "dim")
        lines.append(detail)
        if s.codes or s.committed:
            code = Text()
            if s.codes:
                code.append("码 ", style="label")
                code.append(" ".join(s.codes), style="chord")
            if s.committed:
                code.append("  →  ", style="dim")
                code.append(s.committed, style="correct")
            lines.append(code)
    summary = Text()
    summary.append(f"并击 {st.chords}", style="chord")
    summary.append(f" / {st.strokes} 击", style="dim")
    summary.append(f"   双手率 {st.both_hands_rate:.0f}%", style="dim")
    lines.append(summary)
    return Panel(
        Group(*lines),
        title=Text("并击遥测", style="title"),
        border_style="chord",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _hist_panel(state: AppState, height: int) -> Panel:
    st = state.stats
    hist = st.histogram or {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0, "6+": 0}
    maxv = max(hist.values()) if hist else 0
    table = Table.grid(expand=True, padding=(0, 1))
    table.add_column(width=4, justify="right")
    table.add_column(ratio=1)
    table.add_column(width=4, justify="right")
    rows = list(hist.items())
    if height < 9:
        rows = rows[:4]
    for label, value in rows:
        table.add_row(
            Text(f"{label}键", style="dim"),
            Text(bar(value, maxv, 14, "▇", "·"), style="accent2"),
            Text(str(value), style="value"),
        )
    return Panel(
        table,
        title=Text("键数分布", style="title"),
        border_style="border",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _rhythm_panel(state: AppState) -> Panel:
    st = state.stats
    t = Text()
    t.append("速度 ", style="label")
    t.append(sparkline(state.speed_series, 18), style="accent")
    t.append(f" {state.speed():.0f}\n", style="value")
    t.append("击键 ", style="label")
    t.append(sparkline(state.jijian_series, 18), style="accent2")
    t.append(f" {state.jijian():.2f}\n", style="value")
    t.append("键法 ", style="label")
    t.append(summarize_hands(st), style="dim")
    t.append("\n")
    total = max(1, st.left_keys + st.right_keys + st.space_keys)
    t.append("左", style="dim")
    t.append(bar(st.left_keys, total, 8, "█", "·"), style="correct")
    t.append(" 右", style="dim")
    t.append(bar(st.right_keys, total, 8, "█", "·"), style="accent2")
    t.append(" 空", style="dim")
    t.append(bar(st.space_keys, total, 4, "█", "·"), style="dim")
    t.append(f"\n{hand_balance_best(st)}", style="dim")
    return Panel(
        t,
        title=Text("节奏 / 键法", style="title"),
        border_style="border",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _footer(state: AppState, width: int) -> RenderableType:
    msg = state.message_text()
    line1 = Text()
    if msg:
        line1.append("● ", style="warning")
        line1.append(msg, style="warning")
    else:
        line1.append("模式 ", style="label")
        line1.append("直打" if state.mode == "direct" else f"码表 {state.scheme_name}", style="accent2")
        line1.append("   并击阈值 ", style="label")
        line1.append(f"{state.config.chord_gap_ms}ms", style="dim")
        line1.append("   键位捕获 ", style="label")
        if state.input_name == "simulated":
            line1.append("模拟 keydown/keyup", style="dim")
        else:
            line1.append(
                "原生 keydown/keyup" if state.chord_capture else "仅字符流（有限）",
                style="dim",
            )
        line1.append("   用时 ", style="label")
        line1.append(fmt_time(state.elapsed()), style="value")
    line2 = Text(
        "Esc退出  F1帮助  F2下段/换文  F3历史  Tab重打  Ctrl+P暂停  Ctrl+S保存  Ctrl+Q退出",
        style="dim",
    )
    if width < 90:
        line2 = Text("Esc退出  F1帮助  F2下段/换文  Tab重打  Ctrl+P暂停", style="dim")
    return Group(line1, line2)


def _result_panel(state: AppState, body_height: int = 30) -> Panel:
    s = state.session
    st = state.stats
    summary = s.summary(state.now)
    compact = body_height < 26
    if compact:
        t = Table.grid(expand=True, padding=(0, 2))
        t.add_column(width=10, style="label")
        t.add_column(justify="right", style="value")
        t.add_column(width=12, style="label")
        t.add_column(justify="right", style="value")
        pairs = [
            ("速度", f"{summary['speed']:.1f} 字/分", "并击", f"{st.chords} 次"),
            ("击键", f"{summary['jijian']:.2f} 键/秒", "并击率", f"{st.chord_rate:.1f}%"),
            ("码长", f"{summary['machang']:.2f} 键/字", "均击", f"{st.avg_keys_per_stroke:.2f}"),
            ("键准", f"{summary['key_accuracy']:.1f}%", "最大并击", f"{st.max_chord_keys} 键"),
            ("连击", f"{summary['max_combo']}", "双手率", f"{st.both_hands_rate:.0f}%"),
            ("用时", fmt_time(summary["time"]), "跨度中位", fmt_ms(st.span_p50_ms)),
            ("错字", f"{summary['wrong']}", "峰击", f"{st.peak_kps:.1f}"),
        ]
        for a, b, c, d in pairs:
            t.add_row(a, b, c, d)
        grade = Text(
            grade_line(
                summary,
                st,
                segment=state.segment_index + 1,
                target_speed=state.config.target_speed or None,
            ),
            style="dim",
        )
        return Panel(
            Group(t, grade, Text("R 重打  N 下一篇  H 历史  Esc 退出", style="dim")),
            title=Text("本段成绩", style="title"),
            border_style="accent",
            box=box.ROUNDED,
            padding=(0, 1),
        )
    left = Table.grid(padding=(0, 1))
    left.add_column(width=10, style="label")
    left.add_column(justify="right", style="value")
    rows = [
        ("速度", f"{summary['speed']:.2f} 字/分"),
        ("WPM", f"{summary['wpm']:.2f}"),
        ("击键", f"{summary['jijian']:.2f} 键/秒"),
        ("码长", f"{summary['machang']:.2f} 键/字"),
        ("键准", f"{summary['key_accuracy']:.2f}%"),
        ("正确率", f"{summary['accuracy']:.2f}%"),
        ("连击", f"{summary['max_combo']}"),
        ("字数", f"{summary['length']}"),
        ("用时", fmt_time(summary["time"])),
        ("回改", f"{summary['huigai']}"),
        ("退格", f"{summary['backspaces']}"),
        ("错字", f"{summary['wrong']}"),
        ("打词", f"{summary['daci']} ({summary['daci_rate']:.1f}%)"),
    ]
    for k, v in rows:
        left.add_row(k, v)
    right = Table.grid(padding=(0, 1))
    right.add_column(width=12, style="label")
    right.add_column(justify="right", style="value")
    rows2 = [
        ("并击数", f"{st.chords}"),
        ("并击率", f"{st.chord_rate:.1f}%"),
        ("均击", f"{st.avg_keys_per_stroke:.2f}"),
        ("最大并击", f"{st.max_chord_keys} 键 {st.max_chord}"),
        ("双手并击", f"{st.both_hands_rate:.1f}%"),
        ("跨度中位", fmt_ms(st.span_p50_ms)),
        ("跨度 P90", fmt_ms(st.span_p90_ms)),
        ("峰击", f"{st.peak_kps:.1f} 键/秒"),
        ("节奏 CV", f"{st.rhythm_cv:.3f}"),
        ("当量击键", f"{st.equiv_jijian:.2f}"),
        ("当量码长", f"{st.equiv_machang:.2f}"),
        ("键法", summarize_hands(st)),
    ]
    for k, v in rows2:
        right.add_row(k, v)
    top = Table.grid(expand=True, padding=(0, 2))
    top.add_column(ratio=1)
    top.add_column(ratio=1)
    top.add_row(
        Panel(left, title=Text("成绩", style="title"), border_style="accent", box=box.ROUNDED),
        Panel(right, title=Text("并击数据", style="title"), border_style="chord", box=box.ROUNDED),
    )
    hist = Table.grid(expand=True, padding=(0, 1))
    for _ in range(6):
        hist.add_column(ratio=1)
    maxv = max(st.histogram.values()) if st.histogram else 0
    cells: list[Text] = []
    for label, value in st.histogram.items():
        cell = Text()
        cell.append(f"{label}键 ", style="label")
        cell.append(str(value), style="value")
        cell.append("\n")
        cell.append(bar(value, maxv, 10, "▇", "·"), style="accent2")
        cells.append(cell)
    while len(cells) < 6:
        cells.append(Text(""))
    hist.add_row(*cells[:6])
    bottom = Panel(
        hist,
        title=Text("一击 / 二击 / 多击分布", style="title"),
        border_style="border",
        box=box.ROUNDED,
    )
    grade = Text(
        grade_line(summary, st, segment=state.segment_index + 1, target_speed=state.config.target_speed or None),
        style="dim",
    )
    extras: list[RenderableType] = [top, bottom, grade]
    wrong = s.wrong_chars(8)
    if wrong:
        wt = Text("错在: ", style="label")
        for w in wrong:
            wt.append(f"{w['expected']}→{w['got']} ", style="wrong")
        extras.append(wt)
    slow = s.slow_chars(5)
    if slow:
        stt = Text("慢字: ", style="label")
        for ch, gap in slow:
            stt.append(f"{ch}({gap:.1f}s) ", style="dim")
        extras.append(stt)
    extras.append(
        Text("R 重打  N 下一篇  H 历史  Ctrl+S 再保存  Esc 退出", style="dim")
    )
    return Panel(
        Group(*extras),
        title=Text("本段成绩", style="title"),
        border_style="accent",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _help_panel() -> Panel:
    keys = Table.grid(padding=(0, 2))
    keys.add_column(width=14, style="accent2")
    keys.add_column(style="dim")
    for k, desc in [
        ("Esc", "退出（结果页需按两次）"),
        ("Tab / Ctrl+R", "重打本段"),
        ("F2", "下一段 / 换文"),
        ("F3", "历史成绩"),
        ("Ctrl+P", "暂停 / 继续"),
        ("Ctrl+S", "保存本次成绩"),
        ("Ctrl+Q", "直接退出"),
        ("Space", "码表模式：提交候选"),
        ("1-9", "码表模式：选择候选"),
        ("Backspace", "删字 / 删编码"),
    ]:
        keys.add_row(k, desc)
    rules = Text()
    rules.append("击", style="chord")
    rules.append("：一次按下到抬起的键组；", style="dim")
    rules.append("并击", style="chord")
    rules.append("：同一击内 ≥2 个键且跨度在阈值内；", style="dim")
    rules.append("连击", style="chord")
    rules.append("：连续正确的字数，不重置按键分组。\n", style="dim")
    rules.append(
        "并击率 = 并击击数 / 总击数；均击 = 键数 / 击数；"
        "跨度 = 同击内首键到末键按下的时间差；按住 = 首键按下到末键抬起。",
        style="dim",
    )
    rules.append("\n")
    rules.append(__tagline__, style="accent2")
    return Panel(
        Group(keys, Text(""), rules),
        title=Text("帮助 / 统计口径", style="title"),
        border_style="accent",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _history_panel(state: AppState) -> Panel:
    table = Table(expand=True, box=box.SIMPLE_HEAD, show_edge=False, padding=(0, 1))
    table.add_column("时间", width=16, style="dim")
    table.add_column("文章", ratio=1)
    table.add_column("速度", justify="right")
    table.add_column("击键", justify="right")
    table.add_column("并击", justify="right")
    table.add_column("并击率", justify="right")
    table.add_column("键准", justify="right")
    for row in state.history[:18]:
        table.add_row(
            str(row.get("started_at", ""))[:16],
            str(row.get("title", ""))[:28],
            f"{float(row.get('speed') or 0):.1f}",
            f"{float(row.get('jijian') or 0):.2f}",
            str(row.get("chords", "—")),
            f"{float(row.get('chord_rate') or 0):.1f}%",
            f"{float(row.get('key_accuracy') or 0):.1f}%",
        )
    if not state.history:
        table.add_row("—", "还没有保存过成绩", "", "", "", "", "")
    return Panel(
        table,
        title=Text("历史成绩  F3/Esc 返回", style="title"),
        border_style="accent",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def build_layout(state: AppState, width: int, height: int) -> Layout:
    width = max(20, width)
    height = max(10, height)
    metrics_rows = (10 + metric_columns(width) - 1) // metric_columns(width)
    metrics_h = metrics_rows * 2 + 1
    show_side = (
        state.config.show_side_panel
        and width >= _SIDE_MIN_WIDTH
        and height >= 26
        and state.overlay not in ("results", "help", "history")
    )
    root = Layout(name="root")
    root.split_column(
        Layout(name="header", size=2),
        Layout(name="metrics", size=metrics_h),
        Layout(name="progress", size=1),
        Layout(name="body", ratio=1),
        Layout(name="footer", size=2),
    )
    root["header"].update(_header(state, width))
    root["metrics"].update(_metrics(state, width))
    root["progress"].update(_progress(state, width))
    root["footer"].update(_footer(state, width))

    body = root["body"]
    if state.overlay == "help":
        body.update(_help_panel())
        return root
    if state.overlay == "history":
        body.update(_history_panel(state))
        return root
    if state.overlay == "results":
        body.update(_result_panel(state, height - metrics_h - 5))
        return root
    if state.paused:
        body.update(
            Panel(
                Align.center(
                    Text("已暂停\n\nCtrl+P 继续  ·  Esc 退出", style="warning"),
                    vertical="middle",
                ),
                border_style="warning",
                box=box.ROUNDED,
            )
        )
        return root
    if show_side:
        body.split_row(
            Layout(name="main", ratio=1),
            Layout(name="side", size=min(_SIDE_WIDTH, width // 3)),
        )
        main = body["main"]
        main.split_column(
            Layout(name="prompt", ratio=1),
            Layout(name="attempt", size=max(5, min(9, height // 5))),
        )
        prompt_h = height - 2 - metrics_h - 1 - 2 - main["attempt"].size
        main["prompt"].update(_prompt_panel(state, width - _SIDE_WIDTH, prompt_h))
        main["attempt"].update(
            _attempt_panel(state, width - _SIDE_WIDTH, main["attempt"].size)
        )
        side = body["side"]
        side.split_column(
            Layout(name="last", size=6),
            Layout(name="hist", size=8 if height >= 32 else 6),
            Layout(name="rhythm", ratio=1),
        )
        side["last"].update(_last_chord_panel(state))
        side["hist"].update(_hist_panel(state, side["hist"].size))
        side["rhythm"].update(_rhythm_panel(state))
    else:
        body.split_column(
            Layout(name="prompt", ratio=1),
            Layout(name="attempt", size=max(5, min(8, height // 5))),
        )
        prompt_h = height - 2 - metrics_h - 1 - 2 - body["attempt"].size
        body["prompt"].update(_prompt_panel(state, width, prompt_h))
        body["attempt"].update(_attempt_panel(state, width, body["attempt"].size))
    return root
