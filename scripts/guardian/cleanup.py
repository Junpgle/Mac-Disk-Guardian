"""Fixed-recipe cleanup plans and guarded execution.

Planning and fingerprinting are read-only. Applying a plan is possible only
through a small allowlist of recipes, after an integrity and freshness check,
and never follows symlinks while deleting.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .audit import SCHEMA_VERSION, home_path
from .fsops import Snapshot, SnapshotError, snapshot_tree

COMMAND_TIMEOUT_SECONDS = 600
MAX_COMMAND_OUTPUT_CHARS = 8000
MAX_PLAN_FILE_BYTES = 5 * 1024 * 1024


class CleanupError(RuntimeError):
    """An expected cleanup safety or validation failure."""


@dataclass(frozen=True)
class RecipeSpec:
    id: str
    title: str
    owner: str
    risk: str
    strategy: str
    summary: str
    consequences: tuple[str, ...]
    recovery: str
    estimate_note: str
    root_rel: str | None = None
    target_rel: str | None = None
    command_names: tuple[str, ...] = ()
    command_args: tuple[str, ...] = ()
    env_overrides: tuple[tuple[str, str], ...] = ()
    protected_relpaths: tuple[str, ...] = ()


RECIPES: dict[str, RecipeSpec] = {
    "xcode-derived-data": RecipeSpec(
        id="xcode-derived-data",
        title="Xcode DerivedData",
        owner="Xcode",
        risk="low",
        strategy="remove_children",
        summary=(
            "Remove only the direct children of Xcode's DerivedData directory. "
            "This uses reviewed, in-process, no-follow deletion rather than rm."
        ),
        consequences=(
            "Xcode build outputs, indexes, and logs inside the selected DerivedData children are permanently removed.",
            "The next build regenerates them and may take longer. Project sources, Xcode Archives, and DeviceSupport are outside this target.",
        ),
        recovery=(
            "Removed build data is not moved to Trash. Xcode can rebuild it, but the next build may be slow."
        ),
        estimate_note=(
            "Sum of allocated bytes for removable direct children. APFS clones, shared blocks, snapshots, or purgeable space can change actual free space."
        ),
        root_rel="Library/Developer/Xcode/DerivedData",
        protected_relpaths=("Library/Developer/Xcode/DerivedData",),
    ),
    "npm-cache-clean": RecipeSpec(
        id="npm-cache-clean",
        title="npm content cache",
        owner="npm",
        risk="low",
        strategy="run_command",
        summary=(
            "Run npm's own cache clean with --force, pinned to the user's ~/.npm cache directory, and verify ~/.npm/_cacache."
        ),
        consequences=(
            "Removes npm content cache entries; future installs may be slower or require network access.",
            "Installed project files, npm logs, and _npx are not part of the measured target.",
        ),
        recovery=(
            "npm refetches packages on demand. Removed cache entries are not moved to Trash."
        ),
        estimate_note=(
            "Measures ~/.npm/_cacache only; npm may manage cache metadata outside that directory. Reported reclaim is measured from this target."
        ),
        target_rel=".npm/_cacache",
        command_names=("npm",),
        command_args=("cache", "clean", "--force", "--cache", "{cache_root}"),
        env_overrides=(("NPM_CONFIG_UPDATE_NOTIFIER", "false"),),
        protected_relpaths=(".npm",),
    ),
    "pip-cache-purge": RecipeSpec(
        id="pip-cache-purge",
        title="pip cache",
        owner="pip",
        risk="low",
        strategy="run_command",
        summary=(
            "Run pip's own cache purge with --cache-dir pinned to ~/Library/Caches/pip."
        ),
        consequences=(
            "Removes cached wheels and HTTP data; pip may re-download packages and builds may be slower.",
            "Installed Python packages and environments are not removed.",
        ),
        recovery=(
            "pip repopulates the cache when packages are downloaded again. Removed cache entries are not moved to Trash."
        ),
        estimate_note=(
            "Measures ~/Library/Caches/pip. The command is pinned to that cache directory."
        ),
        target_rel="Library/Caches/pip",
        command_names=("pip3", "pip"),
        command_args=("--cache-dir", "{target}", "cache", "purge"),
        env_overrides=(("PIP_DISABLE_PIP_VERSION_CHECK", "1"),),
        protected_relpaths=("Library/Caches/pip",),
    ),
    "homebrew-cleanup": RecipeSpec(
        id="homebrew-cleanup",
        title="Homebrew cleanup",
        owner="Homebrew",
        risk="medium",
        strategy="run_command",
        summary=(
            "Run the official brew cleanup --prune=all, pinned to the user's Homebrew cache, and measure that cache before and after."
        ),
        consequences=(
            "Removes cached Homebrew downloads; future installs may need to re-download packages.",
            "The official command can also remove outdated installed formula/cask versions outside the measured cache. Accept that broader effect before approving.",
        ),
        recovery=(
            "Removed downloads must be fetched again. Outdated installed versions removed by Homebrew are not moved to Trash and may not be recoverable."
        ),
        estimate_note=(
            "Measures ~/Library/Caches/Homebrew before and after. brew cleanup may also remove outdated installed versions outside this target, so other disk usage can change."
        ),
        target_rel="Library/Caches/Homebrew",
        command_names=("brew",),
        command_args=("cleanup", "--prune=all"),
        env_overrides=(
            ("HOMEBREW_CACHE", "{target}"),
            ("HOMEBREW_NO_AUTO_UPDATE", "1"),
            ("HOMEBREW_NO_ANALYTICS", "1"),
        ),
        protected_relpaths=("Library/Caches/Homebrew",),
    ),
}


def _now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def compute_plan_id(plan: dict[str, Any]) -> str:
    unsigned = {key: value for key, value in plan.items() if key != "plan_id"}
    return hashlib.sha256(_canonical(unsigned).encode("utf-8")).hexdigest()[:16]


def _comparable_plan(plan: dict[str, Any]) -> str:
    stable = {
        key: value
        for key, value in plan.items()
        if key not in {"plan_id", "created_at"}
    }
    return _canonical(stable)


def _safe_root(home: Path, relative: str, label: str) -> Path:
    target = home / relative
    try:
        st = os.lstat(target)
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise CleanupError(f"{label} not found: {target}") from exc
    except OSError as exc:
        raise CleanupError(f"cannot inspect {label} {target}: {exc}") from exc
    if stat.S_ISLNK(st.st_mode):
        raise CleanupError(f"refusing symlink {label}: {target}")
    if not stat.S_ISDIR(st.st_mode):
        raise CleanupError(f"{label} is not a directory: {target}")
    try:
        resolved = target.resolve(strict=True)
        home_resolved = home.resolve(strict=True)
        resolved.relative_to(home_resolved)
    except (OSError, ValueError) as exc:
        raise CleanupError(
            f"refusing {label} that does not resolve inside the user home: {target}"
        ) from exc
    return target


def resolve_executable(names: tuple[str, ...]) -> str:
    for name in names:
        found = shutil.which(name)
        if found is None:
            continue
        resolved = os.path.realpath(found)
        if os.path.isfile(resolved) and os.access(resolved, os.X_OK):
            return resolved
    raise CleanupError(
        "required cleanup tool not found in PATH: " + ", ".join(names)
    )


def _format_recipe_value(template: str, target: Path) -> str:
    return template.format(target=str(target), cache_root=str(target.parent))


def _target_record(path: Path, snap: Snapshot) -> dict[str, Any]:
    return {
        "path": str(path),
        "kind": "directory",
        "fingerprint": snap.fingerprint,
        "size_bytes": snap.size_bytes,
        "allocated_bytes": snap.allocated_bytes,
        "files": snap.files,
        "directories": snap.directories,
        "symlinks": snap.symlinks,
    }


def build_plan(recipe_id: str, home: Path | str | None = None) -> dict[str, Any]:
    """Create a read-only, fingerprinted cleanup plan for one fixed recipe."""
    spec = RECIPES.get(recipe_id)
    if spec is None:
        raise CleanupError(
            f"unknown recipe {recipe_id!r}; allowed: {', '.join(sorted(RECIPES))}"
        )
    home_dir = home_path(home)
    targets: list[dict[str, Any]] = []
    skipped_symlinks = 0
    skipped_special = 0
    command_info: dict[str, Any] | None = None

    if spec.strategy == "remove_children":
        assert spec.root_rel is not None
        root = _safe_root(home_dir, spec.root_rel, "cleanup root")
        try:
            names = sorted(os.listdir(root))
        except OSError as exc:
            raise CleanupError(f"cannot list cleanup root {root}: {exc}") from exc
        for name in names:
            child = root / name
            try:
                st = os.lstat(child)
            except OSError as exc:
                raise CleanupError(f"cannot inspect target {child}: {exc}") from exc
            if stat.S_ISLNK(st.st_mode):
                skipped_symlinks += 1
                continue
            if not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
                skipped_special += 1
                continue
            try:
                snap = snapshot_tree(child)
            except SnapshotError as exc:
                raise CleanupError(str(exc)) from exc
            targets.append(_target_record(child, snap))
        if not targets:
            raise CleanupError(f"nothing to clean under {root}")
        action: dict[str, Any] = {
            "type": "remove_children",
            "root": str(root),
            "target_count": len(targets),
        }
    elif spec.strategy == "run_command":
        assert spec.target_rel is not None
        target = _safe_root(home_dir, spec.target_rel, "cache target")
        executable = resolve_executable(spec.command_names)
        try:
            snap = snapshot_tree(target)
        except SnapshotError as exc:
            raise CleanupError(str(exc)) from exc
        targets.append(_target_record(target, snap))
        argv = [
            executable,
            *(
                _format_recipe_value(arg, target)
                for arg in spec.command_args
            ),
        ]
        env = {
            key: _format_recipe_value(value, target)
            for key, value in spec.env_overrides
        }
        command_info = {"argv": argv, "cwd": str(home_dir), "env": env}
        action = {"type": "run_command", **command_info}
    else:
        raise CleanupError(f"unsupported recipe strategy: {spec.strategy}")

    estimated = sum(item["allocated_bytes"] for item in targets)
    logical = sum(item["size_bytes"] for item in targets)
    protected_paths = [str(home_dir / rel) for rel in spec.protected_relpaths]
    plan: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "tool": "Mac Disk Guardian",
        "tool_version": __version__,
        "command": "plan",
        "mode": "cleanup-plan",
        "created_at": _now(),
        "no_changes_made": True,
        "recipe_id": spec.id,
        "title": spec.title,
        "risk": spec.risk,
        "owner": spec.owner,
        "summary": spec.summary,
        "targets": targets,
        "estimated_reclaimable_bytes": estimated,
        "logical_bytes": logical,
        "estimate_note": spec.estimate_note,
        "action": action,
        "command": command_info,
        "consequences": list(spec.consequences),
        "recovery": spec.recovery,
        "protected_paths": protected_paths,
        "plan_integrity": (
            "plan_id is a SHA-256 content digest for accidental-change detection, "
            "not a user signature. Apply regenerates the plan and rejects stale or edited plans."
        ),
        "approval_instruction": (
            "Show this exact plan to the user. Only after explicit approval for this "
            "plan_id, run apply with the saved plan file and matching --plan-id."
        ),
    }
    if skipped_symlinks or skipped_special:
        plan["skipped"] = {
            "symlinks": skipped_symlinks,
            "special_files": skipped_special,
        }
    plan["plan_id"] = compute_plan_id(plan)
    return plan


def load_plan_file(path: Path | str) -> dict[str, Any]:
    plan_path = Path(path).expanduser()
    try:
        st = plan_path.stat()
    except OSError as exc:
        raise CleanupError(f"cannot read plan file {plan_path}: {exc}") from exc
    if not stat.S_ISREG(st.st_mode):
        raise CleanupError(f"plan path is not a regular file: {plan_path}")
    if st.st_size > MAX_PLAN_FILE_BYTES:
        raise CleanupError(f"plan file is too large: {plan_path}")
    try:
        data = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CleanupError(f"cannot parse plan file {plan_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise CleanupError("plan file must contain a JSON object")
    return data


def plan_protected_paths(plan: dict[str, Any]) -> list[str]:
    paths = [str(item) for item in plan.get("protected_paths", [])]
    paths.extend(str(item["path"]) for item in plan.get("targets", []))
    action = plan.get("action", {})
    if action.get("type") == "remove_children" and action.get("root"):
        paths.append(str(action["root"]))
    return paths


def apply_plan(
    submitted_plan: dict[str, Any],
    approved_plan_id: str,
    home: Path | str | None = None,
) -> dict[str, Any]:
    """Verify and execute a saved plan after explicit user approval."""
    if not isinstance(submitted_plan, dict):
        raise CleanupError("plan must be a JSON object")
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        raise CleanupError("refusing to execute cleanup with root privileges")
    declared_id = submitted_plan.get("plan_id")
    if not isinstance(declared_id, str) or not declared_id:
        raise CleanupError("plan is missing plan_id")
    if submitted_plan.get("mode") != "cleanup-plan":
        raise CleanupError("not a cleanup plan")
    if submitted_plan.get("schema_version") != SCHEMA_VERSION:
        raise CleanupError("unsupported cleanup plan schema_version")
    recipe_id = submitted_plan.get("recipe_id")
    if not isinstance(recipe_id, str) or recipe_id not in RECIPES:
        raise CleanupError("plan recipe is not in the fixed allowlist")
    if compute_plan_id(submitted_plan) != declared_id:
        raise CleanupError("plan integrity check failed; no files were changed")
    if not isinstance(approved_plan_id, str) or approved_plan_id != declared_id:
        raise CleanupError("--plan-id does not match the plan; no files were changed")

    fresh = build_plan(recipe_id, home)
    if _comparable_plan(submitted_plan) != _comparable_plan(fresh):
        raise CleanupError(
            "cleanup plan is stale or targets changed since it was created; "
            "no files were changed. Generate and review a new plan."
        )

    strategy = RECIPES[recipe_id].strategy
    if strategy == "remove_children":
        return _execute_remove_children(fresh)
    if strategy == "run_command":
        return _execute_command(fresh, home_path(home))
    raise CleanupError(f"unsupported recipe strategy: {strategy}")


def _preflight_targets(plan: dict[str, Any]) -> None:
    for target in plan["targets"]:
        path = Path(target["path"])
        try:
            snap = snapshot_tree(path)
        except SnapshotError as exc:
            raise CleanupError(
                f"cannot verify target {path}: {exc}; no files were changed"
            ) from exc
        if snap.fingerprint != target["fingerprint"]:
            raise CleanupError(
                f"target changed after the plan was created: {path}; "
                "no files were changed. Generate a new plan."
            )


def _open_directory(path: Path, label: str) -> int:
    flags = os.O_RDONLY
    flags |= getattr(os, "O_DIRECTORY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_CLOEXEC", 0)
    try:
        return os.open(path, flags)
    except OSError as exc:
        raise CleanupError(f"cannot safely open {label} {path}: {exc}") from exc


def _remove_contents(directory_fd: int, expected_device: int) -> None:
    """Recursively remove entries through directory fds without following links."""
    for name in sorted(os.listdir(directory_fd)):
        st = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
        if stat.S_ISDIR(st.st_mode):
            if st.st_dev != expected_device:
                raise CleanupError(
                    f"refusing to cross filesystem boundary at {name!r}"
                )
            child_fd = _open_directory_fd(directory_fd, name)
            try:
                if os.fstat(child_fd).st_dev != expected_device:
                    raise CleanupError(
                        f"refusing to cross filesystem boundary at {name!r}"
                    )
                _remove_contents(child_fd, expected_device)
            finally:
                os.close(child_fd)
            os.rmdir(name, dir_fd=directory_fd)
        else:
            os.unlink(name, dir_fd=directory_fd)


def _open_directory_fd(parent_fd: int, name: str) -> int:
    flags = os.O_RDONLY
    flags |= getattr(os, "O_DIRECTORY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_CLOEXEC", 0)
    return os.open(name, flags, dir_fd=parent_fd)


def _remove_child(parent_fd: int, name: str, expected_device: int) -> None:
    st = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    if stat.S_ISDIR(st.st_mode):
        if st.st_dev != expected_device:
            raise CleanupError(
                f"refusing to cross filesystem boundary at target {name!r}"
            )
        child_fd = _open_directory_fd(parent_fd, name)
        try:
            if os.fstat(child_fd).st_dev != expected_device:
                raise CleanupError(
                    f"refusing to cross filesystem boundary at target {name!r}"
                )
            _remove_contents(child_fd, expected_device)
        finally:
            os.close(child_fd)
        os.rmdir(name, dir_fd=parent_fd)
    elif stat.S_ISREG(st.st_mode):
        os.unlink(name, dir_fd=parent_fd)
    else:
        raise CleanupError(f"refusing unsupported target type: {name!r}")


def _empty_result(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": "Mac Disk Guardian",
        "tool_version": __version__,
        "command": "apply",
        "mode": "cleanup-result",
        "generated_at": _now(),
        "recipe_id": plan["recipe_id"],
        "plan_id": plan["plan_id"],
        "status": "failed",
        "changed": False,
        "reclaimed_allocated_bytes": 0,
        "reclaimed_logical_bytes": 0,
        "removed_targets": [],
        "failed_targets": [],
        "command": None,
        "exit_code": None,
        "stdout": "",
        "stderr": "",
        "error": None,
        "note": (
            "Reclaimed amounts are observed target deltas, not a guarantee that "
            "filesystem free space increased by the same amount. APFS snapshots, "
            "clones, shared blocks, compression, or purgeable space may affect totals. "
            "Cleanup is generally irreversible and does not use Trash."
        ),
    }


def _execute_remove_children(plan: dict[str, Any]) -> dict[str, Any]:
    result = _empty_result(plan)
    targets = plan["targets"]
    root = Path(plan["action"]["root"])
    try:
        _preflight_targets(plan)
        parent_fd = _open_directory(root, "cleanup root")
    except CleanupError as exc:
        result["error"] = str(exc)
        return result
    try:
        expected_device = os.fstat(parent_fd).st_dev
        removed: list[dict[str, Any]] = []
        for target in targets:
            target_path = Path(target["path"])
            if target_path.parent != root or target_path.name in {"", ".", ".."}:
                raise CleanupError(
                    f"target is not a direct child of {root}: {target_path}"
                )
            try:
                current = snapshot_tree(target_path)
            except SnapshotError as exc:
                raise CleanupError(
                    f"target changed before removal: {target_path}; stopped safely"
                ) from exc
            if current.fingerprint != target["fingerprint"]:
                raise CleanupError(
                    f"target changed before removal: {target_path}; stopped safely"
                )
            _remove_child(parent_fd, target_path.name, expected_device)
            removed.append(target)
            result["removed_targets"].append(str(target_path))
        result["status"] = "completed"
    except (CleanupError, OSError) as exc:
        removed_count = len(result["removed_targets"])
        remaining = targets[removed_count:]
        result["failed_targets"] = [item["path"] for item in remaining]
        result["status"] = "partial" if result["removed_targets"] else "failed"
        result["error"] = str(exc)
    finally:
        os.close(parent_fd)

    removed_paths = set(result["removed_targets"])
    for target in targets:
        if target["path"] in removed_paths:
            result["reclaimed_allocated_bytes"] += target["allocated_bytes"]
            result["reclaimed_logical_bytes"] += target["size_bytes"]
    result["changed"] = bool(result["removed_targets"])
    return result


def _truncate(text: str | None) -> str:
    if not text:
        return ""
    if len(text) <= MAX_COMMAND_OUTPUT_CHARS:
        return text
    return text[:MAX_COMMAND_OUTPUT_CHARS] + "\n[output truncated]"


def _execute_command(plan: dict[str, Any], home: Path) -> dict[str, Any]:
    result = _empty_result(plan)
    target = plan["targets"][0]
    target_path = Path(target["path"])
    action = plan["action"]
    argv = list(action["argv"])
    result["command"] = argv
    try:
        before = snapshot_tree(target_path)
    except SnapshotError as exc:
        raise CleanupError(
            f"cannot verify target {target_path}: {exc}; no files were changed"
        ) from exc
    env = os.environ.copy()
    env.update(action.get("env", {}))
    env["HOME"] = str(home)
    exit_code: int | None = None
    stdout = ""
    stderr = ""
    error: str | None = None
    try:
        completed = subprocess.run(
            argv,
            cwd=action.get("cwd", str(home)),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            timeout=COMMAND_TIMEOUT_SECONDS,
            check=False,
            shell=False,
        )
        exit_code = completed.returncode
        stdout = completed.stdout
        stderr = completed.stderr
        if exit_code != 0:
            error = f"cleanup command exited with code {exit_code}"
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", errors="replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", errors="replace")
        error = f"cleanup command timed out after {COMMAND_TIMEOUT_SECONDS} seconds"
    except OSError as exc:
        error = f"could not run cleanup command: {exc}"

    after: Snapshot | None = None
    after_missing = False
    measurement_error: str | None = None
    try:
        after = snapshot_tree(target_path)
    except SnapshotError as exc:
        if not os.path.lexists(target_path):
            after_missing = True
        else:
            measurement_error = str(exc)
    result["exit_code"] = exit_code
    result["stdout"] = _truncate(stdout)
    result["stderr"] = _truncate(stderr)
    if measurement_error is not None:
        error = (
            f"{error}; " if error is not None else ""
        ) + f"cleanup ran but the target could not be measured: {measurement_error}"
    result["error"] = error
    if after_missing:
        result["changed"] = True
        result["reclaimed_allocated_bytes"] = before.allocated_bytes
        result["reclaimed_logical_bytes"] = before.size_bytes
    elif after is None:
        result["changed"] = True
    else:
        result["changed"] = after.fingerprint != before.fingerprint
        result["reclaimed_allocated_bytes"] = max(
            0, before.allocated_bytes - after.allocated_bytes
        )
        result["reclaimed_logical_bytes"] = max(
            0, before.size_bytes - after.size_bytes
        )
    result["status"] = "completed" if error is None else "failed"
    if error is None and not result["changed"]:
        result["note"] = (
            "The command exited successfully but the measured target fingerprint did not change. "
            "Nothing may have been eligible for cleanup. "
            + result["note"]
        )
    return result


def recipe_catalog(home: Path | str | None = None) -> list[dict[str, Any]]:
    home_dir = home_path(home)
    recipes: list[dict[str, Any]] = []
    for spec in RECIPES.values():
        relative = spec.root_rel if spec.strategy == "remove_children" else spec.target_rel
        assert relative is not None
        target_path = home_dir / relative
        available = True
        tool: str | None = None
        reason: str | None = None
        try:
            _safe_root(home_dir, relative, "recipe target")
        except CleanupError as exc:
            available = False
            reason = str(exc)
        if spec.strategy == "run_command":
            try:
                tool = resolve_executable(spec.command_names)
            except CleanupError as exc:
                available = False
                reason = str(exc) if reason is None else reason + "; " + str(exc)
        recipes.append(
            {
                "id": spec.id,
                "title": spec.title,
                "risk": spec.risk,
                "strategy": spec.strategy,
                "summary": spec.summary,
                "target_path": str(target_path),
                "tool": tool,
                "available": available,
                "unavailable_reason": reason,
                "consequences": list(spec.consequences),
                "recovery": spec.recovery,
                "estimate_note": spec.estimate_note,
            }
        )
    return recipes
