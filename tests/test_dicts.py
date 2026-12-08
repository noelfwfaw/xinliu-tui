from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from xinliu_tui.dicts import HintDict, code_hint


class HintDictTests(unittest.TestCase):
    def test_load_and_hint(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "dict.txt"
            p.write_text(
                "\ufeff一下\ty`\n我们\tUw\n一个\tUy\n一\tY\n",
                encoding="utf-8",
            )
            hd = HintDict.load(p)
            self.assertEqual(hd.words["一下"], "y`")
            self.assertEqual(hd.max_len, 2)
            self.assertEqual(hd.hint_at("一下", 0).code, "y`")
            self.assertEqual(hd.hint_at("一下", 1).word, "一下")
            self.assertEqual(hd.hint_at("我们", 0).code, "Uw")
            self.assertIsNone(hd.hint_at("天地", 0))
            self.assertEqual(code_hint("一下", 0, hd.words).code, "y`")

    def test_space_separated_and_comments(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "dict.txt"
            p.write_text("# comment\n一起 yq\n", encoding="utf-8")
            hd = HintDict.load(p)
            self.assertEqual(hd.words["一起"], "yq")


if __name__ == "__main__":
    unittest.main()
