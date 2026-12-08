from __future__ import annotations

import tempfile
import unittest

from xinliu_tui.config import Config
from xinliu_tui.progress import (
    get_progress,
    load_progress,
    progress_index,
    save_progress,
)


class ProgressTests(unittest.TestCase):
    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Config(data_dir=td).normalized()
            save_progress(
                cfg,
                "novel",
                index=3,
                offset=600,
                segment_chars=200,
                total=20,
                mode="segment",
                title="小说",
            )
            row = get_progress(cfg, "novel")
            self.assertEqual(row["index"], 3)
            self.assertEqual(row["segment_chars"], 200)
            self.assertEqual(load_progress(cfg)["novel"]["title"], "小说")

    def test_resume_same_size_and_remap_by_offset(self):
        segments = ["a" * 100, "b" * 100, "c" * 100]
        progress = {
            "index": 1,
            "offset": 100,
            "segment_chars": 100,
            "total": 3,
        }
        self.assertEqual(progress_index(progress, segments, 100), 1)
        # Different segmentation: the saved offset still points into the
        # fifth 50-character piece.
        smaller = ["x" * 50 for _ in range(6)]
        self.assertEqual(progress_index(progress, smaller, 50), 2)

    def test_finished_progress_restarts(self):
        segments = ["a", "b"]
        progress = {"index": 2, "total": 2, "segment_chars": 50}
        self.assertEqual(progress_index(progress, segments, 50), 0)


if __name__ == "__main__":
    unittest.main()
