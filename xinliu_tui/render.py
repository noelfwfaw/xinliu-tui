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

from pathlib import Path

from . import __app_name__, __app_name_en__, __tagline__
from .articles import SEGMENT_SIZES
from .chords import ChordStats, summarize_hands, hand_balance_best
from .config import Config
from .dicts import code_hint, word_color_styles
from .scoring import bar, fmt_ms, fmt_time, grade_line, sparkline
from .state import AppState, Hit

_BREAK_CHARS = set(" ，。！？；：、,.!?;:）】」』”’\n")
_SIDE_MIN_WIDTH = 98
_SIDE_WIDTH = 36


def _fit(text: str, width: int) -> str:
    """Truncate/pad by terminal cells (CJK characters are two cells)."""
    width = max(0, width)
    out: list[str] = []
    used = 0
    for ch in str(text):
        w = cell_len(ch)
        if used + w > width:
            break
        out.append(ch)
        used += w
    return "".join(out) + " " * (width - used)


def _fit_right(text: str, width: int) -> str:
    s = str(text)
    while s and cell_len(s) > width:
        s = s[:-1]
    return " " * max(0, width - cell_len(s)) + s


def _key_chip(key: str) -> Text:
    return Text(f" {key} ", style="chord")


def _metric(label: str, value: str, unit: str = "", style: str = "value") -> Text:
    t = Text(no_wrap=True, overflow="ellipsis")
    t.append(label, style="label")
    t.append(" ")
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
        last_break_col = 0
        while end < n:
            w = cell_len(text[end])
            if col + w > width and end > start:
                break
            col += w
            end += 1
            if text[end - 1] in _BREAK_CHARS:
                last_break = end
                last_break_col = col
        # ``last_break`` counts characters while ``last_break_col`` counts
        # terminal cells.  Comparing the character index with a cell budget
        # made CJK lines ignore good punctuation breaks and cut mid-word.
        if (
            end < n
            and last_break > start
            and last_break_col >= max(2, width // 3)
        ):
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
    word_styles: dict[int, str] | None = None,
    selection: tuple[int, int] | None = None,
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
        if selection is not None and selection[0] <= i < selection[1]:
            style = "selected"
        elif i < len(typed):
            if typed[i] == ch:
                style = "correct"
            else:
                style = "wrong"
        elif i == pos:
            style = "current"
            if ch == " ":
                shown = "␣"
        else:
            style = (word_styles or {}).get(i, "dim")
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
    heading = state.article.title
    if state.overlay == "article_setup" and state.pending_article is not None:
        heading = state.pending_article.title
    left.append(heading, style="accent2")
    if state.overlay == "article_setup":
        left.append("  选择开始方式", style="dim")
    else:
        left.append(f"  第{state.segment_index + 1}/{state.segment_total}段", style="dim")
    if state.mode == "direct":
        mode = "直打"
        if state.hook_active:
            mode = "直打·外接"
    else:
        mode = f"码表·{state.scheme_name}"
    left.append(f"  [{mode}]", style="warning")
    if state.hint_enabled and state.hint_words and state.overlay is None:
        hint = code_hint(
            state.segment,
            state.session.pos,
            state.hint_words,
            state.hint_max_len,
        )
        if hint is not None:
            left.append("  编码 ", style="label")
            left.append(f"{hint.word} {hint.code}", style="chord")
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


_METRIC_COUNT = 10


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
    text_only = state.text_only or s.text_only
    dash = "—"
    words_ok = state.engine is not None or state.words_available
    daci_chars = (
        s.daci_chars_override if s.daci_override is not None else s.daci_chars
    )
    daci_rate = 100.0 * daci_chars / s.target_len if s.target_len else 0.0
    input_unit = "击" if s.stroke_based else "键"
    values = [
        ("速度", f"{state.speed():.1f}", "字/分"),
        ("击键", dash if text_only else f"{state.jijian():.2f}", "" if text_only else f"{input_unit}/秒"),
        ("码长", dash if text_only else f"{s.machang():.2f}", "" if text_only else f"{input_unit}/字"),
        ("字准" if text_only else "键准", f"{s.key_accuracy():.1f}", "%"),
        ("连击", f"{s.max_combo}", "x"),
        ("并击", dash if text_only else f"{st.chords}", "" if text_only else "次"),
        ("并击率", dash if text_only else f"{st.chord_rate:.1f}", "" if text_only else "%"),
        (
            "峰击",
            dash if text_only else f"{(st.peak_sps if s.stroke_based else st.peak_kps):.1f}",
            "" if text_only else f"{input_unit}/秒",
        ),
        ("键数", dash if text_only else f"{s.key_presses}", "" if text_only else "键"),
        (
            "打词率",
            f"{daci_rate:.1f}" if words_ok else dash,
            "" if words_ok else "%",
        ),
    ]
    cols = metric_columns(width)
    table = Table.grid(expand=True, padding=(0, 2))
    for _ in range(cols):
        table.add_column(ratio=1, no_wrap=True)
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


def _prompt_panel(
    state: AppState, width: int, height: int, top: int = 1, left: int = 0
) -> Panel:
    content_width = max(12, width - 4)
    # Reserve one cell for the current-line marker.
    lines = wrap_positions(state.segment, content_width - 2)
    pos = min(state.session.pos, len(state.segment))
    cur = _current_line(lines, pos)
    capacity = max(1, height - 2)
    center = max(0, min(len(lines) - 1, cur + state.prompt_scroll))
    total_lines = len(lines)
    text_rows = min(capacity, total_lines)
    start_line = 0
    end_line = total_lines
    # Keep the current line visible without letting the optional "…" rows
    # overflow the panel and clip the last text row.
    while text_rows > 1:
        start_line = max(
            0, min(center - text_rows // 2, total_lines - text_rows)
        )
        end_line = min(total_lines, start_line + text_rows)
        extra = (1 if start_line > 0 else 0) + (
            1 if end_line < total_lines else 0
        )
        if text_rows + extra <= capacity:
            break
        text_rows -= 1
    else:
        start_line = center
        end_line = min(total_lines, center + 1)
    show_top = start_line > 0
    show_bottom = end_line < total_lines
    if text_rows + int(show_top) + int(show_bottom) > capacity:
        # Extremely short panels: text is more important than the "…" rows.
        show_top = False
        show_bottom = False
    texts: list[RenderableType] = []
    rows: list[tuple[int, int] | None] = []
    word_styles: dict[int, str] = {}
    selection = state.selection_range()
    if state.hint_words:
        word_styles = word_color_styles(
            state.segment, state.hint_words, state.hint_max_len
        )
    if show_top:
        texts.append(Text("  …", style="dim"))
        rows.append(None)
    for li in range(start_line, end_line):
        a, b = lines[li]
        rows.append((a, b))
        texts.append(
            _prompt_text(
                state,
                a,
                b,
                content_width,
                prefix=True,
                is_current=(li == cur),
                word_styles=word_styles,
                selection=selection,
            )
        )
    if show_bottom:
        texts.append(Text("  …", style="dim"))
        rows.append(None)
    if not texts:
        texts.append(Text("（无文本）", style="dim"))
    state.prompt_geom = {
        "top": top,
        "left": left,
        "height": height,
        "width": width,
        "row_y0": top + 1,
        "text_x": left + 4,  # border + horizontal padding + two-cell marker
        "rows": rows,
        "line_cells": max(1, content_width - 2),
    }
    title = Text()
    title.append("跟打", style="title")
    title.append("  ")
    title.append(state.article.category or "练习", style="dim")
    if width >= 80:
        title.append("   拖动选字 · Ctrl+C / Ctrl+V 复制", style="dim")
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
        title.append(
            "失焦暂停 · 打字继续" if state.auto_paused else "暂停",
            style="warning",
        )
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


def _tool_buttons(state: AppState) -> list[tuple[str, str]]:
    if state.overlay in (
        "help",
        "history",
        "articles",
        "chords",
        "random",
        "web",
        "dicts",
        "detail",
        "article_setup",
    ):
        return [("返回", "close"), ("帮助", "help"), ("文章", "articles"), ("退出", "quit")]
    if state.overlay == "results":
        return [
            ("重打", "restart"),
            ("下段", "advance"),
            ("随机", "random_web"),
            ("网络", "web"),
            ("词库", "dicts"),
            ("历史", "history"),
            ("文章", "articles"),
            ("保存", "save"),
            ("退出", "quit"),
        ]
    return [
        ("并击", "chord_detail"),
        ("帮助", "help"),
        ("文章", "articles"),
        ("随机", "random_web"),
        ("网络", "web"),
        ("词库", "dicts"),
        (
            "提示:开" if state.hint_enabled else "提示:关",
            "hint_toggle",
        ),
        ("重打", "restart"),
        (
            "下段" if state.finished else ("继续" if state.paused else "暂停"),
            "advance" if state.finished else "pause",
        ),
        ("保存", "save"),
        ("历史", "history"),
        ("退出", "quit"),
    ]


def _footer(state: AppState, width: int, height: int) -> RenderableType:
    msg = state.message_text()
    line1 = Text()
    eng = state.engine
    if state.ime_warning:
        line1.append(
            "⚠ 输入法正在注入字符：请退出速录宝/切英文，内置码表需要物理键",
            style="warning",
        )
    elif state.hook_warning:
        line1.append(
            "⚠ 键位 hook 未捕获物理键：速录宝可能拦截了底层键盘，并击数据不可用",
            style="warning",
        )
    elif state.text_only:
        tail = "并击/键位/码长" + ("" if state.words_available else "/打词")
        line1.append(
            f"文本输入模式：未捕获物理键，{tail}不可用",
            style="warning",
        )
    elif eng is not None and eng.candidates:
        line1.append("候选 ", style="label")
        x = cell_len("候选 ")
        for i, cand in enumerate(eng.candidates[:9]):
            label = f"{i + 1} {cand}"
            cell = f" {label} "
            w = cell_len(cell)
            if x + w > width:
                break
            line1.append(cell, style="button")
            state.hits.append(Hit(x, height - 2, x + w, height - 1, "candidate", i))
            x += w + 1
            line1.append(" ")
    elif msg:
        line1.append("● ", style="warning")
        line1.append(msg, style="warning")
    else:
        line1.append("模式 ", style="label")
        line1.append("直打" if state.mode == "direct" else f"码表 {state.scheme_name}", style="accent2")
        line1.append("   并击阈值 ", style="label")
        line1.append(f"{state.config.chord_gap_ms}ms", style="dim")
        totals = state.history_totals
        line1.append("   今日 ", style="label")
        line1.append(f"{int(totals.get('today', 0)):,} 字", style="value")
        line1.append(" · 累计 ", style="label")
        line1.append(f"{int(totals.get('total', 0)):,} 字", style="value")
        line1.append(" · 打字 ", style="label")
        line1.append(f"{int(totals.get('days', 0))} 天", style="dim")
        line1.append("   用时 ", style="label")
        line1.append(fmt_time(state.elapsed()), style="value")

    line2 = Text()
    x = 0
    # Without candidates the status line above is not interactive, so give the
    # toolbar a two-row hit zone; a one-row coordinate error then still clicks.
    toolbar_top = height - 2 if not (eng is not None and eng.candidates) else height - 1
    for label, action in _tool_buttons(state):
        cell = f" {label} "
        w = cell_len(cell)
        if x + w > width:
            break
        line2.append(cell, style="button")
        state.hits.append(Hit(x, toolbar_top, x + w, height, action))
        x += w + 1
        line2.append(" ")
    return Group(line1, line2)


def _text_only_grade(state: AppState, summary: dict) -> str:
    target = f"/{state.config.target_speed:.2f}" if state.config.target_speed else ""
    unavailable = "并击/键位/码长"
    if not state.words_available:
        unavailable += "/打词"
    return (
        f"第{state.segment_index + 1}段 速度{summary['speed']:.2f}{target} "
        f"字数{summary['length']} 用时{fmt_time(summary['time'])} "
        f"正确率{summary['accuracy']:.1f}% "
        f"[文本模式：未捕获物理键，{unavailable}不可用]"
    )


def _result_panel(state: AppState, body_height: int = 30) -> Panel:
    s = state.session
    st = state.stats
    summary = s.summary(state.now)
    text_only = state.text_only or s.text_only
    compact = body_height < 26
    totals = state.history_totals
    totals_line = Text(
        f"累计打字 {int(totals.get('days', 0))} 天 · "
        f"总字数 {int(totals.get('total', 0)):,} · "
        f"今日 {int(totals.get('today', 0)):,} 字",
        style="dim",
    )
    if compact:
        t = Table.grid(expand=True, padding=(0, 2))
        t.add_column(width=10, style="label")
        t.add_column(justify="right", style="value")
        t.add_column(width=12, style="label")
        t.add_column(justify="right", style="value")
        if text_only:
            pairs = [
                ("速度", f"{summary['speed']:.1f} 字/分", "字数", f"{summary['length']}"),
                ("字准", f"{summary['key_accuracy']:.1f}%", "用时", fmt_time(summary["time"])),
                ("连击", f"{summary['max_combo']}", "回改", f"{summary['huigai']}"),
                (
                    "打词率",
                    f"{summary['daci_rate']:.1f}%" if state.words_available else "—",
                    "退格",
                    f"{summary['backspaces']}",
                ),
            ]
            for a, b, c, d in pairs:
                t.add_row(a, b, c, d)
            grade = Text(_text_only_grade(state, summary), style="warning")
            return Panel(
                Group(
                    t,
                    Text("外部输入法文本模式：并击/键位/码长/打词未采集", style="warning"),
                    grade,
                    totals_line,
                    Text("R 重打  N 下一篇  H 历史  Esc 退出", style="dim"),
                ),
                title=Text("本段成绩", style="title"),
                border_style="warning",
                box=box.ROUNDED,
                padding=(0, 1),
            )
        input_unit = "击" if summary.get("stroke_based") else "键"
        peak = st.peak_sps if summary.get("stroke_based") else st.peak_kps
        pairs = [
            ("速度", f"{summary['speed']:.1f} 字/分", "并击", f"{st.chords} 次"),
            ("击键", f"{summary['jijian']:.2f} {input_unit}/秒", "并击率", f"{st.chord_rate:.1f}%"),
            ("码长", f"{summary['machang']:.2f} {input_unit}/字", "均击", f"{st.avg_keys_per_stroke:.2f}"),
            ("键准", f"{summary['key_accuracy']:.1f}%", "最大并击", f"{st.max_chord_keys} 键"),
            ("连击", f"{summary['max_combo']}", "双手率", f"{st.both_hands_rate:.0f}%"),
            ("用时", fmt_time(summary["time"]), "跨度中位", fmt_ms(st.span_p50_ms)),
            ("错字", f"{summary['wrong']}", "峰击", f"{peak:.1f} {input_unit}/秒"),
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
            Group(t, grade, totals_line, Text("R 重打  N 下一篇  H 历史  Esc 退出", style="dim")),
            title=Text("本段成绩", style="title"),
            border_style="accent",
            box=box.ROUNDED,
            padding=(0, 1),
        )
    left = Table.grid(padding=(0, 1))
    left.add_column(width=10, style="label")
    left.add_column(justify="right", style="value")
    input_unit = "击" if summary.get("stroke_based") else "键"
    rows = [
        ("速度", f"{summary['speed']:.2f} 字/分"),
        ("WPM", f"{summary['wpm']:.2f}"),
        ("击键", "—" if text_only else f"{summary['jijian']:.2f} {input_unit}/秒"),
        ("码长", "—" if text_only else f"{summary['machang']:.2f} {input_unit}/字"),
        ("字准" if text_only else "键准", f"{summary['key_accuracy']:.2f}%"),
        ("正确率", f"{summary['accuracy']:.2f}%"),
        ("连击", f"{summary['max_combo']}"),
        ("字数", f"{summary['length']}"),
        ("用时", fmt_time(summary["time"])),
        ("回改", f"{summary['huigai']}"),
        ("退格", f"{summary['backspaces']}"),
        ("错字", f"{summary['wrong']}"),
        (
            "打词率",
            (
                f"{summary['daci_rate']:.1f}%"
                if state.words_available or state.engine is not None
                else "—"
            ),
        ),
    ]
    for k, v in rows:
        left.add_row(k, v)
    if text_only:
        unavailable = "并击 / 键位 / 码长"
        if not state.words_available:
            unavailable += " / 打词"
        right = Text(
            "本次使用外部输入法文本输入\n"
            "没有捕获到物理按键\n\n"
            f"{unavailable}\n"
            "不可用\n\n"
            + (
                "打词已按词库对目标文本分词统计\n\n"
                if state.words_available
                else ""
            )
            + "要记录物理键数据：\n"
            "检查「心流跟打器 - 速录宝」快捷方式\n"
            "和 --debug 日志；必要时用 --hook-all",
            style="warning",
        )
    else:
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
        Panel(
            right,
            title=Text("并击数据（不可用）" if text_only else "并击数据", style="title"),
            border_style="warning" if text_only else "chord",
            box=box.ROUNDED,
        ),
    )
    if text_only:
        bottom = Panel(
            Text("无键位数据（外部输入法文本模式）", style="dim"),
            title=Text("一击 / 二击 / 多击分布", style="title"),
            border_style="border",
            box=box.ROUNDED,
        )
        grade = Text(_text_only_grade(state, summary), style="warning")
    else:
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
    extras: list[RenderableType] = [top, bottom, grade, totals_line]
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
        ("Esc", "关闭浮层；主界面/结果页退出"),
        ("F1", "帮助与统计口径"),
        ("Tab / Ctrl+R", "重打本段"),
        ("F2", "下一段 / 换文"),
        ("F3", "历史成绩"),
        ("F4", "文章库（选全文/分段，长篇可续打）"),
        ("F5", "随机联网抽一段（散文/故事/新闻/网文）"),
        ("F9", "随机字数设置"),
        ("F6", "网络文章（粘贴链接抓取，仅本次内存）"),
        ("F7", "编码词库 / 提示开关"),
        ("Ctrl+P", "暂停 / 继续"),
        ("失焦暂停", "点到其他窗口自动暂停计时，回到窗口打字继续；--no-blur-pause 可关闭"),
        ("标点", "中文文本里的英文 , . ? ! 等自动按中文标点显示和判对"),
        ("Ctrl+↑/↓", "调整跟打框 / 输入框高度"),
        ("Ctrl+S", "保存本次成绩"),
        ("Ctrl+L", "强制整屏重绘（处理终端花屏）"),
        ("Ctrl+C / Ctrl+V", "复制跟打区里拖动选中的字词"),
        ("Ctrl+Q", "直接退出"),
        ("鼠标", "点底部按钮；拖动跟打区选字；拖分隔线调高度；点底部历史行看详情；F3 里点行重打、点行尾详情；滚轮翻页"),
        ("Space", "内置码表：提交候选"),
        ("1-9", "内置码表：选择候选"),
        ("Backspace", "删字 / 删编码"),
        ("Ctrl+Backspace", "清空卡住的编码/当前键组"),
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
        "跨度 = 同击内首键到末键按下的时间差；按住 = 首键按下到末键抬起。\n",
        style="dim",
    )
    rules.append(
        "击键 = 击数 / 时间（击/秒）；码长 = 击数 / 字数（击/字）。"
        "一击可含 2–6 个键，仍只算 1 击；物理键数另见“键数”。",
        style="dim",
    )
    rules.append("\n")
    rules.append(
        "打词：一次上屏超过一个字，即同一组连续提交的字符 ≥2 时记 1 个词；"
        "不需要词库，逐字提交不算。\n",
        style="dim",
    )
    rules.append(
        "速录宝外接模式：速录宝保持运行并负责上屏，底层 hook 记录物理并击；"
        "只有 --mode chord 的内置码表才需要退出速录宝。",
        style="warning",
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


def _web_panel(state: AppState, top: int, width: int) -> Panel:
    lines: list[RenderableType] = []
    link = Text()
    link.append("链接  ", style="label")
    url = state.web_url
    limit = max(20, width - 10)
    shown = url if len(url) <= limit else "…" + url[-(limit - 1) :]
    if shown:
        link.append(shown, style="value")
    else:
        link.append("粘贴或输入 http(s) 文章链接", style="dim")
    link.append("▌", style="current")
    lines.append(link)
    status = Text()
    status.append("状态  ", style="label")
    status_text = state.web_status or "等待链接"
    status.append(status_text[: max(10, width - 12)], style="dim")
    lines.append(status)
    lines.append(Text(""))

    actions = Text()
    actions.append(" ")
    x = 2
    for label, action in (
        ("抓取", "web_fetch"),
        ("清空", "web_clear"),
        ("返回", "close"),
    ):
        cell = f"[ {label} ]"
        w = cell_len(cell)
        actions.append(cell, style="button")
        state.hits.append(Hit(x, top + 4, x + w, top + 5, action))
        x += w + 2
        actions.append("  ")
    lines.append(actions)
    lines.append(Text(""))
    lines.append(
        Text("正文只在本次会话内存中，不写入文章库，也不写入历史正文。", style="dim")
    )
    lines.append(Text("Enter 抓取 · Ctrl+U 清空 · Esc 关闭 · F6 打开", style="dim"))
    return Panel(
        Group(*lines),
        title=Text("网络文章", style="title"),
        border_style="accent",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _random_panel(state: AppState, top: int, width: int) -> Panel:
    cfg = state.config
    lines: list[RenderableType] = []
    head = Text()
    head.append("目标字数  ", style="label")
    head.append(f"{cfg.random_chars}", style="value")
    head.append(" 字", style="dim")
    lines.append(head)

    steps = Text()
    steps.append(" ")
    x = 2
    for label, delta in (("-50", -50), ("-10", -10), ("+10", 10), ("+50", 50)):
        cell = f"[ {label} ]"
        w = cell_len(cell)
        steps.append(cell, style="button")
        state.hits.append(
            Hit(x, top + 2, x + w, top + 3, "random_adjust", delta)
        )
        x += w + 1
        steps.append(" ")
    lines.append(steps)

    actions = Text()
    actions.append(" ")
    x = 2
    for label, action in (("抽一段", "random_web"), ("返回", "close")):
        cell = f"[ {label} ]"
        w = cell_len(cell)
        actions.append(cell, style="button")
        state.hits.append(Hit(x, top + 3, x + w, top + 4, action))
        x += w + 2
        actions.append("  ")
    lines.append(actions)
    status = Text()
    status.append("状态  ", style="label")
    status.append(
        (state.random_status or "按「抽一段」从网上抓取")[: max(10, width - 12)],
        style="dim",
    )
    lines.append(status)
    lines.append(Text(""))

    count = len(state.library_articles)
    web_count = len(state.web_articles)
    total = sum(len(a.text) for a in state.library_articles + state.web_articles)
    lib = Text()
    lib.append("文章库  ", style="label")
    lib.append(f"{count} 篇", style="value")
    if web_count:
        lib.append(" · 网络 ", style="dim")
        lib.append(f"{web_count} 篇", style="value")
    lib.append(f" · 共 {total} 字", style="dim")
    lines.append(lib)
    lines.append(
        Text("优先从网上随机抓取散文/故事/新闻/网文/中文博客 RSS，失败时改用本地文章；只存本次内存。F9 再次打开。", style="dim")
    )
    return Panel(
        Group(*lines),
        title=Text("随机文段", style="title"),
        border_style="accent",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _dicts_panel(state: AppState, top: int, width: int, height: int) -> Panel:
    files = state.dict_files
    rows = max(1, height - 6)
    if files:
        cursor = max(0, min(state.dict_cursor, len(files) - 1))
        start = max(0, min(cursor - rows // 2, len(files) - rows))
    else:
        cursor = 0
        start = 0
    lines: list[RenderableType] = []
    directory = Text()
    directory.append("目录  ", style="label")
    directory.append(str(state.dict_dir) if hasattr(state, "dict_dir") else "", style="dim")
    lines.append(directory)

    actions = Text()
    actions.append(" ")
    x = 2
    hint_label = f"提示：{'开' if state.hint_enabled else '关'}"
    for label, action in ((hint_label, "hint_toggle"), ("返回", "close")):
        cell = f"[ {label} ]"
        w = cell_len(cell)
        actions.append(cell, style="button")
        state.hits.append(Hit(x, top + 2, x + w, top + 3, action))
        x += w + 2
        actions.append("  ")
    current = state.hint_name or "未选择"
    actions.append(f"当前词库  {current}", style="dim")
    lines.append(actions)
    lines.append(Text(""))

    if files:
        for i in range(start, min(len(files), start + rows)):
            path = files[i]
            name = path.replace("\\", "/").rsplit("/", 1)[-1]
            mark = "● " if i == cursor else "  "
            line = Text()
            line.append(mark, style="accent" if i == cursor else "dim")
            line.append(name, style="value" if i == cursor else "accent2")
            try:
                size = Path(path).stat().st_size
                line.append(f"  {size / 1024:.1f} KB", style="dim")
            except OSError:
                pass
            lines.append(line)
            state.hits.append(
                Hit(0, top + 4 + (i - start), width, top + 5 + (i - start), "dict_load", i)
            )
    else:
        lines.append(Text("词库目录里还没有 .txt 文件", style="warning"))
    lines.append(Text(""))
    lines.append(
        Text("↑/↓ 选择 · Enter 载入 · H 开关编码提示 · Esc 返回", style="dim")
    )
    lines.append(
        Text("格式：词<TAB>编码，例如 “一下<TAB>y`”", style="dim")
    )
    return Panel(
        Group(*lines),
        title=Text("编码词库", style="title"),
        border_style="accent",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _history_strip(state: AppState, top: int, width: int, height: int) -> Panel:
    """Recent results pinned above the toolbar, as in classic 跟打器."""
    content_w = max(20, width - 4)
    show_title = content_w >= 100
    show_extra = content_w >= 80
    rows = max(1, height - 3)
    total = len(state.history)

    def daci_text(row: dict) -> str:
        if row.get("daci_available") is False:
            return "—"
        rate = row.get("daci_rate")
        return f"{float(rate):.1f}%" if rate is not None else "—"

    def count_text(row: dict, key: str) -> str:
        value = row.get(key)
        return "—" if value is None else str(int(value))

    columns: list[tuple[str, int | None, object, bool, str]] = [
        ("#", 2, lambda r: "", True, "dim"),
    ]
    if show_title:
        columns.append(("文章", None, lambda r: str(r.get("title", "")), False, "accent2"))
    columns += [
        ("速度", 5, lambda r: f"{float(r.get('speed') or 0):.1f}", True, "value"),
        ("击键", 5, lambda r: f"{float(r.get('jijian') or 0):.2f}", True, "value"),
        ("码长", 5, lambda r: f"{float(r.get('machang') or 0):.2f}", True, "value"),
        ("字数", 4, lambda r: str(int(r.get("length") or 0)), True, "dim"),
        ("用时", 7, lambda r: fmt_time(float(r.get("time") or 0)), True, "dim"),
    ]
    if show_extra:
        columns += [
            ("回改", 4, lambda r: count_text(r, "huigai"), True, "dim"),
            ("退格", 4, lambda r: count_text(r, "tuige"), True, "dim"),
        ]
    columns += [
        (
            "键准",
            6,
            lambda r: f"{float(r.get('key_accuracy') or 0):.1f}%",
            True,
            "dim",
        ),
        ("打词", 6, daci_text, True, "chord"),
        ("", 4, lambda r: "详情", False, "button"),
    ]

    fixed = sum(w for _, w, _, _, _ in columns if w) + (len(columns) - 1)
    title_w = max(8, content_w - fixed)

    def make_line(values: list[str], style: str | None = None) -> Text:
        line = Text()
        last = len(columns) - 1
        for i, (cell, (_, _, _, _, cell_style)) in enumerate(zip(values, columns)):
            line.append(cell, style=style or cell_style)
            if i != last:
                line.append(" ", style=style or cell_style)
        return line

    header = make_line(
        [
            (
                _fit_right(label, title_w if w is None else w)
                if right
                else _fit(label, title_w if w is None else w)
            )
            for label, w, _, right, _ in columns
        ],
        style="label",
    )
    lines: list[RenderableType] = [header]
    if total:
        for i, row in enumerate(state.history[:rows]):
            values = []
            for label, w, getter, right, _ in columns:
                ww = title_w if w is None else w
                text = str(i + 1) if label == "#" else str(getter(row))
                values.append(_fit_right(text, ww) if right else _fit(text, ww))
            lines.append(make_line(values))
            state.hits.append(
                Hit(0, top + 2 + i, width, top + 3 + i, "history_detail", i)
            )
    else:
        lines.append(
            Text("还没有成绩 · 完成一段后会自动出现在这里", style="dim")
        )
    totals = state.history_totals
    title_text = (
        f"历史成绩 · 打字 {int(totals.get('days', 0))} 天 · "
        f"总 {int(totals.get('total', 0)):,} 字 · "
        f"今日 {int(totals.get('today', 0)):,} 字 · "
        "点击行看详情 · F3 全部"
    )
    return Panel(
        Group(*lines),
        title=Text(title_text, style="title"),
        border_style="border",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _detail_panel(state: AppState, body_height: int = 30) -> Panel:
    record = state.history_detail or {}
    summary = record.get("summary") or {}
    chord = record.get("chord_stats") or {}
    if not record:
        return Panel(
            Align.center(Text("没有可显示的成绩", style="dim"), vertical="middle"),
            title=Text("成绩详情", style="title"),
            border_style="accent",
            box=box.ROUNDED,
        )

    def number(key: str, default: float = 0.0) -> float:
        value = record.get(key)
        if value is None:
            value = summary.get(key)
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    text_only = bool(record.get("text_only"))
    daci_available = record.get("daci_available", summary.get("daci_available"))
    if daci_available is False:
        daci = "—"
    else:
        daci = f"{number('daci_rate'):.1f}%"
    unit = "击" if summary.get("stroke_based", record.get("stroke_based")) else "键"
    chord_rate = record.get("chord_rate")
    if chord_rate is None:
        chord_rate = chord.get("chord_rate")
    try:
        chord_rate_text = f"{float(chord_rate):.1f}%"
    except (TypeError, ValueError):
        chord_rate_text = "—"
    chord_count = record.get("sticky")
    if chord_count is None:
        chord_count = record.get("chords", summary.get("chords"))
    if isinstance(chord_count, (list, tuple)):
        chord_count = len(chord_count)
    try:
        chord_count_text = f"{int(chord_count or 0)} 次"
    except (TypeError, ValueError):
        chord_count_text = "—"

    table = Table.grid(expand=True, padding=(0, 2))
    table.add_column(width=12, style="label")
    table.add_column(justify="right", style="value")
    table.add_column(width=12, style="label")
    table.add_column(justify="right", style="value")
    pairs = [
        ("速度", f"{number('speed'):.2f} 字/分", "用时", fmt_time(number("time"))),
        (
            "击键",
            "—" if text_only else f"{number('jijian'):.2f} {unit}/秒",
            "字数",
            f"{int(number('length'))}",
        ),
        (
            "码长",
            "—" if text_only else f"{number('machang'):.2f} {unit}/字",
            "键数",
            f"{int(number('jianshu'))}",
        ),
        ("键准", f"{number('key_accuracy', number('jianzhun')):.1f}%", "连击", f"{int(number('max_combo'))}"),
        ("回改", f"{int(number('huigai'))}", "退格", f"{int(number('tuige'))}"),
        ("错字", f"{int(number('wrong'))}", "打词率", daci),
    ]
    if not text_only:
        pairs += [
            (
                "并击",
                chord_count_text,
                "并击率",
                chord_rate_text,
            ),
            (
                "均击",
                f"{float(chord.get('avg_keys_per_stroke') or 0):.2f}",
                "最大并击",
                f"{int(chord.get('max_chord_keys') or 0)} 键",
            ),
            (
                "双手率",
                f"{float(chord.get('both_hands_rate') or 0):.0f}%",
                "峰击",
                f"{float(chord.get('peak_kps') or 0):.1f} 键/秒",
            ),
            (
                "跨度中位",
                fmt_ms(float(chord.get("span_p50_ms") or 0)),
                "节奏 CV",
                f"{float(chord.get('rhythm_cv') or 0):.3f}",
            ),
        ]
    for a, b, c, d in pairs:
        table.add_row(a, b, c, d)

    stamp = str(record.get("started_at") or "")
    title = str(record.get("title") or "")
    heading = stamp if not title else f"{stamp} · {title}"
    lines: list[RenderableType] = [table]
    grade = str(record.get("grade_text") or "")
    if grade:
        lines.append(Text(grade, style="dim"))
    if text_only:
        lines.append(
            Text("外部输入法文本模式：并击 / 键位 / 码长 / 打词未采集", style="warning")
        )
    lines.append(Text("Esc 返回 · F3 全部历史", style="dim"))
    return Panel(
        Group(*lines),
        title=Text(f"成绩详情 · {heading}", style="title"),
        border_style="accent",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _article_setup_panel(
    state: AppState, top: int, width: int, height: int
) -> Panel:
    article = state.pending_article
    if article is None:
        return Panel(
            Align.center(Text("没有待开始的文章", style="dim"), vertical="middle"),
            title=Text("开始文章", style="title"),
            border_style="accent",
            box=box.ROUNDED,
        )
    lines: list[RenderableType] = []

    def add_button(
        line: Text,
        x: int,
        row: int,
        label: str,
        action: str,
        payload: object = None,
        selected: bool = False,
    ) -> int:
        cell = f" {label} "
        w = cell_len(cell)
        line.append(cell, style="button_accent" if selected else "button")
        state.hits.append(
            Hit(x, top + 1 + row, x + w, top + 2 + row, action, payload)
        )
        return x + w + 1

    total = max(1, int(state.pending_total or 1))
    unit = "字"
    if state.pending_full:
        plan = f"一次打全文 · {article.length:,} 字"
    else:
        plan = (
            f"分段 {state.pending_size} 字/段 · 约 {total} 段 · "
            f"全文 {article.length:,} 字"
        )
    lines.append(Text(article.title, style="accent2"))
    lines.append(Text(plan, style="dim"))
    if state.pending_full and article.length > 20000:
        lines.append(
            Text(
                "提示：全文过长时滚动可能变慢，长篇小说建议用分段。",
                style="warning",
            )
        )
    lines.append(Text(""))

    row = len(lines)
    mode = Text("方式  ", style="label")
    x = 6
    x = add_button(
        mode,
        x,
        row,
        "一次打全文",
        "article_mode",
        "full",
        selected=state.pending_full,
    )
    add_button(
        mode,
        x,
        row,
        "分段",
        "article_mode",
        "segment",
        selected=not state.pending_full,
    )
    lines.append(mode)

    if not state.pending_full:
        row = len(lines)
        sizes = Text("每段  ", style="label")
        x = 6
        for size in SEGMENT_SIZES:
            x = add_button(
                sizes,
                x,
                row,
                f"{size}字",
                "article_size",
                size,
                selected=size == state.pending_size,
            )
        lines.append(sizes)

    previous = state.pending_progress
    if previous and not state.pending_full:
        lines.append(Text(""))
        prev_index = int(previous.get("index") or 0)
        prev_total = int(previous.get("total") or 0)
        prev_size = int(previous.get("segment_chars") or 0)
        done = prev_total > 0 and prev_index >= prev_total
        if done:
            info = f"上次已读完（{prev_total} 段）"
        else:
            info = (
                f"上次打到第 {prev_index + 1}"
                f"{'/' + str(prev_total) if prev_total else ''} 段"
                f"（{prev_size} 字/段）"
            )
        lines.append(Text(info, style="warning" if not done else "dim"))
        row = len(lines)
        action = Text("继续  ", style="label")
        x = 6
        if not done:
            x = add_button(
                action,
                x,
                row,
                f"继续第 {prev_index + 1} 段",
                "article_resume",
                True,
                selected=state.pending_resume,
            )
        add_button(
            action,
            x,
            row,
            "从第 1 段开始",
            "article_resume",
            False,
            selected=not state.pending_resume,
        )
        lines.append(action)

    lines.append(Text(""))
    row = len(lines)
    start = Text("")
    x = 2
    x = add_button(start, x, row, "开始", "article_start", None, selected=True)
    add_button(start, x, row, "取消", "close")
    lines.append(start)
    lines.append(Text(""))
    lines.append(
        Text(
            "Enter 开始 · ←/→ 改分段字数 · ↑/↓ 切换全文/分段 · R 继续/从头 · Esc 取消",
            style="dim",
        )
    )
    return Panel(
        Group(*lines),
        title=Text(f"开始文章 · {article.title}", style="title"),
        border_style="accent",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _history_panel(state: AppState, top: int, width: int, height: int) -> Panel:
    rows = max(1, height - 3)
    total = len(state.history)
    offset = max(0, min(state.history_offset, max(0, total - rows)))
    state.history_offset = offset
    content_w = max(30, width - 4)
    show_extra = content_w >= 88
    show_keys = content_w >= 112

    def daci_text(row: dict) -> str:
        if row.get("daci_available") is False:
            return "—"
        rate = row.get("daci_rate")
        if rate is None:
            return "—"
        return f"{float(rate):.1f}%"

    # (label, width or None for the flexible title, getter, right align, style)
    columns: list[tuple[str, int | None, object, bool, str]] = [
        ("时间", 16, lambda r: str(r.get("started_at", ""))[:16], False, "dim"),
        ("文章", None, lambda r: str(r.get("title", "")), False, "accent2"),
        ("速度", 6, lambda r: f"{float(r.get('speed') or 0):.1f}", True, "value"),
        ("击键", 5, lambda r: f"{float(r.get('jijian') or 0):.2f}", True, "value"),
    ]
    if show_extra:
        columns += [
            ("码长", 5, lambda r: f"{float(r.get('machang') or 0):.2f}", True, "value"),
            ("字数", 4, lambda r: str(int(r.get("length") or 0)), True, "dim"),
        ]
    columns += [
        (
            "并击",
            4,
            lambda r: str(r.get("chords") if r.get("chords") is not None else "—"),
            True,
            "chord",
        ),
        ("并击率", 6, lambda r: f"{float(r.get('chord_rate') or 0):.1f}%", True, "dim"),
        ("键准", 6, lambda r: f"{float(r.get('key_accuracy') or 0):.1f}%", True, "dim"),
    ]
    if show_extra:
        columns.append(("打词率", 6, daci_text, True, "chord"))
    if show_keys:
        columns.append(
            ("键数", 5, lambda r: str(int(r.get("jianshu") or 0)), True, "dim")
        )
    columns.append(("详情", 4, lambda r: "详情", False, "button"))

    fixed = sum(w for _, w, _, _, _ in columns if w) + (len(columns) - 1)
    title_w = max(8, content_w - fixed)

    def make_line(values: list[str], style: str | None = None) -> Text:
        line = Text()
        last = len(columns) - 1
        for i, (cell, (_, _, _, _, cell_style)) in enumerate(zip(values, columns)):
            line.append(cell, style=style or cell_style)
            if i != last:
                line.append(" ", style=style or cell_style)
        return line

    header = make_line(
        [
            (
                _fit_right(label, title_w if w is None else w)
                if right
                else _fit(label, title_w if w is None else w)
            )
            for label, w, _, right, _ in columns
        ],
        style="label",
    )
    lines: list[RenderableType] = [header]
    if total:
        for i, row in enumerate(state.history[offset : offset + rows]):
            values = []
            for _, w, getter, right, _ in columns:
                ww = title_w if w is None else w
                text = str(getter(row))
                values.append(_fit_right(text, ww) if right else _fit(text, ww))
            lines.append(make_line(values))
            state.hits.append(
                Hit(0, top + 2 + i, width, top + 3 + i, "history_load", offset + i)
            )
            state.hits.append(
                Hit(
                    max(0, width - 9),
                    top + 2 + i,
                    max(0, width - 2),
                    top + 3 + i,
                    "history_detail",
                    offset + i,
                )
            )
    else:
        lines.append(Text("还没有保存过成绩", style="dim"))
    totals = state.history_totals
    title_text = (
        f"历史成绩 · 打字 {int(totals.get('days', 0))} 天 · "
        f"总 {int(totals.get('total', 0)):,} 字 · "
        f"今日 {int(totals.get('today', 0)):,} 字 · "
        "点击重打 · 行尾详情看成绩 · 滚轮 · F3/Esc 返回"
    )
    return Panel(
        Group(*lines),
        title=Text(title_text, style="title"),
        border_style="accent",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _articles_panel(state: AppState, top: int, width: int, height: int) -> Panel:
    rows = max(1, height - 3)
    items = state.articles
    total = len(items)
    if total:
        state.article_cursor = max(0, min(state.article_cursor, total - 1))
        if state.article_cursor < state.article_scroll:
            state.article_scroll = state.article_cursor
        elif state.article_cursor >= state.article_scroll + rows:
            state.article_scroll = state.article_cursor - rows + 1
        state.article_scroll = max(0, min(state.article_scroll, max(0, total - rows)))
    else:
        state.article_scroll = 0

    content_w = max(24, width - 4)
    title_w = max(8, content_w - 2 - 1 - 4 - 1 - 8 - 1 - 4)
    header = Text()
    header.append("  " + _fit("标题", title_w) + " " + "字数" + " " + _fit("分类", 8) + " " + _fit("来源", 4), style="label")
    lines: list[RenderableType] = [header]
    if total:
        for i, art in enumerate(items[state.article_scroll : state.article_scroll + rows]):
            idx = state.article_scroll + i
            selected = idx == state.article_cursor
            line = Text()
            line.append("▸ " if selected else "  ", style="selected" if selected else "dim")
            line.append(_fit(art.title, title_w) + " ", style="selected" if selected else "accent2")
            line.append(f"{art.length:>4} ", style="dim")
            line.append(_fit(art.category, 8) + " ", style="dim")
            source = "文件" if art.source != "builtin" else "内置"
            line.append(_fit(source, 4), style="dim")
            lines.append(line)
            state.hits.append(
                Hit(0, top + 2 + i, width, top + 3 + i, "article_open", idx)
            )
    else:
        lines.append(Text("没有可用的文章", style="dim"))
    return Panel(
        Group(*lines),
        title=Text("文章 · 点击/Enter 载入 · 滚轮 · F4/Esc 返回", style="title"),
        border_style="accent",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _keyboard_rows(state: AppState) -> list[Text]:
    rows = ["1234567890", "qwertyuiop", "asdfghjkl;", "zxcvbnm,./"]
    last = {k.key for k in (state.last_stroke.keys if state.last_stroke else [])}
    counts = state.stats.key_counts
    out: list[Text] = []
    for row in rows:
        t = Text()
        for ch in row:
            if ch in last:
                style = "selected"
            elif counts.get(ch):
                style = "accent2"
            else:
                style = "dim"
            t.append(f" {ch} ", style=style)
        out.append(t)
    space = Text("        ")
    style = "selected" if "space" in last else ("accent2" if counts.get("space") else "dim")
    space.append(" space ", style=style)
    out.append(space)
    return out


def _chord_panel(state: AppState, body_height: int) -> Panel:
    st = state.stats
    t = Table.grid(expand=True, padding=(0, 2))
    t.add_column(width=12, style="label")
    t.add_column(justify="right", style="value")
    t.add_column(width=12, style="label")
    t.add_column(justify="right", style="value")
    pairs = [
        ("并击数", f"{st.chords}", "并击率", f"{st.chord_rate:.1f}%"),
        ("总击数", f"{st.strokes}", "均击", f"{st.avg_keys_per_stroke:.2f}"),
        ("最大并击", f"{st.max_chord_keys} 键", "双手率", f"{st.both_hands_rate:.1f}%"),
        ("跨度中位", fmt_ms(st.span_p50_ms), "跨度 P90", fmt_ms(st.span_p90_ms)),
        ("峰击", f"{st.peak_kps:.1f} 键/秒", "节奏 CV", f"{st.rhythm_cv:.3f}"),
        ("当量击键", f"{st.equiv_jijian:.2f}", "当量码长", f"{st.equiv_machang:.2f}"),
    ]
    for a, b, c, d in pairs:
        t.add_row(a, b, c, d)
    hist = Text("键数分布  ", style="label")
    for label, value in st.histogram.items():
        hist.append(f"{label}键 ", style="dim")
        hist.append(f"{value}  ", style="accent2")
    hist.append("\n键法  ", style="label")
    hist.append(summarize_hands(st), style="dim")

    top = Text("高频并击  ", style="label")
    if st.top_chords:
        for keys, count in st.top_chords:
            top.append(f"{keys}×{count}  ", style="chord")
    else:
        top.append("—", style="dim")

    show_keyboard = body_height >= 24
    rows = max(3, min(14, body_height - (18 if show_keyboard else 13)))
    table = Table(box=box.SIMPLE_HEAD, show_edge=False, padding=(0, 1), expand=True)
    table.add_column("#", width=4, style="dim", justify="right")
    table.add_column("键", style="chord")
    table.add_column("跨度", justify="right")
    table.add_column("按住", justify="right")
    table.add_column("手", style="dim")
    table.add_column("码", style="accent2")
    table.add_column("上屏", style="correct")
    recent = state.tracker.completed[-rows:]
    for s in recent:
        table.add_row(
            str(s.id),
            s.keys_display,
            f"{s.span_ms:.1f}ms",
            f"{s.hold_ms:.1f}ms",
            s.hand_kind,
            " ".join(s.codes),
            s.committed,
        )
    body: list[RenderableType] = [t, hist, top]
    if show_keyboard:
        body.append(Text("键位热力（本击高亮）", style="label"))
        body.extend(_keyboard_rows(state))
    body.append(table)
    return Panel(
        Group(*body),
        title=Text("并击明细 · Esc/返回 关闭", style="title"),
        border_style="chord",
        box=box.ROUNDED,
        padding=(0, 1),
    )


def _panel_split(
    body_h: int, default_attempt: int, cfg: Config
) -> tuple[int, int]:
    """Return fixed (prompt_rows, attempt_rows) that sum to body_h."""
    min_prompt, min_attempt = 6, 3
    attempt = int(cfg.input_rows) or default_attempt
    prompt = int(cfg.prompt_rows) or (body_h - attempt)
    attempt = max(min_attempt, min(attempt, body_h - min_prompt))
    prompt = max(min_prompt, min(prompt, body_h - attempt))
    if cfg.prompt_rows and not cfg.input_rows:
        attempt = max(min_attempt, body_h - prompt)
    elif not cfg.prompt_rows:
        prompt = max(min_prompt, body_h - attempt)
    elif prompt + attempt < body_h:
        prompt = body_h - attempt
    elif prompt + attempt > body_h:
        attempt = max(min_attempt, body_h - prompt)
        prompt = body_h - attempt
    return prompt, attempt


def build_layout(state: AppState, width: int, height: int) -> Layout:
    width = max(20, width)
    height = max(10, height)
    state.hits.clear()
    overlay = state.overlay is not None
    metrics_rows = (_METRIC_COUNT + metric_columns(width) - 1) // metric_columns(width)
    metrics_h = metrics_rows
    history_h = 0
    if not overlay and height >= 20:
        history_h = 5 if height >= 28 else 4
    body_top = 1
    body_height = height - 1 - (0 if overlay else metrics_h) - 2 - history_h
    show_side = (
        state.config.show_side_panel
        and width >= _SIDE_MIN_WIDTH
        and height >= 14
        and state.overlay is None
    )
    root = Layout(name="root")
    parts = [Layout(name="header", size=1)]
    if not overlay:
        parts.append(Layout(name="body", ratio=1))
        parts.append(Layout(name="metrics", size=metrics_h))
        if history_h:
            parts.append(Layout(name="history", size=history_h))
    else:
        parts.append(Layout(name="body", ratio=1))
    parts.append(Layout(name="footer", size=2))
    root.split_column(*parts)
    root["header"].update(_header(state, width))
    if not overlay:
        root["metrics"].update(_metrics(state, width))
        if history_h:
            root["history"].update(
                _history_strip(state, height - 2 - history_h, width, history_h)
            )
    root["footer"].update(_footer(state, width, height))
    state.hits.append(Hit(0, 0, width, 1, "articles"))

    body = root["body"]
    if state.overlay == "help":
        body.update(_help_panel())
        return root
    if state.overlay == "history":
        body.update(_history_panel(state, body_top, width, body_height))
        return root
    if state.overlay == "articles":
        body.update(_articles_panel(state, body_top, width, body_height))
        return root
    if state.overlay == "article_setup":
        body.update(_article_setup_panel(state, body_top, width, body_height))
        return root
    if state.overlay == "random":
        body.update(_random_panel(state, body_top, width))
        return root
    if state.overlay == "web":
        body.update(_web_panel(state, body_top, width))
        return root
    if state.overlay == "dicts":
        body.update(_dicts_panel(state, body_top, width, body_height))
        return root
    if state.overlay == "chords":
        body.update(_chord_panel(state, body_height))
        return root
    if state.overlay == "detail":
        body.update(_detail_panel(state, body_height))
        return root
    if state.overlay == "results":
        body.update(_result_panel(state, body_height))
        return root
    if state.paused and not state.auto_paused:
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
        side_w = min(_SIDE_WIDTH, width // 3)
        body.split_row(
            Layout(name="main", ratio=1),
            Layout(name="side", size=side_w),
        )
        main = body["main"]
        prompt_h, attempt_h = _panel_split(
            body_height, max(3, min(9, height // 5)), state.config
        )
        main.split_column(
            Layout(name="prompt", size=prompt_h),
            Layout(name="attempt", size=attempt_h),
        )
        main_w = width - side_w
        main["prompt"].update(
            _prompt_panel(state, main_w, prompt_h, body_top, 0)
        )
        main["attempt"].update(_attempt_panel(state, main_w, attempt_h))
        state.hits.append(Hit(0, body_top, main_w, body_top + prompt_h, "recenter"))
        state.hits.append(
            Hit(
                width - side_w,
                body_top,
                width,
                height - 2 - metrics_h,
                "chord_detail",
            )
        )
        state.divider_body_h = prompt_h + attempt_h
        state.divider_prompt_h = prompt_h
        state.hits.append(
            Hit(
                0,
                body_top + prompt_h - 1,
                main_w,
                body_top + prompt_h + 1,
                "resize_split",
                prompt_h,
            )
        )
        side = body["side"]
        side_h = body_height
        has_rhythm = side_h >= 18
        if has_rhythm:
            last_h = max(4, min(6, side_h // 3))
            hist_h = max(4, min(8 if height >= 32 else 6, side_h - last_h - 2))
            if last_h + hist_h >= side_h:
                hist_h = max(1, side_h - last_h - 1)
            side.split_column(
                Layout(name="last", size=last_h),
                Layout(name="hist", size=hist_h),
                Layout(name="rhythm", ratio=1),
            )
        else:
            # Very short windows keep the two most useful panels and drop
            # the sparkline area instead of hiding the whole side column.
            last_h = max(4, min(6, side_h // 2))
            hist_h = max(4, side_h - last_h)
            side.split_column(
                Layout(name="last", size=last_h),
                Layout(name="hist", size=hist_h),
            )
        side["last"].update(_last_chord_panel(state))
        side["hist"].update(_hist_panel(state, side["hist"].size))
        if has_rhythm:
            side["rhythm"].update(_rhythm_panel(state))
    else:
        prompt_h, attempt_h = _panel_split(
            body_height, max(3, min(8, height // 5)), state.config
        )
        body.split_column(
            Layout(name="prompt", size=prompt_h),
            Layout(name="attempt", size=attempt_h),
        )
        body["prompt"].update(
            _prompt_panel(state, width, prompt_h, body_top, 0)
        )
        body["attempt"].update(_attempt_panel(state, width, attempt_h))
        state.hits.append(Hit(0, body_top, width, body_top + prompt_h, "recenter"))
        state.divider_body_h = prompt_h + attempt_h
        state.divider_prompt_h = prompt_h
        state.hits.append(
            Hit(
                0,
                body_top + prompt_h - 1,
                width,
                body_top + prompt_h + 1,
                "resize_split",
                prompt_h,
            )
        )
    return root
