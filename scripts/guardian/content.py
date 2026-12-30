"""Read-only exact-duplicate and cloud-materialization inventories.

Duplicate detection reads eligible file contents locally to compute SHA-256
only for size collisions. Cloud placeholders are identified by macOS file
flags and are never opened for hashing. Nothing in this module deletes or
modifies files, uploads data, or changes cloud availability.
"""

from __future__ import annotations

import hashlib
import os
import stat
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import __version__
from .audit import SCHEMA_VERSION, home_path

SF_DATALESS = 0x40000000
CLOUD_INTERNAL_DIRS = {
    ".tmp",
    ".Trash",
    ".Encrypted",
    ".shortcut-targets-by-id",
}
GENERATED_DIRS = {
    "node_modules",
    "build",
    "dist",
    "out",
    "target",
    "DerivedData",
    "JianyingPro",
    "__pycache__",
    "venv",
    ".venv",
    "Caches",
}
GENERATED_DIR_SUFFIXES = (
    ".app",
    ".framework",
    ".bundle",
    ".photoslibrary",
    ".musiclibrary",
    ".pvm",
    ".fcpbundle",
    ".xcarchive",
    ".xcodeproj",
    ".xcworkspace",
)
DEFAULT_DUPLICATE_ROOTS = (
    "Downloads",
    "Desktop",
    "Documents",
    "Pictures",
    "Music",
    "Movies",
    "StudioProjects",
    "PycharmProjects",
    "WebstormProjects",
    "CLionProjects",
    "develop",
    "Library/Parallels/Downloads",
    "Library/CloudStorage",
)


class ContentError(RuntimeError):
    """An expected duplicate/cloud inventory validation failure."""


def _now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _iso_timestamp(value: float) -> str:
    return (
        datetime.fromtimestamp(value, timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def is_dataless_stat(st: os.stat_result) -> bool:
    """Whether macOS reports the file as a dataless cloud placeholder."""
    return bool(getattr(st, "st_flags", 0) & SF_DATALESS)


def cloud_provider_for(path: Path, home: Path) -> str | None:
    cloud_root = home / "Library/CloudStorage"
    try:
        relative = path.relative_to(cloud_root)
    except ValueError:
        return None
    if not relative.parts:
        return None
    name = relative.parts[0]
    if name.startswith("GoogleDrive-"):
        return "Google Drive"
    if name.startswith("坚果云-"):
        return "坚果云"
    return name


def _skip_generated_directory(name: str) -> bool:
    if name in GENERATED_DIRS:
        return True
    return name.endswith(GENERATED_DIR_SUFFIXES)


def _walk_regular_files(
    root: Path,
    stats: dict[str, int],
    *,
    skip_generated: bool,
) -> Iterable[tuple[Path, os.stat_result]]:
    """Yield non-hidden regular files without following symlinks.

    Cloud provider internals begin with a dot and are therefore skipped.
    Hidden files and directories are excluded by default.
    """

    def on_error(_error: OSError) -> None:
        stats["unreadable"] += 1

    for dirpath, dirnames, filenames in os.walk(
        root, topdown=True, onerror=on_error, followlinks=False
    ):
        filtered: list[str] = []
        for name in sorted(dirnames):
            if name.startswith("."):
                continue
            if skip_generated and _skip_generated_directory(name):
                continue
            filtered.append(name)
        dirnames[:] = filtered
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            path = Path(dirpath) / name
            try:
                st = os.lstat(path)
            except OSError:
                stats["unreadable"] += 1
                continue
            if stat.S_ISREG(st.st_mode):
                yield path, st


def _hash_file(path: Path) -> tuple[str | None, str | None]:
    """Return (sha256, skip_reason); never opens files for writing."""
    try:
        before = os.lstat(path)
    except OSError:
        return None, "unreadable"
    if stat.S_ISLNK(before.st_mode):
        return None, "symlink"
    if is_dataless_stat(before):
        return None, "dataless"
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        return None, "unreadable"
    try:
        current = os.fstat(fd)
        if not stat.S_ISREG(current.st_mode):
            return None, "not_regular"
        if is_dataless_stat(current):
            return None, "dataless"
        digest = hashlib.sha256()
        while True:
            chunk = os.read(fd, 1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
        return digest.hexdigest(), None
    except OSError:
        return None, "unreadable"
    finally:
        os.close(fd)


def _normalized_roots(
    roots: Iterable[str | Path] | None,
    home: Path,
) -> list[Path]:
    if roots is None:
        raw_roots = [home / relative for relative in DEFAULT_DUPLICATE_ROOTS]
    else:
        raw_roots = [
            Path(os.path.abspath(os.path.expanduser(str(root)))) for root in roots
        ]
    normalized: list[Path] = []
    seen: set[str] = set()
    for root in raw_roots:
        key = str(root)
        if key not in seen:
            seen.add(key)
            normalized.append(root)
    return normalized


def scan_duplicates(
    *,
    home: Path | str | None = None,
    roots: Iterable[str | Path] | None = None,
    min_file_size: int = 10 * 1024 * 1024,
    max_groups: int = 50,
) -> dict[str, Any]:
    """Find exact duplicate files across the selected user-content roots."""
    if min_file_size < 0:
        raise ContentError("min_file_size must be zero or greater")
    if max_groups < 0:
        raise ContentError("max_groups must be zero or greater")
    home_dir = home_path(home)
    root_paths = _normalized_roots(roots, home_dir)
    stats = {
        "files_seen": 0,
        "files_considered": 0,
        "files_below_min_size": 0,
        "dataless_skipped": 0,
        "hardlinks_skipped": 0,
        "unreadable": 0,
        "hash_skipped": 0,
    }
    roots_missing: list[str] = []
    roots_skipped: list[str] = []
    by_size: dict[int, list[dict[str, Any]]] = defaultdict(list)
    seen_inodes: set[tuple[int, int]] = set()

    for root in root_paths:
        if not os.path.lexists(root):
            roots_missing.append(str(root))
            continue
        if root.is_symlink():
            roots_skipped.append(str(root))
            continue
        if not root.is_dir():
            roots_skipped.append(str(root))
            continue
        for path, st in _walk_regular_files(root, stats, skip_generated=True):
            stats["files_seen"] += 1
            if is_dataless_stat(st):
                stats["dataless_skipped"] += 1
                continue
            if st.st_size < min_file_size:
                stats["files_below_min_size"] += 1
                continue
            if st.st_nlink > 1:
                inode_key = (st.st_dev, st.st_ino)
                if inode_key in seen_inodes:
                    stats["hardlinks_skipped"] += 1
                    continue
                seen_inodes.add(inode_key)
            stats["files_considered"] += 1
            by_size[st.st_size].append(
                {
                    "path": str(path),
                    "allocated_bytes": getattr(st, "st_blocks", 0) * 512,
                    "size_bytes": st.st_size,
                    "modified_at": _iso_timestamp(st.st_mtime),
                }
            )

    all_groups: list[dict[str, Any]] = []
    bytes_hashed = 0
    for size, entries in by_size.items():
        if len(entries) < 2:
            continue
        by_digest: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for entry in entries:
            digest, reason = _hash_file(entry["path"])
            if digest is None:
                if reason == "dataless":
                    stats["dataless_skipped"] += 1
                else:
                    stats["hash_skipped"] += 1
                continue
            bytes_hashed += size
            by_digest[digest].append(entry)
        for digest, matches in by_digest.items():
            if len(matches) < 2:
                continue
            for item in matches:
                item["cloud_provider"] = cloud_provider_for(
                    Path(item["path"]), home_dir
                )
            allocated_total = sum(item["allocated_bytes"] for item in matches)
            redundant = size * (len(matches) - 1)
            group_hash = hashlib.sha256(
                f"{size}:{digest}".encode("ascii")
            ).hexdigest()[:10]
            all_groups.append(
                {
                    "group_id": f"dup-{group_hash}",
                    "sha256": digest,
                    "file_count": len(matches),
                    "size_bytes_each": size,
                    "total_logical_bytes": size * len(matches),
                    "redundant_logical_bytes": redundant,
                    "allocated_total_bytes": allocated_total,
                    "files": sorted(
                        matches, key=lambda item: str(item["path"])
                    ),
                }
            )

    all_groups.sort(
        key=lambda group: (
            group["redundant_logical_bytes"],
            group["size_bytes_each"],
            group["group_id"],
        ),
        reverse=True,
    )
    total_groups_found = len(all_groups)
    shown_groups = all_groups[:max_groups] if max_groups > 0 else all_groups
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": "Mac Disk Guardian",
        "tool_version": __version__,
        "command": "duplicates",
        "mode": "read-only",
        "generated_at": _now(),
        "no_changes_made": True,
        "roots": [str(root) for root in root_paths],
        "roots_missing": roots_missing,
        "roots_skipped": roots_skipped,
        "min_file_size_bytes": min_file_size,
        "max_groups": max_groups,
        "stats": {
            **stats,
            "bytes_hashed": bytes_hashed,
        },
        "total_groups_found": total_groups_found,
        "groups_truncated": total_groups_found > len(shown_groups),
        "groups": shown_groups,
        "notes": [
            "Only files at least min_file_size_bytes are considered.",
            "Files are matched by size and then full local SHA-256; hidden files, hidden directories, generated build/dependency/VCS directories, and bundles are skipped.",
            "Hard-linked paths sharing an inode are treated as one file; symlinks are never followed.",
            "Cloud placeholders marked dataless by macOS are skipped and never opened; no file contents or paths are uploaded.",
            "No files were changed. Choosing a copy to delete and validating a cleanup action are separate steps; duplicate removal is not implemented here.",
        ],
    }


def _cloud_group_key(provider: str, relative_parts: tuple[str, ...]) -> str:
    parts = list(relative_parts)
    if provider == "Google Drive":
        if parts[:2] == ["其他计算机", "我的笔记本电脑"]:
            parts = parts[2:]
        elif parts[:1] == ["我的云端硬盘"]:
            parts = parts[1:]
    elif provider == "坚果云":
        if parts[:1] == ["我的坚果云"]:
            parts = parts[1:]
    return "/".join(parts[:3]) if parts else "(根目录)"


def scan_cloud(
    *,
    home: Path | str | None = None,
    top: int = 50,
) -> dict[str, Any]:
    """Inventory locally materialized versus dataless provider files.

    This is metadata-only. Hidden provider internals such as .tmp, .Trash,
    .Encrypted, and .shortcut-targets-by-id are skipped. No cloud files are
    opened, downloaded, evicted, or modified.
    """
    if top < 0:
        raise ContentError("top must be zero or greater")
    home_dir = home_path(home)
    cloud_root = home_dir / "Library/CloudStorage"
    providers: list[dict[str, Any]] = []
    local_files: list[dict[str, Any]] = []
    group_totals: dict[tuple[str, str], dict[str, int]] = {}

    if cloud_root.exists() and cloud_root.is_dir() and not cloud_root.is_symlink():
        provider_roots = sorted(
            child
            for child in cloud_root.iterdir()
            if child.is_dir()
            and not child.is_symlink()
            and not child.name.startswith(".")
        )
    else:
        provider_roots = []

    for provider_root in provider_roots:
        provider = (
            "Google Drive"
            if provider_root.name.startswith("GoogleDrive-")
            else "坚果云"
            if provider_root.name.startswith("坚果云-")
            else provider_root.name
        )
        walk_stats = {"unreadable": 0}
        local_count = 0
        dataless_count = 0
        local_allocated = 0
        local_logical = 0
        dataless_logical = 0
        for path, st in _walk_regular_files(
            provider_root, walk_stats, skip_generated=False
        ):
            if is_dataless_stat(st):
                dataless_count += 1
                dataless_logical += st.st_size
                continue
            allocated = getattr(st, "st_blocks", 0) * 512
            local_count += 1
            local_allocated += allocated
            local_logical += st.st_size
            relative = path.relative_to(provider_root)
            group = _cloud_group_key(provider, relative.parts[:-1])
            record = {
                "path": str(path),
                "provider": provider,
                "group": group,
                "allocated_bytes": allocated,
                "size_bytes": st.st_size,
                "modified_at": _iso_timestamp(st.st_mtime),
            }
            local_files.append(record)
            totals = group_totals.setdefault(
                (provider, group),
                {"local_files": 0, "local_allocated_bytes": 0, "local_logical_bytes": 0},
            )
            totals["local_files"] += 1
            totals["local_allocated_bytes"] += allocated
            totals["local_logical_bytes"] += st.st_size
        providers.append(
            {
                "name": provider,
                "root": str(provider_root),
                "files_total": local_count + dataless_count,
                "local_files": local_count,
                "dataless_files": dataless_count,
                "local_allocated_bytes": local_allocated,
                "local_logical_bytes": local_logical,
                "dataless_logical_bytes": dataless_logical,
                "unreadable_entries": walk_stats["unreadable"],
            }
        )

    local_files.sort(
        key=lambda item: (
            -item["allocated_bytes"],
            -item["size_bytes"],
            item["path"],
        )
    )
    local_file_count = len(local_files)
    included_files = local_files[:top] if top > 0 else local_files
    local_groups = [
        {
            "provider": provider,
            "group": group,
            **totals,
        }
        for (provider, group), totals in group_totals.items()
    ]
    local_groups.sort(
        key=lambda item: (
            -item["local_allocated_bytes"],
            -item["local_files"],
            item["provider"],
            item["group"],
        )
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": "Mac Disk Guardian",
        "tool_version": __version__,
        "command": "cloud",
        "mode": "read-only",
        "generated_at": _now(),
        "no_changes_made": True,
        "cloud_root": str(cloud_root),
        "providers": providers,
        "local_files_total": local_file_count,
        "local_files_truncated": local_file_count > len(included_files),
        "local_files": included_files,
        "local_groups": local_groups,
        "notes": [
            "macOS SF_DATALESS (0x40000000) marks online-only placeholders. Placeholders are counted but never opened, hashed, or downloaded.",
            "Only locally materialized files contribute to local_allocated_bytes; dataless_logical_bytes describes cloud-side placeholder lengths, not local usage.",
            "Hidden provider internals and hidden files are skipped.",
            "To stop keeping a file offline, use the provider's own 'Remove download' / '释放本地空间' control after verifying the cloud copy. Do not delete or move this CloudStorage path as a substitute, because provider sync may propagate the deletion.",
            "No files were changed. No availability or sync setting was modified.",
        ],
    }
