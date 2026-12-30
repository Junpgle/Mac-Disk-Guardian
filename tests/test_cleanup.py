import copy
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.guardian.cleanup import (
    CleanupError,
    apply_plan,
    build_plan,
    compute_plan_id,
    recipe_catalog,
)
from scripts.guardian.fsops import snapshot_tree


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.home = Path(self._temp.name)
        self.root = self.home / "Library/Developer/Xcode/DerivedData"
        self.root.mkdir(parents=True)

    def _make_child(self, name: str, content: bytes = b"build") -> Path:
        child = self.root / name
        child.mkdir()
        (child / "artifact.o").write_bytes(content)
        (child / "nested").mkdir()
        (child / "nested" / "more.o").write_bytes(content + b"!")
        return child

    def test_plan_is_read_only_and_fingerprinted(self):
        alpha = self._make_child("Alpha-abc")
        beta = self._make_child("Beta-def")
        before_alpha = snapshot_tree(alpha)
        before_beta = snapshot_tree(beta)
        plan = build_plan("xcode-derived-data", home=self.home)
        after_alpha = snapshot_tree(alpha)
        after_beta = snapshot_tree(beta)

        self.assertEqual(before_alpha.fingerprint, after_alpha.fingerprint)
        self.assertEqual(before_beta.fingerprint, after_beta.fingerprint)
        self.assertTrue(plan["no_changes_made"])
        self.assertEqual(plan["action"]["type"], "remove_children")
        self.assertEqual(
            [Path(item["path"]).name for item in plan["targets"]],
            ["Alpha-abc", "Beta-def"],
        )
        self.assertEqual(plan["plan_id"], compute_plan_id(plan))
        self.assertGreater(plan["estimated_reclaimable_bytes"], 0)

    def test_apply_removes_only_planned_children_and_keeps_link_targets(self):
        alpha = self._make_child("Alpha-abc", b"x" * 100)
        beta = self._make_child("Beta-def", b"y" * 200)
        outside = self.home / "outside"
        outside.mkdir()
        (outside / "keep.txt").write_text("do not touch", encoding="utf-8")
        (alpha / "link-to-outside").symlink_to(outside, target_is_directory=True)
        (beta / "file-link").symlink_to(outside / "keep.txt")
        plan = build_plan("xcode-derived-data", home=self.home)
        result = apply_plan(plan, plan["plan_id"], home=self.home)

        self.assertEqual(result["status"], "completed")
        self.assertTrue(result["changed"])
        self.assertEqual(len(result["removed_targets"]), 2)
        self.assertFalse(alpha.exists())
        self.assertFalse(beta.exists())
        self.assertTrue(self.root.exists())
        self.assertEqual((outside / "keep.txt").read_text(encoding="utf-8"), "do not touch")
        self.assertEqual(result["reclaimed_logical_bytes"], 100 + 101 + 200 + 201)

    def test_wrong_plan_id_is_rejected_before_changes(self):
        alpha = self._make_child("Alpha-abc")
        plan = build_plan("xcode-derived-data", home=self.home)
        with self.assertRaises(CleanupError):
            apply_plan(plan, "0" * 16, home=self.home)
        self.assertTrue(alpha.exists())

    def test_edited_plan_is_rejected_even_with_recomputed_digest(self):
        alpha = self._make_child("Alpha-abc")
        plan = build_plan("xcode-derived-data", home=self.home)
        tampered = copy.deepcopy(plan)
        tampered["targets"].append(
            {
                "path": str(self.home / "victim"),
                "kind": "directory",
                "fingerprint": "sha256:tampered",
                "size_bytes": 1,
                "allocated_bytes": 1,
                "files": 1,
                "directories": 1,
                "symlinks": 0,
            }
        )
        tampered["plan_id"] = compute_plan_id(tampered)
        with self.assertRaises(CleanupError):
            apply_plan(tampered, tampered["plan_id"], home=self.home)
        self.assertTrue(alpha.exists())

    def test_tampered_plan_without_digest_update_is_rejected(self):
        alpha = self._make_child("Alpha-abc")
        plan = build_plan("xcode-derived-data", home=self.home)
        plan["estimated_reclaimable_bytes"] = 0
        with self.assertRaises(CleanupError):
            apply_plan(plan, plan["plan_id"], home=self.home)
        self.assertTrue(alpha.exists())

    def test_stale_plan_aborts_all_targets_when_one_changes(self):
        alpha = self._make_child("Alpha-abc")
        beta = self._make_child("Beta-def")
        plan = build_plan("xcode-derived-data", home=self.home)
        (beta / "changed.o").write_bytes(b"new build output")
        with self.assertRaises(CleanupError) as caught:
            apply_plan(plan, plan["plan_id"], home=self.home)
        self.assertIn("stale", str(caught.exception))
        self.assertTrue(alpha.exists())
        self.assertTrue(beta.exists())
        self.assertTrue((beta / "changed.o").exists())

    def test_symlink_cleanup_root_is_refused(self):
        outside = self.home / "outside"
        outside.mkdir()
        victim = outside / "victim"
        victim.mkdir()
        (victim / "data").write_text("safe", encoding="utf-8")
        self.root.rmdir()
        self.root.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(CleanupError):
            build_plan("xcode-derived-data", home=self.home)
        self.assertTrue((victim / "data").exists())

    def test_symlink_children_are_skipped_and_preserved(self):
        real_child = self._make_child("Real-build")
        outside = self.home / "outside"
        outside.mkdir()
        (outside / "keep").write_text("keep", encoding="utf-8")
        (self.root / "Linked-build").symlink_to(outside, target_is_directory=True)
        plan = build_plan("xcode-derived-data", home=self.home)
        self.assertEqual(plan["skipped"]["symlinks"], 1)
        self.assertEqual(
            [Path(item["path"]).name for item in plan["targets"]],
            ["Real-build"],
        )
        result = apply_plan(plan, plan["plan_id"], home=self.home)
        self.assertEqual(result["status"], "completed")
        self.assertFalse(real_child.exists())
        self.assertTrue((self.root / "Linked-build").is_symlink())
        self.assertEqual((outside / "keep").read_text(encoding="utf-8"), "keep")

    def test_root_privileged_apply_is_refused(self):
        alpha = self._make_child("Alpha-abc")
        plan = build_plan("xcode-derived-data", home=self.home)
        with patch("scripts.guardian.cleanup.os.geteuid", return_value=0):
            with self.assertRaises(CleanupError):
                apply_plan(plan, plan["plan_id"], home=self.home)
        self.assertTrue(alpha.exists())

    def _write_fake_tool(self, name: str, body: str) -> Path:
        bin_dir = self.home / "fake-bin"
        bin_dir.mkdir(exist_ok=True)
        tool = bin_dir / name
        tool.write_text("#!/usr/bin/env python3\n" + body, encoding="utf-8")
        tool.chmod(tool.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return tool

    def test_command_recipe_is_pinned_measured_and_logged(self):
        npm_root = self.home / ".npm"
        cache = npm_root / "_cacache"
        cache.mkdir(parents=True)
        (cache / "content").write_bytes(b"n" * 5000)
        logs = npm_root / "_logs"
        logs.mkdir()
        (logs / "keep.log").write_text("keep this log", encoding="utf-8")
        fake = self._write_fake_tool(
            "npm",
            "\n".join(
                [
                    "import json, os, pathlib, shutil, sys",
                    "home = pathlib.Path(os.environ['HOME'])",
                    "root = home / '.npm'",
                    "(home / 'invocation.json').write_text(json.dumps({",
                    "    'argv': sys.argv,",
                    "    'cwd': os.getcwd(),",
                    "    'home': os.environ['HOME'],",
                    "    'notifier': os.environ.get('NPM_CONFIG_UPDATE_NOTIFIER'),",
                    "}), encoding='utf-8')",
                    "cache = pathlib.Path(sys.argv[sys.argv.index('--cache') + 1])",
                    "assert cache == root",
                    "shutil.rmtree(cache / '_cacache')",
                    "print('fake npm clean complete')",
                ]
            ),
        )
        old_path = os.environ.get("PATH", "")
        with patch.dict(os.environ, {"PATH": f"{fake.parent}:{old_path}"}):
            plan = build_plan("npm-cache-clean", home=self.home)
            self.assertEqual(plan["action"]["argv"][0], os.path.realpath(fake))
            self.assertEqual(plan["action"]["argv"][1:], ["cache", "clean", "--force", "--cache", str(npm_root)])
            self.assertEqual(plan["action"]["cwd"], str(self.home))
            self.assertEqual(plan["action"]["env"]["NPM_CONFIG_UPDATE_NOTIFIER"], "false")
            result = apply_plan(plan, plan["plan_id"], home=self.home)
            invocation = json.loads((self.home / "invocation.json").read_text(encoding="utf-8"))

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["exit_code"], 0)
        self.assertTrue(result["changed"])
        self.assertIn("fake npm clean complete", result["stdout"])
        self.assertGreater(result["reclaimed_logical_bytes"], 0)
        self.assertFalse(cache.exists())
        self.assertTrue((logs / "keep.log").exists())
        self.assertEqual(Path(invocation["cwd"]).resolve(), self.home.resolve())
        self.assertEqual(Path(invocation["home"]).resolve(), self.home.resolve())
        self.assertEqual(invocation["notifier"], "false")
        self.assertEqual(invocation["argv"][1:], ["cache", "clean", "--force", "--cache", str(npm_root)])

    def test_failed_command_is_not_reported_as_success(self):
        pip_cache = self.home / "Library/Caches/pip"
        pip_cache.mkdir(parents=True)
        (pip_cache / "wheel").write_bytes(b"cache")
        fake = self._write_fake_tool("pip3", "import sys\nprint('simulated failure', file=sys.stderr)\nsys.exit(3)\n")
        old_path = os.environ.get("PATH", "")
        with patch.dict(os.environ, {"PATH": f"{fake.parent}:{old_path}"}):
            plan = build_plan("pip-cache-purge", home=self.home)
            result = apply_plan(plan, plan["plan_id"], home=self.home)
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["exit_code"], 3)
            self.assertFalse(result["changed"])
            self.assertIn("exited with code 3", result["error"])
            self.assertIn("simulated failure", result["stderr"])
            self.assertTrue((pip_cache / "wheel").exists())

    def test_missing_tool_fails_closed(self):
        pip_cache = self.home / "Library/Caches/pip"
        pip_cache.mkdir(parents=True)
        (pip_cache / "wheel").write_bytes(b"cache")
        with patch("scripts.guardian.cleanup.shutil.which", return_value=None):
            with self.assertRaises(CleanupError):
                build_plan("pip-cache-purge", home=self.home)

    def test_recipe_catalog_reports_fixed_recipes(self):
        recipes = {item["id"]: item for item in recipe_catalog(home=self.home)}
        self.assertEqual(
            set(recipes),
            {
                "xcode-derived-data",
                "npm-cache-clean",
                "pip-cache-purge",
                "homebrew-cleanup",
            },
        )
        self.assertTrue(recipes["xcode-derived-data"]["available"])
        self.assertFalse(recipes["npm-cache-clean"]["available"])


if __name__ == "__main__":
    unittest.main()
