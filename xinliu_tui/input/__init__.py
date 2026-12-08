"""Console input back ends.

The Windows back end uses ``ReadConsoleInputW`` so the app receives both key
down *and* key up records.  That is what makes real 并击 (chord) timing
possible: two keys held at the same moment are observed as overlapping holds,
not merely as two characters that happen to be close in the input stream.
"""

from __future__ import annotations

from .base import InputBackend, InputUnavailable

__all__ = ["InputBackend", "InputUnavailable", "open_input"]

def open_input(prefer_windows: bool = True) -> InputBackend:
    import sys

    if sys.platform == "win32" and prefer_windows:
        from .windows import WindowsConsoleInput

        return WindowsConsoleInput()
    from .fallback import FallbackInput

    return FallbackInput()
