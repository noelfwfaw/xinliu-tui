from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from xinliu_tui.config import (
    Config,
    load_config,
    load_saved_layout,
    load_saved_window,
    save_layout,
)


class ConfigTests(unittest.TestCase):
    def test_round_trip_escapes_windows_paths(self):
        with tempfile.TemporaryDirectory() as td:
            data = Path(td) / "data dir"
            cfg = Config(
                data_dir=str(data),
                dict_path=str(data / "dict.shp"),
                map_path=str(data / "map.txt"),
                auto_commit_lengths=[1, 3, 4],
            ).normalized()
            path = data / "config.toml"
            cfg.save(path)
            loaded = load_config(path)
            self.assertEqual(Path(loaded.data_dir), data)
            self.assertEqual(loaded.dict_path, str(data / "dict.shp"))
            self.assertEqual(loaded.auto_commit_lengths, [1, 3, 4])

    def test_invalid_file_falls_back(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad.toml"
            p.write_text("[typing\nchord_gap_ms = nope", encoding="utf-8")
            cfg = load_config(p)
            self.assertEqual(cfg.chord_gap_ms, 60)

    def test_layout_and_window_memory_round_trip(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "layout.json"
            cfg = Config().normalized()
            cfg.prompt_rows = 10
            cfg.input_rows = 12
            with patch("xinliu_tui.config.LAYOUT_FILE", p):
                save_layout(cfg, (140, 40))
                self.assertEqual(load_saved_window(), (140, 40))
                loaded = load_saved_layout(Config().normalized())
                self.assertEqual((loaded.prompt_rows, loaded.input_rows), (10, 12))
                # Saving panel rows alone must keep the remembered window.
                save_layout(cfg)
                self.assertEqual(load_saved_window(), (140, 40))


if __name__ == "__main__":
    unittest.main()
