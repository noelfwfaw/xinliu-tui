from __future__ import annotations

import sys
import unittest

from xinliu_tui.events import KeyEvent

if sys.platform == "win32":
    from xinliu_tui.input.windows import (
        DOUBLE_CLICK,
        KEY_EVENT_RECORD,
        MOUSE_EVENT_RECORD,
        MOUSE_WHEELED,
        SHIFT_PRESSED,
        WindowsConsoleInput,
    )


@unittest.skipUnless(sys.platform == "win32", "Windows console structures")
class WindowsConversionTests(unittest.TestCase):
    def make(self):
        w = WindowsConsoleInput.__new__(WindowsConsoleInput)
        w._held = set()
        w._mouse_down = set()
        w._seq = 0
        w._pending_high_surrogate = None
        return w

    def mouse(self, x=10, y=5, buttons=0, flags=0, state=0):
        r = MOUSE_EVENT_RECORD()
        r.dwMousePosition.X = x
        r.dwMousePosition.Y = y
        r.dwButtonState = buttons
        r.dwEventFlags = flags
        r.dwControlKeyState = state
        return r

    def rec(self, vk, char, down=True, state=0):
        r = KEY_EVENT_RECORD()
        r.bKeyDown = 1 if down else 0
        r.wRepeatCount = 1
        r.wVirtualKeyCode = vk
        r.wVirtualScanCode = 0
        r.uChar = char
        r.dwControlKeyState = state
        return r

    def test_key_down_up(self):
        w = self.make()
        a = w._convert_key(self.rec(0x41, "a"), 1.0)
        self.assertIsInstance(a, KeyEvent)
        self.assertTrue(a.down)
        self.assertEqual(a.key, "a")
        up = w._convert_key(self.rec(0x41, "a", down=False), 1.1)
        self.assertFalse(up.down)
        self.assertNotIn(0x41, w._held)

    def test_shift_and_case(self):
        w = self.make()
        e = w._convert_key(self.rec(0x41, "A", state=SHIFT_PRESSED), 1.0)
        self.assertEqual(e.char, "A")
        self.assertEqual(e.key, "a")
        self.assertTrue(e.shift)

    def test_repeat_detection(self):
        w = self.make()
        first = w._convert_key(self.rec(0x41, "a"), 1.0)
        second = w._convert_key(self.rec(0x41, "a"), 1.01)
        self.assertFalse(first.repeat)
        self.assertTrue(second.repeat)

    def test_chinese_commit(self):
        w = self.make()
        e = w._convert_key(self.rec(0xE7, "并"), 1.0)
        self.assertEqual(e.char, "并")
        self.assertEqual(e.key, "并")
        self.assertTrue(e.injected)

    def test_surrogate_pair(self):
        w = self.make()
        high = "\ud83d"
        low = "\ude00"
        w._convert_key(self.rec(0xE7, high), 1.0)
        e = w._convert_key(self.rec(0xE7, low), 1.01)
        self.assertEqual(e.char, high + low)

    def test_mouse_click(self):
        w = self.make()
        down = w._convert_mouse(self.mouse(buttons=1), 1.0)
        self.assertEqual(len(down), 1)
        self.assertEqual(down[0].action, "down")
        self.assertEqual((down[0].x, down[0].y), (10, 5))
        up = w._convert_mouse(self.mouse(buttons=0), 1.1)
        self.assertEqual(up[0].action, "up")

    def test_mouse_wheel(self):
        w = self.make()
        ev = w._convert_mouse(self.mouse(buttons=120 << 16, flags=MOUSE_WHEELED), 1.0)
        self.assertEqual(ev[0].action, "wheel")
        self.assertGreater(ev[0].wheel, 0)
        ev = w._convert_mouse(self.mouse(buttons=(-120 & 0xFFFF) << 16, flags=MOUSE_WHEELED), 1.1)
        self.assertLess(ev[0].wheel, 0)

    def test_mouse_double(self):
        w = self.make()
        w._convert_mouse(self.mouse(buttons=1), 1.0)
        ev = w._convert_mouse(self.mouse(buttons=1, flags=DOUBLE_CLICK), 1.1)
        self.assertEqual(ev[0].action, "double")


if __name__ == "__main__":
    unittest.main()
