"""Launch XinLiu TUI in Windows Terminal at the remembered window size.

The desktop shortcut starts this small launcher (via pythonw.exe) instead of
running the TUI directly.  It reads ``~/.xinliu-tui/layout.json`` and asks
Windows Terminal to open a window with the saved columns/rows.  The TUI itself
updates that file whenever the user resizes the window or the panels.

If Windows Terminal is not available, it falls back to running the TUI in the
current/default console.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def _python_console() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        candidate = exe.with_name("python.exe")
        if candidate.is_file():
            return str(candidate)
    return str(exe)


def _saved_size(default: tuple[int, int] = (120, 36)) -> tuple[int, int]:
    home = Path(os.environ.get("XINLIU_HOME", Path.home() / ".xinliu-tui"))
    path = home / "layout.json"
    cols, rows = default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        cols = int(data.get("window_cols", cols))
        rows = int(data.get("window_rows", rows))
    except (OSError, ValueError, TypeError):
        pass
    return (
        max(40, min(400, cols)),
        max(16, min(200, rows)),
    )


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    root = Path(__file__).resolve().parent.parent
    python = _python_console()
    cols, rows = _saved_size()
    command = [python, "-X", "utf8", "-m", "xinliu_tui", *args]

    wt = shutil.which("wt.exe") or shutil.which("wt")
    if wt:
        try:
            subprocess.Popen(
                [
                    wt,
                    "-w",
                    "new",
                    "--size",
                    f"{cols},{rows}",
                    "-d",
                    str(root),
                    *command,
                ],
                cwd=str(root),
                close_fds=True,
            )
            return 0
        except OSError:
            pass

    subprocess.Popen(command, cwd=str(root), close_fds=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
