import os
import tempfile
import unittest
from pathlib import Path

from scripts.guardian.audit import build_report
from scripts.guardian.fsops import measure_tree, snapshot_tree


class MeasureTreeTests(unittest.TestCase):
    def test_depth_truncation_is_explicitly_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "top.bin").write_bytes(b"123")
            nested = root / "a" / "b" / "c"
            nested.mkdir(parents=True)
            (nested / "deep.bin").write_bytes(b"123456789")

            shallow = measure_tree(root, max_depth=0)
            self.assertEqual(shallow.size_bytes, 3)
            self.assertEqual(shallow.files, 1)
            self.assertGreaterEqual(shallow.depth_limited_entries, 1)
            self.assertEqual(shallow.status, "partial")

            full = measure_tree(root)
            self.assertEqual(full.size_bytes, 12)
            self.assertEqual(full.files, 2)
            self.assertEqual(full.depth_limited_entries, 0)
            self.assertEqual(full.status, "ok")

    def test_symlinks_are_not_followed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            outside = root / "outside"
            outside.mkdir()
            (outside / "private.dat").write_bytes(b"x" * 100)
            scan_root = root / "scan"
            scan_root.mkdir()
            (scan_root / "real.dat").write_bytes(b"12345")
            (scan_root / "linked").symlink_to(outside, target_is_directory=True)
            scan_link = root / "scan-link"
            scan_link.symlink_to(scan_root, target_is_directory=True)

            stats = measure_tree(scan_root)
            self.assertEqual(stats.size_bytes, 5)
            self.assertEqual(stats.files, 1)
            self.assertEqual(stats.symlinks_skipped, 1)

            linked_root = measure_tree(scan_link)
            self.assertTrue(linked_root.exists)
            self.assertEqual(linked_root.status, "symlink_skipped")
            self.assertEqual(linked_root.size_bytes, 0)

            snapshot_before = snapshot_tree(scan_root)
            self.assertEqual(snapshot_before.files, 1)

    def test_hard_linked_files_are_counted_once(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            original = root / "a.bin"
            original.write_bytes(b"12345")
            os.link(original, root / "b.bin")
            stats = measure_tree(root)
            self.assertEqual(stats.files, 1)
            self.assertEqual(stats.size_bytes, 5)

    def test_large_files_and_direct_entries_are_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            alpha = root / "alpha"
            beta = root / "beta"
            alpha.mkdir()
            beta.mkdir()
            (alpha / "large.bin").write_bytes(b"a" * 200_000)
            (beta / "medium.bin").write_bytes(b"b" * 100_000)
            (root / "small.bin").write_bytes(b"c" * 50_000)

            stats = measure_tree(
                root,
                large_file_limit=2,
                min_file_size=0,
                direct_children_limit=3,
            )
            self.assertEqual(len(stats.large_files), 2)
            self.assertEqual(Path(stats.large_files[0]["path"]).name, "large.bin")
            self.assertEqual(Path(stats.large_files[1]["path"]).name, "medium.bin")
            self.assertEqual(len(stats.top_entries), 3)
            largest_entry = Path(stats.top_entries[0]["path"])
            self.assertEqual(largest_entry.name, "alpha")
            self.assertEqual(stats.top_entries[0]["kind"], "directory")


class ReportTests(unittest.TestCase):
    def test_custom_scan_includes_largest_entries_and_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            nested = root / "large-folder"
            nested.mkdir()
            big_file = nested / "big.bin"
            big_file.write_bytes(b"z" * (2 * 1024 * 1024))
            report = build_report(
                root,
                top=5,
                min_file_size=1024 * 1024,
            )
            self.assertEqual(report["findings"][0]["label"], "Custom scan")
            self.assertEqual(report["findings"][0]["risk"], "unknown")
            custom = report["custom_scan"]
            self.assertEqual(len(custom["large_files"]), 1)
            self.assertEqual(custom["large_files"][0]["path"], str(big_file))
            self.assertEqual(custom["largest_entries"][0]["path"], str(nested))
            self.assertIsNone(report["max_depth"])
            self.assertTrue(report["no_changes_made"])

    def test_default_scan_is_unbounded_and_classifies_known_caches(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            derived = home / "Library/Developer/Xcode/DerivedData/project"
            deep = derived / "a" / "b" / "c" / "d" / "e"
            deep.mkdir(parents=True)
            (deep / "artifact.o").write_bytes(b"x" * 1024)
            archives = home / "Library/Developer/Xcode/Archives"
            archives.mkdir(parents=True)
            (archives / "release.xcarchive").write_text("keep", encoding="utf-8")
            android = home / ".android"
            android.mkdir()
            (android / "adbkey").write_text("secret", encoding="utf-8")
            npm_cache = home / ".npm/_cacache"
            npm_cache.mkdir(parents=True)
            (npm_cache / "entry").write_bytes(b"y" * 2048)

            report = build_report(None, home=home)
            self.assertIsNone(report["max_depth"])
            findings = {item["label"]: item for item in report["findings"]}

            derived_result = findings["Xcode DerivedData"]
            self.assertGreaterEqual(derived_result["size_bytes"], 1024)
            self.assertGreaterEqual(derived_result["files"], 1)
            self.assertEqual(derived_result["recipe_id"], "xcode-derived-data")
            self.assertEqual(derived_result["disposition"], "cleanup_recipe")

            archives_result = findings["Xcode Archives"]
            self.assertEqual(archives_result["risk"], "high")
            self.assertEqual(archives_result["disposition"], "preserve")
            self.assertIsNone(archives_result["recipe_id"])

            android_result = findings["Android user data"]
            self.assertEqual(android_result["risk"], "high")
            self.assertEqual(android_result["disposition"], "preserve")

            npm_result = findings["npm cache"]
            self.assertEqual(npm_result["recipe_id"], "npm-cache-clean")
            self.assertEqual(npm_result["disposition"], "cleanup_recipe")

            # A symlinked candidate must not be traversed or classified as ok.
            outside = home / "outside"
            outside.mkdir()
            (outside / "unrelated").write_bytes(b"q" * 9999)
            pip_cache = home / "Library/Caches/pip"
            pip_cache.parent.mkdir(parents=True, exist_ok=True)
            pip_cache.symlink_to(outside, target_is_directory=True)
            second = build_report(None, home=home)
            pip_result = {item["label"]: item for item in second["findings"]}["pip cache"]
            self.assertEqual(pip_result["status"], "symlink_skipped")
            self.assertEqual(pip_result["size_bytes"], 0)


if __name__ == "__main__":
    unittest.main()
