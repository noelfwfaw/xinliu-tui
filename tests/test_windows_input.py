from __future__ import annotations

import sys
import unittest

from bingji_tui.events import KeyEvent

if sys.platform == "win32":
    from bingji_tui.input.windows import (
        KEY_EVENT_RECORD,
        SHIFT_PRESSED,
        WindowsConsoleInput,
    )


@unittest.skipUnless(sys.platform == "win32", "Windows console structures")
class WindowsConversionTests(unittest.TestCase):
    def make(self):
        w = WindowsConsoleInput.__new__(WindowsConsoleInput)
        w._held = set()
        w._seq = 0
        w._pending_high_surrogate = None
        return w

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


if __name__ == "__main__":
    unittest.main()
