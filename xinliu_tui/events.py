"""Low-level key event model shared by the input back ends and the TUI."""

from __future__ import annotations

from dataclasses import dataclass
import unicodedata

# Windows virtual-key codes we care about.  Keeping the table here means the
# rest of the program never needs to import ctypes.
VK: dict[int, str] = {
    0x08: "backspace",
    0x09: "tab",
    0x0D: "enter",
    0x10: "shift",
    0x11: "ctrl",
    0x12: "alt",
    0x13: "pause",
    0x14: "capslock",
    0x1B: "esc",
    0x20: "space",
    0x21: "pageup",
    0x22: "pagedown",
    0x23: "end",
    0x24: "home",
    0x25: "left",
    0x26: "up",
    0x27: "right",
    0x28: "down",
    0x2D: "insert",
    0x2E: "delete",
    0x5B: "win",
    0x5C: "win",
    0x5D: "menu",
    0x70: "f1",
    0x71: "f2",
    0x72: "f3",
    0x73: "f4",
    0x74: "f5",
    0x75: "f6",
    0x76: "f7",
    0x77: "f8",
    0x78: "f9",
    0x79: "f10",
    0x7A: "f11",
    0x7B: "f12",
    0x90: "numlock",
    0x91: "scrolllock",
    0xA0: "shift",
    0xA1: "shift",
    0xA2: "ctrl",
    0xA3: "ctrl",
    0xA4: "alt",
    0xA5: "alt",
}

MODIFIER_KEYS = {
    "shift",
    "ctrl",
    "alt",
    "win",
    "capslock",
    "numlock",
    "scrolllock",
    "menu",
}

# Physical key -> hand / finger.  Space is handled separately.
_LEFT = {
    "`": ("left", "pinky"),
    "1": ("left", "pinky"),
    "2": ("left", "ring"),
    "3": ("left", "middle"),
    "4": ("left", "index"),
    "5": ("left", "index"),
    "q": ("left", "pinky"),
    "w": ("left", "ring"),
    "e": ("left", "middle"),
    "r": ("left", "index"),
    "t": ("left", "index"),
    "a": ("left", "pinky"),
    "s": ("left", "ring"),
    "d": ("left", "middle"),
    "f": ("left", "index"),
    "g": ("left", "index"),
    "z": ("left", "pinky"),
    "x": ("left", "ring"),
    "c": ("left", "middle"),
    "v": ("left", "index"),
    "b": ("left", "index"),
}
_RIGHT = {
    "6": ("right", "index"),
    "7": ("right", "index"),
    "8": ("right", "middle"),
    "9": ("right", "ring"),
    "0": ("right", "pinky"),
    "y": ("right", "index"),
    "u": ("right", "index"),
    "i": ("right", "middle"),
    "o": ("right", "ring"),
    "p": ("right", "pinky"),
    "h": ("right", "index"),
    "j": ("right", "index"),
    "k": ("right", "middle"),
    "l": ("right", "ring"),
    ";": ("right", "pinky"),
    "n": ("right", "index"),
    "m": ("right", "index"),
    ",": ("right", "middle"),
    ".": ("right", "ring"),
    "/": ("right", "pinky"),
    "-": ("right", "pinky"),
    "=": ("right", "pinky"),
    "[": ("right", "pinky"),
    "]": ("right", "pinky"),
    "'": ("right", "pinky"),
    "\\": ("right", "pinky"),
}

HAND_FINGER: dict[str, tuple[str, str]] = {**_LEFT, **_RIGHT}
HAND_FINGER["space"] = ("thumb", "thumb")

LEFT_KEYS = frozenset(_LEFT)
RIGHT_KEYS = frozenset(_RIGHT)
SPACE_KEYS = frozenset({"space"})

# A canonical left-to-right order used when displaying a chord.
_DISPLAY_ORDER = "`12345qwertasdfgzxcvb 67890yuiophjkl;nm,./-=[]'\\"
_ORDER_INDEX = {ch: i for i, ch in enumerate(_DISPLAY_ORDER)}


def is_printable_char(ch: str) -> bool:
    if not ch:
        return False
    if len(ch) != 1:
        # A surrogate pair (astral character) arrives as two code units in
        # some console records; treat the combined string as printable.
        return not any(c in "\r\n\t\x00\x1b\x7f" for c in ch)
    if ch in ("\r", "\n", "\t", "\x00", "\x1b", "\x7f"):
        return False
    return not unicodedata.category(ch).startswith("C")


def normalize_key(vk: int, char: str) -> str:
    """Return the token used for chord maps, hand statistics and display."""
    if 0x41 <= vk <= 0x5A:  # A-Z
        return chr(vk).lower()
    if 0x30 <= vk <= 0x39:
        return chr(vk)
    if 0x60 <= vk <= 0x69:  # numpad 0-9
        return str(vk - 0x60)
    if vk in VK:
        return VK[vk]
    if char and is_printable_char(char):
        if len(char) == 1 and char.isascii() and char.isalpha():
            return char.lower()
        return char
    return f"vk{vk:02x}"


def key_hand(key: str) -> str:
    if key in SPACE_KEYS:
        return "thumb"
    return HAND_FINGER.get(key, ("other", "other"))[0]


def key_finger(key: str) -> str:
    return HAND_FINGER.get(key, ("other", "other"))[1]


FINGER_ID: dict[str, int] = {
    "pinky_l": 0,
    "ring_l": 1,
    "middle_l": 2,
    "index_l": 3,
    "thumb_l": 4,
    "thumb_r": 5,
    "index_r": 6,
    "middle_r": 7,
    "ring_r": 8,
    "pinky_r": 9,
}


def finger_id(key: str) -> int | None:
    hand, finger = key_hand_finger(key)
    if hand == "thumb":
        return 5
    if hand == "other":
        return None
    return FINGER_ID.get(f"{finger}_{hand[0]}")


def key_hand_finger(key: str) -> tuple[str, str]:
    return HAND_FINGER.get(key, ("other", "other"))


HYPER_KEY_NAMES = {
    "space": "Key.space",
    "backspace": "Key.backspace",
    "enter": "Key.enter",
    "shift": "Key.shift",
    "ctrl": "Key.ctrl_l",
    "alt": "Key.alt_l",
    "esc": "Key.esc",
    "tab": "Key.tab",
    "left": "Key.left",
    "right": "Key.right",
    "up": "Key.up",
    "down": "Key.down",
    "home": "Key.home",
    "end": "Key.end",
    "pageup": "Key.page_up",
    "pagedown": "Key.page_down",
    "insert": "Key.insert",
    "delete": "Key.delete",
}


def hyper_key_name(key: str) -> str:
    return HYPER_KEY_NAMES.get(key, key)


def chord_sort_key(key: str) -> tuple[int, str]:
    return (_ORDER_INDEX.get(key, 999), key)


def display_key(key: str) -> str:
    if key == "space":
        return "␣"
    if key == "enter":
        return "⏎"
    if key == "backspace":
        return "⌫"
    if key == "tab":
        return "⇥"
    if key == "esc":
        return "Esc"
    if len(key) == 1:
        return key
    return key


@dataclass(slots=True)
class KeyEvent:
    """One console key-down or key-up event.

    ``t`` is a monotonic timestamp in seconds.  The Windows console back end
    reads events as fast as it can, so events that the OS queued together are
    normally within a few milliseconds of each other; the raw event stream is
    still written to disk for an exact replay.
    """

    seq: int
    t: float
    down: bool
    vk: int
    scan: int
    char: str
    key: str
    repeat: bool = False
    shift: bool = False
    ctrl: bool = False
    alt: bool = False
    injected: bool = False
    stroke_id: int | None = None
    source: str = "console"

    @property
    def is_modifier(self) -> bool:
        return self.key in MODIFIER_KEYS

    @property
    def is_char(self) -> bool:
        return self.down and bool(self.char) and is_printable_char(self.char)

    def to_dict(self) -> dict:
        return {
            "seq": self.seq,
            "t": round(self.t, 6),
            "down": self.down,
            "vk": self.vk,
            "scan": self.scan,
            "char": self.char,
            "key": self.key,
            "repeat": self.repeat,
            "shift": self.shift,
            "ctrl": self.ctrl,
            "alt": self.alt,
            "injected": self.injected,
            "stroke_id": self.stroke_id,
            "source": self.source,
        }


@dataclass(slots=True)
class MouseEvent:
    """A mouse event from the console (0-based cell coordinates)."""

    t: float
    x: int
    y: int
    action: str  # down | up | double | wheel
    button: str = "left"  # left | right | middle | none
    wheel: int = 0
    shift: bool = False
    ctrl: bool = False
    alt: bool = False

    def to_dict(self) -> dict:
        return {
            "t": round(self.t, 6),
            "x": self.x,
            "y": self.y,
            "action": self.action,
            "button": self.button,
            "wheel": self.wheel,
            "shift": self.shift,
            "ctrl": self.ctrl,
            "alt": self.alt,
        }


@dataclass(slots=True)
class ResizeEvent:
    t: float
    width: int
    height: int
