"""A tiny diff renderer for the full-screen TUI.

Rich's ``Live`` renderer erases and repaints its whole live region on every
refresh.  On Windows console hosts that can look like a flash on every
keystroke, even in the alternate screen.  This renderer renders the same Rich
layout to lines once, then writes only the rows that actually changed.

It deliberately uses only ANSI cursor addressing; it is used after the
Windows back end has enabled VT processing.  The alternate screen keeps the
user's scrollback intact.
"""

from __future__ import annotations

import io
from typing import TYPE_CHECKING

from rich.console import Console, RenderableType

if TYPE_CHECKING:
    from rich.layout import Layout


class AnsiScreen:
    def __init__(self, console: Console):
        self.console = console
        self.file = console.file
        self.size: tuple[int, int] = (0, 0)
        self._previous: list[str] = []
        self._started = False
        self.alt_screen = False

    # -- lifecycle -----------------------------------------------------
    def start(self) -> None:
        if self._started:
            return
        self.alt_screen = self.console.set_alt_screen(True)
        # Every frame writes full-width rows at absolute positions; disabling
        # autowrap avoids a pending-wrap scroll at the bottom-right cell.
        self.file.write("\x1b[?7l")
        self.console.show_cursor(False)
        self._started = True
        self._previous = []
        self.size = (0, 0)

    def stop(self) -> None:
        if not self._started:
            return
        self.file.write("\x1b[?7h")
        self.console.show_cursor(True)
        if self.alt_screen:
            self.console.set_alt_screen(False)
        try:
            self.file.flush()
        except Exception:
            pass
        self._started = False

    # -- rendering -----------------------------------------------------
    def _lines(self, layout: "Layout", width: int, height: int) -> list[str]:
        options = self.console.options.update_dimensions(width, height)
        rich_lines = self.console.render_lines(layout, options, pad=True)
        out: list[str] = []
        for line in rich_lines[:height]:
            out.append(self.console._render_buffer(line))
        # A layout normally fills the screen, but keep the frame stable if a
        # terminal reports a size that the layout cannot quite fill.
        while len(out) < height:
            out.append(" " * width)
        return out

    def update(self, layout: "Layout", width: int, height: int) -> None:
        width = max(1, width)
        height = max(1, height)
        lines = self._lines(layout, width, height)
        resized = (width, height) != self.size
        chunks: list[str] = []
        if resized or not self._previous:
            if resized and self._started:
                # Clear once after a resize; normal frames never clear.
                chunks.append("\x1b[2J")
            for row, line in enumerate(lines, 1):
                # Every line is padded to the full width, so there is no
                # stale tail to erase.  Avoid EL (erase-line) here: writing a
                # full-width line may leave the terminal in a "wrap pending"
                # state, and EL could then clear the start of the next row.
                chunks.append(f"\x1b[{row};1H{line}\x1b[0m")
        else:
            for row, line in enumerate(lines, 1):
                if row > len(self._previous) or line != self._previous[row - 1]:
                    chunks.append(f"\x1b[{row};1H{line}\x1b[0m")
        if chunks:
            self.file.write("".join(chunks))
            try:
                self.file.flush()
            except Exception:
                pass
        self._previous = lines
        self.size = (width, height)

    # -- snapshot helpers ---------------------------------------------
    @staticmethod
    def render_to_string(
        console: Console, layout: "Layout", width: int, height: int
    ) -> str:
        """Plain-text rendering for tests/snapshots."""
        options = console.options.update_dimensions(width, height)
        lines = console.render_lines(layout, options, pad=True)
        buf = io.StringIO()
        for line in lines:
            buf.write("".join(segment.text for segment in line))
            buf.write("\n")
        return buf.getvalue()
