import contextlib
import io
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.guardian.cli import CliError, main, write_text_safely


class CliTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.home = Path(self._temp.name)
        self.derived = self.home / "Library/Developer/Xcode/DerivedData"
        self.derived.mkdir(parents=True)

    def _run(self, argv):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch.dict(os.environ, {"HOME": str(self.home)}):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_legacy_invocation_defaults_to_scan(self):
        child = self.derived / "Build-1"
        child.mkdir()
        (child / "output.o").write_bytes(b"x" * 100)
        code, stdout, stderr = self._run(["--json"])
        self.assertEqual(code, 0, stderr)
        report = json.loads(stdout)
        self.assertEqual(report["command"], "scan")
        self.assertEqual(report["schema_version"], 2)
        self.assertIsNone(report["max_depth"])
        self.assertTrue(report["no_changes_made"])

    def test_scan_output_refuses_to_touch_scanned_paths(self):
        important = self.derived / "important.txt"
        important.write_text("original", encoding="utf-8")
        report_path = self.derived / "report.json"
        code, stdout, stderr = self._run(
            [
                "scan",
                "--scan",
                str(self.derived),
                "--json",
                "--output",
                str(report_path),
                "--overwrite",
            ]
        )
        self.assertEqual(code, 1)
        self.assertIn("refusing to write inside", stderr)
        self.assertEqual(important.read_text(encoding="utf-8"), "original")
        self.assertFalse(report_path.exists())

    def test_existing_report_is_not_overwritten_without_opt_in(self):
        report_path = self.home / "report.json"
        report_path.write_text("existing", encoding="utf-8")
        code, stdout, stderr = self._run(
            ["scan", "--scan", str(self.derived), "--json", "--output", str(report_path)]
        )
        self.assertEqual(code, 1)
        self.assertIn("refusing to overwrite", stderr)
        self.assertEqual(report_path.read_text(encoding="utf-8"), "existing")

        code, stdout, stderr = self._run(
            [
                "scan",
                "--scan",
                str(self.derived),
                "--json",
                "--output",
                str(report_path),
                "--overwrite",
            ]
        )
        self.assertEqual(code, 0, stderr)
        self.assertEqual(json.loads(report_path.read_text(encoding="utf-8"))["command"], "scan")
        self.assertEqual(stat.S_IMODE(report_path.stat().st_mode), 0o600)

    def test_write_refuses_symlink_output(self):
        target = self.home / "target.txt"
        target.write_text("original", encoding="utf-8")
        link = self.home / "link.json"
        link.symlink_to(target)
        with self.assertRaises(CliError):
            write_text_safely(link, "overwrite", overwrite=True)
        self.assertEqual(target.read_text(encoding="utf-8"), "original")

    def test_plan_and_apply_cli_requires_matching_id(self):
        child = self.derived / "Build-1"
        child.mkdir()
        (child / "output.o").write_bytes(b"x" * 100)
        plan_path = self.home / "reports" / "cleanup-plan.json"

        code, stdout, stderr = self._run(
            [
                "plan",
                "--recipe",
                "xcode-derived-data",
                "--output",
                str(plan_path),
            ]
        )
        self.assertEqual(code, 0, stderr)
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        self.assertIn(plan["plan_id"], stdout)
        self.assertTrue(child.exists())
        self.assertEqual(stat.S_IMODE(plan_path.stat().st_mode), 0o600)

        code, stdout, stderr = self._run(
            [
                "apply",
                "--plan",
                str(plan_path),
                "--plan-id",
                "wrong-id",
            ]
        )
        self.assertEqual(code, 1)
        self.assertIn("does not match", stderr)
        self.assertTrue(child.exists())

        code, stdout, stderr = self._run(
            [
                "apply",
                "--plan",
                str(plan_path),
                "--plan-id",
                plan["plan_id"],
                "--json",
            ]
        )
        self.assertEqual(code, 0, stderr)
        result = json.loads(stdout)
        self.assertEqual(result["status"], "completed")
        self.assertFalse(child.exists())
        self.assertTrue(self.derived.exists())

    def test_plan_output_inside_cleanup_target_is_refused(self):
        child = self.derived / "Build-1"
        child.mkdir()
        (child / "output.o").write_bytes(b"x")
        plan_path = self.derived / "plan.json"
        code, stdout, stderr = self._run(
            [
                "plan",
                "--recipe",
                "xcode-derived-data",
                "--output",
                str(plan_path),
            ]
        )
        self.assertEqual(code, 1)
        self.assertIn("refusing to write inside", stderr)
        self.assertFalse(plan_path.exists())
        self.assertTrue(child.exists())

    def test_duplicates_cli_lists_groups_and_protects_scanned_roots(self):
        downloads = self.home / "Downloads"
        documents = self.home / "Documents"
        downloads.mkdir()
        documents.mkdir()
        (downloads / "a.bin").write_bytes(b"A" * 4096)
        (documents / "b.bin").write_bytes(b"A" * 4096)
        code, stdout, stderr = self._run(
            ["duplicates", "--min-size-mb", "0.001", "--json"]
        )
        self.assertEqual(code, 0, stderr)
        report = json.loads(stdout)
        self.assertEqual(report["command"], "duplicates")
        self.assertEqual(report["total_groups_found"], 1)
        self.assertEqual(report["groups"][0]["file_count"], 2)

        output = downloads / "duplicate-report.json"
        code, stdout, stderr = self._run(
            [
                "duplicates",
                "--min-size-mb",
                "0.001",
                "--json",
                "--output",
                str(output),
            ]
        )
        self.assertEqual(code, 1)
        self.assertIn("refusing to write inside", stderr)
        self.assertFalse(output.exists())

    def test_cloud_cli_lists_only_user_files_and_protects_cloud_root(self):
        cloud = self.home / "Library/CloudStorage/GoogleDrive-test"
        user_file = cloud / "我的云端硬盘/notes.txt"
        user_file.parent.mkdir(parents=True)
        user_file.write_text("local copy", encoding="utf-8")
        internal = cloud / ".tmp/cache.bin"
        internal.parent.mkdir(parents=True)
        internal.write_bytes(b"x" * 4096)

        code, stdout, stderr = self._run(["cloud", "--json"])
        self.assertEqual(code, 0, stderr)
        report = json.loads(stdout)
        self.assertEqual(report["command"], "cloud")
        self.assertEqual(report["providers"][0]["name"], "Google Drive")
        self.assertEqual(report["local_files_total"], 1)
        self.assertEqual(report["local_files"][0]["path"], str(user_file))

        output = cloud / "cloud-report.json"
        code, stdout, stderr = self._run(
            ["cloud", "--json", "--output", str(output)]
        )
        self.assertEqual(code, 1)
        self.assertIn("refusing to write inside", stderr)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
