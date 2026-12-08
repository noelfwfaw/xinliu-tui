"""Small clipboard helper used by the prompt text selection.

The app runs in a Windows console and cannot rely on a GUI toolkit, so the
native clipboard API is used first.  A tkinter fallback keeps the feature
working on other platforms during development.
"""

from __future__ import annotations

import ctypes
import os


def _windows_copy(text: str) -> bool:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.restype = ctypes.c_void_p
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]

    data = (text + "\0").encode("utf-16-le")
    opened = False
    handle = None
    try:
        if not user32.OpenClipboard(None):
            return False
        opened = True
        if not user32.EmptyClipboard():
            return False
        handle = kernel32.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
        if not handle:
            return False
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            return False
        try:
            ctypes.memmove(pointer, data, len(data))
        finally:
            kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(13, handle):  # CF_UNICODETEXT
            return False
        handle = None  # the clipboard now owns the memory
        return True
    finally:
        if handle:
            kernel32.GlobalFree(handle)
        if opened:
            user32.CloseClipboard()


def _tk_copy(text: str) -> bool:
    try:
        import tkinter

        root = tkinter.Tk()
        root.withdraw()
        try:
            root.clipboard_clear()
            root.clipboard_append(text)
            root.update()
        finally:
            root.destroy()
        return True
    except Exception:  # noqa: BLE001 - clipboard support is best effort
        return False


def copy_text(text: str) -> bool:
    """Put ``text`` on the system clipboard.  Returns success."""
    if not text:
        return False
    if os.name == "nt":
        try:
            return _windows_copy(text)
        except Exception:  # noqa: BLE001 - fall through to the fallback
            pass
    return _tk_copy(text)
