from __future__ import annotations

from dataclasses import dataclass

from rich.style import Style
from rich.theme import Theme


@dataclass(frozen=True)
class Palette:
    name: str
    label: str
    accent: str
    accent2: str
    border: str
    dim: str
    correct: str
    wrong: str
    current: str
    chord: str
    warning: str
    ok: str
    title: str


PALETTES: dict[str, Palette] = {
    "classic": Palette(
        name="classic",
        label="经典黑",
        accent="bright_cyan",
        accent2="cyan",
        border="grey30",
        dim="grey58",
        correct="green3",
        wrong="red1",
        current="black on bright_cyan",
        chord="magenta",
        warning="yellow3",
        ok="green3",
        title="bold bright_cyan",
    ),
    "amber": Palette(
        name="amber",
        label="老虎橙",
        accent="orange1",
        accent2="yellow3",
        border="grey30",
        dim="grey58",
        correct="green3",
        wrong="red1",
        current="black on orange1",
        chord="bright_magenta",
        warning="yellow3",
        ok="green3",
        title="bold orange1",
    ),
    "green": Palette(
        name="green",
        label="希望绿",
        accent="green3",
        accent2="spring_green2",
        border="grey30",
        dim="grey58",
        correct="bright_green",
        wrong="red1",
        current="black on green3",
        chord="turquoise2",
        warning="yellow3",
        ok="green3",
        title="bold green3",
    ),
    "pink": Palette(
        name="pink",
        label="钞票粉",
        accent="hot_pink",
        accent2="pink1",
        border="grey30",
        dim="grey58",
        correct="green3",
        wrong="red1",
        current="black on hot_pink",
        chord="medium_purple1",
        warning="yellow3",
        ok="green3",
        title="bold hot_pink",
    ),
    "paper": Palette(
        name="paper",
        label="简约白",
        accent="blue",
        accent2="bright_blue",
        border="grey42",
        dim="grey46",
        correct="green4",
        wrong="red3",
        current="white on blue",
        chord="magenta",
        warning="dark_goldenrod",
        ok="green4",
        title="bold blue",
    ),
}


def get_palette(name: str) -> Palette:
    return PALETTES.get(name, PALETTES["classic"])


def rich_theme(p: Palette) -> Theme:
    if p.name == "paper":
        word_colors = (
            "blue",
            "magenta",
            "dark_goldenrod",
            "purple",
            "dark_red",
            "dark_green",
        )
    else:
        word_colors = (
            "bright_cyan",
            "magenta",
            "yellow",
            "bright_blue",
            "hot_pink",
            "medium_purple1",
        )
    styles = {
        "accent": Style(color=p.accent),
        "accent2": Style(color=p.accent2),
        "dim": Style(color=p.dim),
        "border": Style(color=p.border),
        "correct": Style(color=p.correct),
        "wrong": Style(color=p.wrong, bold=True),
        "current": Style.parse(p.current),
        "chord": Style(color=p.chord, bold=True),
        "warning": Style(color=p.warning),
        "ok": Style(color=p.ok),
        "title": Style.parse(p.title),
        "label": Style(color=p.dim),
        "value": Style(color=p.accent, bold=True),
        "button": Style(color="bright_white", bgcolor="grey23", bold=True),
        "button_accent": Style(color="black", bgcolor=p.accent, bold=True),
        "selected": Style(color="black", bgcolor=p.accent, bold=True),
    }
    for index, color in enumerate(word_colors):
        styles[f"word{index}"] = Style(color=color)
    return Theme(styles)
