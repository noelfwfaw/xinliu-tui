"""Optional low-level keyboard hook for external-IME chord telemetry.

When a system IME such as 速录宝 owns the keyboard, the console only receives
the committed Chinese characters.  This hook observes the physical key
down/up stream independently, so the follow-typing trainer can still record
并击 data while the external IME produces the text.

The hook is read-only: it never swallows or alters a key.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import queue
import sys
import threading
import time

from ..events import KeyEvent, normalize_key

if sys.platform != "win32":  # pragma: no cover
    raise ImportError("KeyboardHook is only available on Windows")

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WH_KEYBOARD_LL = 13
HC_ACTION = 0
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012
LLKHF_INJECTED = 0x10

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_CAPITAL = 0x14

LRESULT = ctypes.c_ssize_t
WPARAM = wintypes.WPARAM
LPARAM = wintypes.LPARAM
HHOOK = ctypes.c_void_p


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


_HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, WPARAM, LPARAM)

_user32.SetWindowsHookExW.argtypes = [
    ctypes.c_int,
    _HOOKPROC,
    wintypes.HINSTANCE,
    wintypes.DWORD,
]
_user32.SetWindowsHookExW.restype = HHOOK
_user32.UnhookWindowsHookEx.argtypes = [HHOOK]
_user32.UnhookWindowsHookEx.restype = wintypes.BOOL
_user32.CallNextHookEx.argtypes = [HHOOK, ctypes.c_int, WPARAM, LPARAM]
_user32.CallNextHookEx.restype = LRESULT
_user32.GetMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
]
_user32.GetMessageW.restype = wintypes.BOOL
_user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, WPARAM, LPARAM]
_user32.PostThreadMessageW.restype = wintypes.BOOL
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowTextW.restype = ctypes.c_int
_user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
_user32.GetAsyncKeyState.restype = ctypes.c_short
_kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
_kernel32.GetModuleHandleW.restype = wintypes.HMODULE
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD

_OEM = {
    0xBA: ";",
    0xBB: "=",
    0xBC: ",",
    0xBD: "-",
    0xBE: ".",
    0xBF: "/",
    0xC0: "`",
    0xDB: "[",
    0xDC: "\\",
    0xDD: "]",
    0xDE: "'",
}


def _key_for_vk(vk: int) -> str:
    if vk in _OEM:
        return _OEM[vk]
    return normalize_key(vk, "")


class KeyboardHook:
    def __init__(self, *, focus_only: bool = True):
        self.events: queue.Queue[KeyEvent] = queue.Queue()
        self.focus_only = focus_only
        self.error: str | None = None
        self._hook: HHOOK | None = None
        self._thread_id: int | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._callback = _HOOKPROC(self._proc)
        self._held: set[int] = set()
        self._seq = 0
        self._started = False

    # -- lifecycle -----------------------------------------------------
    def start(self, timeout: float = 2.0) -> bool:
        if self._started:
            return True
        self._thread = threading.Thread(
            target=self._run, name="xinliu-keyboard-hook", daemon=True
        )
        self._thread.start()
        self._ready.wait(timeout)
        self._started = self.error is None and self._hook is not None
        return self._started

    def stop(self) -> None:
        if self._thread_id:
            _user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        self._started = False

    def poll(self) -> list[KeyEvent]:
        out: list[KeyEvent] = []
        while True:
            try:
                out.append(self.events.get_nowait())
            except queue.Empty:
                break
        return out

    # -- worker --------------------------------------------------------
    def _run(self) -> None:
        try:
            self._thread_id = int(_kernel32.GetCurrentThreadId())
            hmod = _kernel32.GetModuleHandleW(None)
            self._hook = _user32.SetWindowsHookExW(
                WH_KEYBOARD_LL, self._callback, hmod, 0
            )
            if not self._hook:
                self.error = f"SetWindowsHookEx failed: {ctypes.get_last_error()}"
                return
            self._ready.set()
            msg = wintypes.MSG()
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        except Exception as exc:  # keep the TUI usable if hooking fails
            self.error = str(exc)
        finally:
            self._ready.set()
            if self._hook:
                _user32.UnhookWindowsHookEx(self._hook)
                self._hook = None

    def _foreground_is_ours(self) -> bool:
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return False
        buf = ctypes.create_unicode_buffer(256)
        _user32.GetWindowTextW(hwnd, buf, 256)
        title = buf.value
        return "XinLiu" in title or "心流" in title

    def _proc(self, n_code: int, w_param: int, l_param: int) -> int:
        if n_code == HC_ACTION:
            try:
                data = ctypes.cast(
                    l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)
                ).contents
                vk = int(data.vkCode)
                flags = int(data.flags)
                injected = bool(flags & LLKHF_INJECTED)
                down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
                up = w_param in (WM_KEYUP, WM_SYSKEYUP)
                if self.focus_only and not injected and not self._foreground_is_ours():
                    return _user32.CallNextHookEx(None, n_code, w_param, l_param)
                if down:
                    repeat = vk in self._held
                    self._held.add(vk)
                else:
                    repeat = False
                    self._held.discard(vk)
                if not up and vk in (
                    VK_SHIFT,
                    VK_CONTROL,
                    VK_MENU,
                    VK_CAPITAL,
                ) and vk not in _OEM:
                    # Modifiers are tracked by state below but not queued as
                    # typing keys.
                    key = "shift" if vk == VK_SHIFT else (
                        "ctrl" if vk == VK_CONTROL else "alt"
                    )
                    # Update modifier state and let ChordTracker ignore it.
                    self._seq += 1
                    self.events.put(
                        KeyEvent(
                            self._seq,
                            time.perf_counter(),
                            down,
                            vk,
                            int(data.scanCode),
                            "",
                            key,
                            repeat=repeat,
                            shift=bool(_user32.GetAsyncKeyState(VK_SHIFT) & 0x8000),
                            ctrl=bool(_user32.GetAsyncKeyState(VK_CONTROL) & 0x8000),
                            alt=bool(_user32.GetAsyncKeyState(VK_MENU) & 0x8000),
                            injected=injected,
                            source="hook",
                        )
                    )
                    return _user32.CallNextHookEx(None, n_code, w_param, l_param)
                key = _key_for_vk(vk)
                self._seq += 1
                self.events.put(
                    KeyEvent(
                        self._seq,
                        time.perf_counter(),
                        down,
                        vk,
                        int(data.scanCode),
                        "",
                        key,
                        repeat=repeat,
                        shift=bool(_user32.GetAsyncKeyState(VK_SHIFT) & 0x8000),
                        ctrl=bool(_user32.GetAsyncKeyState(VK_CONTROL) & 0x8000),
                        alt=bool(_user32.GetAsyncKeyState(VK_MENU) & 0x8000),
                        injected=injected,
                        source="hook",
                    )
                )
                _ = up
            except Exception:
                pass
        return _user32.CallNextHookEx(None, n_code, w_param, l_param)
