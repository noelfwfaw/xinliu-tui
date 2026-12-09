"""Detect whether our console window is the foreground window.

The typing timer should pause when the user clicks another application (for
example to look a word up), not merely when they stop typing to think.  On
Windows the visible window belongs to the terminal host, so matching the
foreground title is the practical way to tell whether our tab/window is
active.  Other platforms return True and rely on the app's own pause key.
"""

from __future__ import annotations

import ctypes
import os


def _windows_focus() -> bool:
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    title = buf.value
    lowered = title.lower()
    return "xinliu" in lowered or "心流" in title


def window_has_focus() -> bool:
    if os.name != "nt":
        return True
    try:
        return _windows_focus()
    except Exception:  # noqa: BLE001 - never break typing over focus probing
        return True
