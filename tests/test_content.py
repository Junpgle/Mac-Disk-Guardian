import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from scripts.guardian.content import (
    SF_DATALESS,
    is_dataless_stat,
    scan_cloud,
    scan_duplicates,
)


class DuplicateInventoryTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.home = Path(self._temp.name)

    def _write(self, relative: str, data: bytes) -> Path:
        path = self.home / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_exact_duplicates_across_directories_are_grouped(self):
        content = b"A" * 4096
        first = self._write("Downloads/report.pdf", content)
        second = self._write("Documents/archive/report-copy.pdf", content)
        self._write("Documents/archive/same-size-different.pdf", b"B" * 4096)
        self._write("Documents/archive/unique.pdf", b"C" * 2048)
        # These would be duplicates but are excluded by safety/scope rules.
        self._write("Downloads/.hidden-copy", content)
        self._write("Documents/project/build/generated-copy.bin", content)
        self._write("Documents/project/node_modules/dep-copy.bin", content)

        report = scan_duplicates(home=self.home, min_file_size=1024)
        self.assertTrue(report["no_changes_made"])
        self.assertEqual(report["total_groups_found"], 1)
        group = report["groups"][0]
        self.assertEqual(group["file_count"], 2)
        self.assertEqual(
            sorted(item["path"] for item in group["files"]),
            sorted([str(first), str(second)]),
        )
        self.assertEqual(group["size_bytes_each"], 4096)
        self.assertEqual(group["redundant_logical_bytes"], 4096)
        self.assertEqual(group["sha256"], hashlib.sha256(content).hexdigest())
        self.assertTrue(group["group_id"].startswith("dup-"))
        self.assertGreater(group["allocated_total_bytes"], 0)

    def test_hard_links_are_not_reported_as_separate_copies(self):
        original = self._write("Downloads/hardlink.bin", b"H" * 2048)
        linked = self.home / "Documents" / "hardlink-copy.bin"
        linked.parent.mkdir(parents=True)
        os.link(original, linked)
        report = scan_duplicates(home=self.home, min_file_size=1024)
        self.assertEqual(report["total_groups_found"], 0)
        self.assertGreaterEqual(report["stats"]["hardlinks_skipped"], 1)

    def test_group_limit_and_minimum_size(self):
        for index in range(3):
            self._write(
                f"Downloads/group-{index}.bin", bytes([65 + index]) * 2048
            )
            self._write(
                f"Documents/group-{index}-copy.bin", bytes([65 + index]) * 2048
            )
        report = scan_duplicates(
            home=self.home, min_file_size=1024, max_groups=1
        )
        self.assertEqual(report["total_groups_found"], 3)
        self.assertEqual(len(report["groups"]), 1)
        self.assertTrue(report["groups_truncated"])
        report = scan_duplicates(home=self.home, min_file_size=4096)
        self.assertEqual(report["total_groups_found"], 0)

    def test_dataless_flag_helper(self):
        self.assertTrue(is_dataless_stat(SimpleNamespace(st_flags=SF_DATALESS)))
        self.assertFalse(is_dataless_stat(SimpleNamespace(st_flags=0)))


class CloudInventoryTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.home = Path(self._temp.name)
        self.cloud = self.home / "Library/CloudStorage"

    def _write(self, relative: str, data: bytes) -> Path:
        path = self.home / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_cloud_inventory_counts_local_files_and_skips_internal_dirs(self):
        drive_a = self._write(
            "Library/CloudStorage/GoogleDrive-test/我的云端硬盘/a.bin",
            b"A" * 4096,
        )
        drive_b = self._write(
            "Library/CloudStorage/GoogleDrive-test/我的云端硬盘/docs/b.bin",
            b"B" * 2048,
        )
        nutstore = self._write(
            "Library/CloudStorage/坚果云-test/我的坚果云/notes.txt",
            b"N" * 1024,
        )
        self._write(
            "Library/CloudStorage/GoogleDrive-test/.tmp/hidden-cache.bin",
            b"X" * 100_000,
        )
        self._write(
            "Library/CloudStorage/GoogleDrive-test/我的云端硬盘/.DS_Store",
            b"D" * 100,
        )

        report = scan_cloud(home=self.home, top=10)
        self.assertTrue(report["no_changes_made"])
        providers = {item["name"]: item for item in report["providers"]}
        self.assertEqual(set(providers), {"Google Drive", "坚果云"})
        self.assertEqual(providers["Google Drive"]["local_files"], 2)
        self.assertEqual(providers["坚果云"]["local_files"], 1)
        self.assertEqual(report["local_files_total"], 3)
        paths = {item["path"] for item in report["local_files"]}
        self.assertEqual(paths, {str(drive_a), str(drive_b), str(nutstore)})
        self.assertNotIn(".tmp", " ".join(paths))
        self.assertFalse(report["local_files_truncated"])
        self.assertTrue(report["local_groups"])

        limited = scan_cloud(home=self.home, top=1)
        self.assertEqual(len(limited["local_files"]), 1)
        self.assertTrue(limited["local_files_truncated"])

        all_files = scan_cloud(home=self.home, top=0)
        self.assertEqual(len(all_files["local_files"]), 3)
        self.assertFalse(all_files["local_files_truncated"])


if __name__ == "__main__":
    unittest.main()
