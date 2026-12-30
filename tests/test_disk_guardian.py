import tempfile
import unittest
from pathlib import Path

from scripts.disk_guardian import directory_size, human_size, inspect_path


class DiskGuardianTests(unittest.TestCase):
    def test_human_size(self):
        self.assertEqual(human_size(0), "0.0 B")
        self.assertEqual(human_size(1024), "1.0 KB")

    def test_directory_size_counts_regular_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "a.txt").write_text("hello", encoding="utf-8")
            nested = root / "nested"
            nested.mkdir()
            (nested / "b.txt").write_bytes(b"1234567")
            size, count, unreadable = directory_size(root)
            self.assertEqual(size, 12)
            self.assertEqual(count, 2)
            self.assertEqual(unreadable, 0)

    def test_max_depth(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "top.txt").write_text("x", encoding="utf-8")
            child = root / "child"
            child.mkdir()
            (child / "nested.txt").write_text("nested", encoding="utf-8")
            size, count, _ = directory_size(root, max_depth=0)
            self.assertEqual(size, 1)
            self.assertEqual(count, 1)

    def test_missing_path(self):
        with tempfile.TemporaryDirectory() as temp:
            result = inspect_path("missing", Path(temp) / "not-here", 2)
            self.assertFalse(result["exists"])
            self.assertEqual(result["status"], "missing")


if __name__ == "__main__":
    unittest.main()
