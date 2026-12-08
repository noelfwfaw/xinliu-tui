from __future__ import annotations

import unittest

from xinliu_tui.events import VK, normalize_key


class EventKeyTests(unittest.TestCase):
    def test_function_keys_have_names(self):
        for index, code in enumerate(range(0x70, 0x7C), start=1):
            self.assertEqual(VK[code], f"f{index}")
            self.assertEqual(normalize_key(code, ""), f"f{index}")

    def test_arrows_have_names(self):
        self.assertEqual(normalize_key(0x25, ""), "left")
        self.assertEqual(normalize_key(0x26, ""), "up")
        self.assertEqual(normalize_key(0x27, ""), "right")
        self.assertEqual(normalize_key(0x28, ""), "down")


if __name__ == "__main__":
    unittest.main()
