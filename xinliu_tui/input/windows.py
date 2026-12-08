"""Windows console back end built directly on the Win32 console API."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import logging
import os
import sys
import time

from ..events import KeyEvent, MouseEvent, ResizeEvent, VK, normalize_key
from .base import InputBackend, InputUnavailable

if sys.platform != "win32":  # pragma: no cover - imported only on Windows
    raise ImportError("WindowsConsoleInput is only available on Windows")

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)

STD_INPUT_HANDLE = -10
STD_OUTPUT_HANDLE = -11

ENABLE_PROCESSED_INPUT = 0x0001
ENABLE_LINE_INPUT = 0x0002
ENABLE_ECHO_INPUT = 0x0004
ENABLE_WINDOW_INPUT = 0x0008
ENABLE_MOUSE_INPUT = 0x0010
ENABLE_INSERT_MODE = 0x0020
ENABLE_QUICK_EDIT_MODE = 0x0040
ENABLE_EXTENDED_FLAGS = 0x0080
ENABLE_VIRTUAL_TERMINAL_INPUT = 0x0200

ENABLE_PROCESSED_OUTPUT = 0x0001
ENABLE_WRAP_AT_EOL_OUTPUT = 0x0002
ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
DISABLE_NEWLINE_AUTO_RETURN = 0x0008

KEY_EVENT = 0x0001
MOUSE_EVENT = 0x0002
WINDOW_BUFFER_SIZE_EVENT = 0x0004

MOUSE_MOVED = 0x0001
DOUBLE_CLICK = 0x0002
MOUSE_WHEELED = 0x0004
MOUSE_HWHEELED = 0x0008

FROM_LEFT_1ST_BUTTON_PRESSED = 0x0001
RIGHTMOST_BUTTON_PRESSED = 0x0002
FROM_LEFT_2ND_BUTTON_PRESSED = 0x0004
FROM_LEFT_3RD_BUTTON_PRESSED = 0x0008
FROM_LEFT_4TH_BUTTON_PRESSED = 0x0010

RIGHT_ALT_PRESSED = 0x0001
LEFT_ALT_PRESSED = 0x0002
RIGHT_CTRL_PRESSED = 0x0004
LEFT_CTRL_PRESSED = 0x0008
SHIFT_PRESSED = 0x0010
ENHANCED_KEY = 0x0100


class COORD(ctypes.Structure):
    _fields_ = [("X", wintypes.SHORT), ("Y", wintypes.SHORT)]


class KEY_EVENT_RECORD(ctypes.Structure):
    _fields_ = [
        ("bKeyDown", wintypes.BOOL),
        ("wRepeatCount", wintypes.WORD),
        ("wVirtualKeyCode", wintypes.WORD),
        ("wVirtualScanCode", wintypes.WORD),
        ("uChar", ctypes.c_wchar),
        ("dwControlKeyState", wintypes.DWORD),
    ]


class WINDOW_BUFFER_SIZE_RECORD(ctypes.Structure):
    _fields_ = [("dwSize", COORD)]


class MOUSE_EVENT_RECORD(ctypes.Structure):
    _fields_ = [
        ("dwMousePosition", COORD),
        ("dwButtonState", wintypes.DWORD),
        ("dwControlKeyState", wintypes.DWORD),
        ("dwEventFlags", wintypes.DWORD),
    ]


class MENU_EVENT_RECORD(ctypes.Structure):
    _fields_ = [("dwCommandId", wintypes.UINT)]


class FOCUS_EVENT_RECORD(ctypes.Structure):
    _fields_ = [("bSetFocus", wintypes.BOOL)]


class _EVENT_UNION(ctypes.Union):
    _fields_ = [
        ("KeyEvent", KEY_EVENT_RECORD),
        ("SizeEvent", WINDOW_BUFFER_SIZE_RECORD),
        ("MouseEvent", MOUSE_EVENT_RECORD),
        ("MenuEvent", MENU_EVENT_RECORD),
        ("FocusEvent", FOCUS_EVENT_RECORD),
    ]


class INPUT_RECORD(ctypes.Structure):
    _fields_ = [("EventType", wintypes.WORD), ("Event", _EVENT_UNION)]


class SMALL_RECT(ctypes.Structure):
    _fields_ = [
        ("Left", wintypes.SHORT),
        ("Top", wintypes.SHORT),
        ("Right", wintypes.SHORT),
        ("Bottom", wintypes.SHORT),
    ]


class CONSOLE_SCREEN_BUFFER_INFO(ctypes.Structure):
    _fields_ = [
        ("dwSize", COORD),
        ("dwCursorPosition", COORD),
        ("wAttributes", wintypes.WORD),
        ("srWindow", SMALL_RECT),
        ("dwMaximumWindowSize", COORD),
    ]


_k32.GetStdHandle.argtypes = [wintypes.DWORD]
_k32.GetStdHandle.restype = wintypes.HANDLE
_k32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
_k32.GetConsoleMode.restype = wintypes.BOOL
_k32.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_k32.SetConsoleMode.restype = wintypes.BOOL
_k32.GetNumberOfConsoleInputEvents.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(wintypes.DWORD),
]
_k32.GetNumberOfConsoleInputEvents.restype = wintypes.BOOL
_k32.ReadConsoleInputW.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(INPUT_RECORD),
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
]
_k32.ReadConsoleInputW.restype = wintypes.BOOL
_k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_k32.WaitForSingleObject.restype = wintypes.DWORD
_k32.SetConsoleTitleW.argtypes = [wintypes.LPCWSTR]
_k32.SetConsoleTitleW.restype = wintypes.BOOL
_k32.GetConsoleScreenBufferInfo.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(CONSOLE_SCREEN_BUFFER_INFO),
]
_k32.GetConsoleScreenBufferInfo.restype = wintypes.BOOL
_k32.SetConsoleScreenBufferSize.argtypes = [wintypes.HANDLE, COORD]
_k32.SetConsoleScreenBufferSize.restype = wintypes.BOOL
_k32.SetConsoleWindowInfo.argtypes = [
    wintypes.HANDLE,
    wintypes.BOOL,
    ctypes.POINTER(SMALL_RECT),
]
_k32.SetConsoleWindowInfo.restype = wintypes.BOOL


def restore_console_size(cols: int, rows: int) -> bool:
    """Best-effort resize of the console/terminal window to a remembered size.

    Works in conhost and in current Windows Terminal builds: the buffer is
    enlarged first, then the visible window is set.  If the host refuses
    (e.g. the requested size exceeds the screen), the caller keeps the
    current size.
    """
    cols = max(20, min(400, int(cols)))
    rows = max(10, min(200, int(rows)))
    # In Windows Terminal, SetConsoleWindowInfo changes the ConPTY buffer but
    # does not reliably resize the host window, which clips the UI. The
    # launcher passes the remembered size to `wt --size` instead.
    if os.environ.get("WT_SESSION"):
        return False
    h = _k32.GetStdHandle(STD_OUTPUT_HANDLE)
    info = CONSOLE_SCREEN_BUFFER_INFO()
    if not _k32.GetConsoleScreenBufferInfo(h, ctypes.byref(info)):
        return False
    buf_w = max(int(info.dwSize.X), cols)
    buf_h = max(int(info.dwSize.Y), rows)
    _k32.SetConsoleScreenBufferSize(h, COORD(buf_w, buf_h))
    rect = SMALL_RECT(0, 0, cols - 1, rows - 1)
    if not _k32.SetConsoleWindowInfo(h, True, ctypes.byref(rect)):
        return False
    return True


def enable_vt_output() -> bool:
    """Enable ANSI/VT processing on the current stdout console.

    Must be called before Rich creates its ``Console``: Rich caches the
    console capability, and a stale ``legacy_windows=True`` makes
    ``Live(screen=True)`` fall back to legacy line-by-line redraws.
    """
    h_out = _k32.GetStdHandle(STD_OUTPUT_HANDLE)
    mode = wintypes.DWORD()
    if not _k32.GetConsoleMode(h_out, ctypes.byref(mode)):
        return False
    new_mode = (
        mode.value
        | ENABLE_PROCESSED_OUTPUT
        | ENABLE_VIRTUAL_TERMINAL_PROCESSING
    )
    if not _k32.SetConsoleMode(h_out, new_mode):
        return False
    return bool(new_mode & ENABLE_VIRTUAL_TERMINAL_PROCESSING)


def _console_size() -> tuple[int, int]:
    try:
        size = os.get_terminal_size()
        return max(20, size.columns), max(8, size.lines)
    except OSError:
        try:
            size = os.get_terminal_size(STD_OUTPUT_HANDLE)
            return max(20, size.columns), max(8, size.lines)
        except OSError:
            return 100, 30


class WindowsConsoleInput(InputBackend):
    """Raw console input with key-up records.

    Notes
    -----
    * Processed input and echo are disabled; Ctrl+C becomes an ordinary key.
    * The console does not attach a timestamp to key records.  We timestamp
      immediately when a record is drained.  The event order and the key-up
      records are exact, so ``overlap`` (two keys held together) is reliable;
      very tight press intervals may be quantised by the polling loop.
    """

    def __init__(self) -> None:
        self._h_in = _k32.GetStdHandle(STD_INPUT_HANDLE)
        self._h_out = _k32.GetStdHandle(STD_OUTPUT_HANDLE)
        if self._h_in in (None, 0, wintypes.HANDLE(-1).value):
            raise InputUnavailable("stdin is not a console handle")
        self._old_in: int | None = None
        self._old_out: int | None = None
        self._held: set[int] = set()
        self._mouse_down: set[int] = set()
        self._seq = 0
        self._pending_high_surrogate: str | None = None
        self._size = _console_size()
        self._resized = False
        self._started = False

    # -- lifecycle -----------------------------------------------------
    def __enter__(self) -> "WindowsConsoleInput":
        self.start()
        return self

    def start(self) -> None:
        if self._started:
            return
        in_mode = wintypes.DWORD()
        out_mode = wintypes.DWORD()
        if not _k32.GetConsoleMode(self._h_in, ctypes.byref(in_mode)):
            raise InputUnavailable("cannot read console input mode")
        if not _k32.GetConsoleMode(self._h_out, ctypes.byref(out_mode)):
            raise InputUnavailable("cannot read console output mode")
        self._old_in = int(in_mode.value)
        self._old_out = int(out_mode.value)

        new_in = in_mode.value
        new_in |= ENABLE_EXTENDED_FLAGS | ENABLE_WINDOW_INPUT | ENABLE_MOUSE_INPUT
        new_in &= ~(
            ENABLE_LINE_INPUT
            | ENABLE_ECHO_INPUT
            | ENABLE_PROCESSED_INPUT
            | ENABLE_QUICK_EDIT_MODE
            | ENABLE_INSERT_MODE
            | ENABLE_VIRTUAL_TERMINAL_INPUT
        )
        new_out = out_mode.value
        new_out |= ENABLE_PROCESSED_OUTPUT | ENABLE_VIRTUAL_TERMINAL_PROCESSING
        new_out |= ENABLE_WRAP_AT_EOL_OUTPUT
        _k32.SetConsoleTitleW("XinLiu TUI")
        if not _k32.SetConsoleMode(self._h_in, new_in):
            raise InputUnavailable("cannot enable raw console input")
        _k32.SetConsoleMode(self._h_out, new_out)
        self._started = True

    def close(self) -> None:
        if not self._started:
            return
        if self._old_in is not None:
            _k32.SetConsoleMode(self._h_in, self._old_in)
        if self._old_out is not None:
            _k32.SetConsoleMode(self._h_out, self._old_out)
        self._started = False

    # -- reading -------------------------------------------------------
    def poll(self, timeout: float = 0.0) -> list[KeyEvent | ResizeEvent]:
        if not self._started:
            self.start()
        events: list[KeyEvent | ResizeEvent] = []
        available = wintypes.DWORD()
        _k32.GetNumberOfConsoleInputEvents(self._h_in, ctypes.byref(available))
        if available.value == 0 and timeout > 0:
            _k32.WaitForSingleObject(self._h_in, max(1, int(timeout * 1000)))
            _k32.GetNumberOfConsoleInputEvents(self._h_in, ctypes.byref(available))

        while available.value:
            batch = min(int(available.value), 128)
            records = (INPUT_RECORD * batch)()
            read = wintypes.DWORD()
            if not _k32.ReadConsoleInputW(
                self._h_in, records, batch, ctypes.byref(read)
            ):
                break
            now = time.perf_counter()
            for i in range(read.value):
                rec = records[i]
                if rec.EventType == KEY_EVENT:
                    ev = self._convert_key(rec.Event.KeyEvent, now + i * 1e-6)
                    if ev is not None:
                        events.append(ev)
                elif rec.EventType == MOUSE_EVENT:
                    mouse = self._convert_mouse(rec.Event.MouseEvent, now + i * 1e-6)
                    events.extend(mouse)
                elif rec.EventType == WINDOW_BUFFER_SIZE_EVENT:
                    self._size = _console_size()
                    self._resized = True
                    events.append(ResizeEvent(now, *self._size))
            _k32.GetNumberOfConsoleInputEvents(self._h_in, ctypes.byref(available))
        return events

    def _convert_mouse(self, rec: MOUSE_EVENT_RECORD, t: float) -> list[MouseEvent]:
        state = int(rec.dwButtonState)
        flags = int(rec.dwEventFlags)
        ctrl_state = int(rec.dwControlKeyState)
        x = int(rec.dwMousePosition.X)
        y = int(rec.dwMousePosition.Y)
        # Console mouse coordinates are screen-buffer coordinates; hit boxes
        # are viewport-relative.  Subtract the visible window origin so clicks
        # on the bottom toolbar work even when the terminal keeps scrollback.
        # Some hosts already report viewport-relative cells; only shift when
        # the raw cell lies inside the buffer window.
        raw_x, raw_y = x, y
        info = CONSOLE_SCREEN_BUFFER_INFO()
        h_out = getattr(self, "_h_out", None)
        if h_out and _k32.GetConsoleScreenBufferInfo(h_out, ctypes.byref(info)):
            left, top = int(info.srWindow.Left), int(info.srWindow.Top)
            if left <= raw_x <= int(info.srWindow.Right):
                x = raw_x - left
            if top <= raw_y <= int(info.srWindow.Bottom):
                y = raw_y - top
            logging.getLogger("xinliu").debug(
                "mouse raw=(%s,%s) window=(%s,%s)-(%s,%s) -> (%s,%s)",
                raw_x,
                raw_y,
                left,
                top,
                int(info.srWindow.Right),
                int(info.srWindow.Bottom),
                x,
                y,
            )
        shift = bool(ctrl_state & SHIFT_PRESSED)
        ctrl = bool(ctrl_state & (LEFT_CTRL_PRESSED | RIGHT_CTRL_PRESSED))
        alt = bool(ctrl_state & (LEFT_ALT_PRESSED | RIGHT_ALT_PRESSED))
        out: list[MouseEvent] = []

        if flags & (MOUSE_WHEELED | MOUSE_HWHEELED):
            raw = (state >> 16) & 0xFFFF
            if raw > 0x7FFF:
                raw -= 0x10000
            out.append(
                MouseEvent(
                    t=t,
                    x=x,
                    y=y,
                    action="wheel",
                    button="none",
                    wheel=raw,
                    shift=shift,
                    ctrl=ctrl,
                    alt=alt,
                )
            )
            return out

        current: set[int] = set()
        if state & FROM_LEFT_1ST_BUTTON_PRESSED:
            current.add(0)
        if state & RIGHTMOST_BUTTON_PRESSED:
            current.add(1)
        if state & FROM_LEFT_2ND_BUTTON_PRESSED:
            current.add(2)
        if state & FROM_LEFT_3RD_BUTTON_PRESSED:
            current.add(3)
        if state & FROM_LEFT_4TH_BUTTON_PRESSED:
            current.add(4)
        names = {0: "left", 1: "right", 2: "middle", 3: "x1", 4: "x2"}

        for b in current - self._mouse_down:
            out.append(
                MouseEvent(t=t, x=x, y=y, action="down", button=names[b], shift=shift, ctrl=ctrl, alt=alt)
            )
        for b in self._mouse_down - current:
            out.append(
                MouseEvent(t=t, x=x, y=y, action="up", button=names[b], shift=shift, ctrl=ctrl, alt=alt)
            )
        self._mouse_down = current
        if flags & MOUSE_MOVED and current:
            b = 0 if 0 in current else sorted(current)[0]
            out.append(
                MouseEvent(
                    t=t,
                    x=x,
                    y=y,
                    action="move",
                    button=names[b],
                    shift=shift,
                    ctrl=ctrl,
                    alt=alt,
                )
            )
        if flags & DOUBLE_CLICK and not out:
            out.append(
                MouseEvent(t=t, x=x, y=y, action="double", button="left", shift=shift, ctrl=ctrl, alt=alt)
            )
        return out

    def _convert_key(self, rec: KEY_EVENT_RECORD, t: float) -> KeyEvent | None:
        vk = int(rec.wVirtualKeyCode)
        scan = int(rec.wVirtualScanCode)
        down = bool(rec.bKeyDown)
        char = rec.uChar or ""
        if self._pending_high_surrogate is not None:
            if char and 0xDC00 <= ord(char) <= 0xDFFF:
                char = self._pending_high_surrogate + char
            self._pending_high_surrogate = None
        elif char and 0xD800 <= ord(char) <= 0xDBFF:
            self._pending_high_surrogate = char

        state = int(rec.dwControlKeyState)
        shift = bool(state & SHIFT_PRESSED)
        ctrl = bool(state & (LEFT_CTRL_PRESSED | RIGHT_CTRL_PRESSED))
        alt = bool(state & (LEFT_ALT_PRESSED | RIGHT_ALT_PRESSED))

        repeat = False
        if down:
            if vk in self._held:
                repeat = True
            else:
                self._held.add(vk)
        else:
            self._held.discard(vk)

        # NumLock / CapsLock produce no useful character; keep them out of
        # the typing stream but still record them for the raw replay.
        if not char and vk in VK:
            key = VK[vk]
        else:
            key = normalize_key(vk, char)
        self._seq += 1
        # VK_PACKET (0xE7) is Unicode injected by SendInput / an IME.  Some
        # IMEs also commit a wide character with no scan code.
        injected = vk == 0xE7 or (
            bool(char) and ord(char) > 127 and scan == 0
        )
        return KeyEvent(
            seq=self._seq,
            t=t,
            down=down,
            vk=vk,
            scan=scan,
            char=char,
            key=key,
            repeat=repeat,
            shift=shift,
            ctrl=ctrl,
            alt=alt,
            injected=injected,
        )

    def restore_size(self, cols: int, rows: int) -> bool:
        if not restore_console_size(cols, rows):
            return False
        self._size = _console_size()
        self._resized = False
        return True

    def size(self) -> tuple[int, int]:
        if not self._resized:
            self._size = _console_size()
        self._resized = False
        return self._size
