from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque

from ..events import KeyEvent, MouseEvent, ResizeEvent


class InputUnavailable(RuntimeError):
    """Raised when no interactive console is available."""


class InputBackend(ABC):
    @abstractmethod
    def poll(self, timeout: float = 0.0) -> list[KeyEvent | ResizeEvent]:
        """Return events that arrived, waiting at most ``timeout`` seconds."""

    @abstractmethod
    def size(self) -> tuple[int, int]:
        """Return (columns, rows)."""

    def close(self) -> None:  # pragma: no cover - trivial default
        pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


class FakeInput(InputBackend):
    """Deterministic back end used by tests and ``--simulate``."""

    def __init__(self, size: tuple[int, int] = (120, 40)):
        self.events: deque[KeyEvent | ResizeEvent] = deque()
        self._size = size
        self.closed = False

    def feed(self, *events: KeyEvent | ResizeEvent) -> None:
        self.events.extend(events)

    def poll(self, timeout: float = 0.0) -> list[KeyEvent | ResizeEvent]:
        out: list[KeyEvent | ResizeEvent] = []
        while self.events:
            out.append(self.events.popleft())
        return out

    def size(self) -> tuple[int, int]:
        return self._size

    def set_size(self, columns: int, rows: int) -> None:
        self._size = (columns, rows)
        self.events.append(ResizeEvent(0.0, columns, rows))

    def close(self) -> None:
        self.closed = True
