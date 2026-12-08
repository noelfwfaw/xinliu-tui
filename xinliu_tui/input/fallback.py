"""Best-effort POSIX / non-console fallback.

A plain terminal stream has no key-up events, so true chord overlap cannot be
measured here.  We still emit a key-down/key-up pair for every character so
typing, timing and replay work; the UI clearly marks chord telemetry as
limited.  Windows is the supported platform for 并击 capture.
"""

from __future__ import annotations

import codecs
import os
import select
import shutil
import sys
import time

from ..events import KeyEvent, ResizeEvent, normalize_key
from .base import InputBackend, InputUnavailable

_SPECIAL = {
    "\x1b[A": "up",
    "\x1b[B": "down",
    "\x1b[C": "right",
    "\x1b[D": "left",
    "\x1b[H": "home",
    "\x1b[F": "end",
    "\x1b[2~": "insert",
    "\x1b[3~": "delete",
    "\x1b[5~": "pageup",
    "\x1b[6~": "pagedown",
}


class FallbackInput(InputBackend):
    synthetic = True

    def __init__(self) -> None:
        if not sys.stdin.isatty():
            raise InputUnavailable("stdin is not a TTY")
        self._fd = sys.stdin.fileno()
        self._old = None
        self._seq = 0
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._buf = ""
        self._size = self._measure()
        self._started = False

    def _measure(self) -> tuple[int, int]:
        s = shutil.get_terminal_size(fallback=(100, 30))
        return max(20, s.columns), max(8, s.lines)

    def __enter__(self):
        self.start()
        return self

    def start(self) -> None:
        if self._started:
            return
        import termios
        import tty

        self._old = termios.tcgetattr(self._fd)
        tty.setraw(self._fd)
        self._started = True

    def close(self) -> None:
        if self._started and self._old is not None:
            import termios

            termios.tcsetattr(self._fd, termios.TCSADRAIN, self._old)
        self._started = False

    def _events_for_text(self, text: str) -> list[KeyEvent]:
        out: list[KeyEvent] = []
        now = time.perf_counter()
        for i, ch in enumerate(text):
            if ch in ("\x00",):
                continue
            if ch == "\x7f" or ch == "\x08":
                key, ch2, vk = "backspace", "", 0x08
            elif ch in ("\r", "\n"):
                key, ch2, vk = "enter", "\r", 0x0D
            elif ch == "\t":
                key, ch2, vk = "tab", "", 0x09
            elif ch == "\x03":
                key, ch2, vk = "c", "c", 0x43
            elif ch == "\x1b":
                key, ch2, vk = "esc", "", 0x1B
            else:
                key, ch2, vk = normalize_key(0, ch), ch, 0
            t = now + i * 1e-4
            ctrl = ch == "\x03"
            self._seq += 1
            out.append(
                KeyEvent(
                    seq=self._seq,
                    t=t,
                    down=True,
                    vk=vk,
                    scan=0,
                    char=ch2,
                    key=key,
                    ctrl=ctrl,
                )
            )
            self._seq += 1
            out.append(
                KeyEvent(
                    seq=self._seq,
                    t=t + 0.0005,
                    down=False,
                    vk=vk,
                    scan=0,
                    char=ch2,
                    key=key,
                    ctrl=ctrl,
                )
            )
        return out

    def _decode_available(self) -> list[KeyEvent]:
        raw = os.read(self._fd, 4096)
        text = self._decoder.decode(raw)
        text = self._buf + text
        self._buf = ""
        out: list[KeyEvent] = []
        i = 0
        while i < len(text):
            if text[i] == "\x1b":
                # Give an escape sequence a chance to be complete.
                seq = text[i : i + 3]
                if seq in _SPECIAL:
                    key = _SPECIAL[seq]
                    now = time.perf_counter()
                    self._seq += 1
                    out.append(
                        KeyEvent(
                            seq=self._seq,
                            t=now,
                            down=True,
                            vk=0,
                            scan=0,
                            char="",
                            key=key,
                        )
                    )
                    self._seq += 1
                    out.append(
                        KeyEvent(
                            seq=self._seq,
                            t=now + 0.0005,
                            down=False,
                            vk=0,
                            scan=0,
                            char="",
                            key=key,
                        )
                    )
                    i += 3
                    continue
                if len(text) - i < 3 and not raw:
                    self._buf = text[i:]
                    break
            out.extend(self._events_for_text(text[i]))
            i += 1
        return out

    def poll(self, timeout: float = 0.0) -> list[KeyEvent | ResizeEvent]:
        if not self._started:
            self.start()
        events: list[KeyEvent | ResizeEvent] = []
        size = self._measure()
        if size != self._size:
            self._size = size
            events.append(ResizeEvent(time.perf_counter(), *size))
        try:
            ready, _, _ = select.select([self._fd], [], [], timeout)
        except (OSError, ValueError):
            ready = []
        if ready:
            try:
                events.extend(self._decode_available())
            except OSError:
                pass
        return events

    def size(self) -> tuple[int, int]:
        return self._size
