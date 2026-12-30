"""Read-only filesystem measurement and metadata fingerprinting.

Nothing in this module opens scanned files for writing. Regular file contents
and symlink targets outside the scanned tree are never read.
"""

from __future__ import annotations

import hashlib
import heapq
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class SnapshotError(RuntimeError):
    """Raised when a cleanup target cannot be safely fingerprinted."""


def allocated_bytes(st: os.stat_result) -> int:
    """Return allocated bytes when the platform exposes st_blocks."""
    blocks = getattr(st, "st_blocks", None)
    if blocks is None:
        return st.st_size
    return blocks * 512


@dataclass
class TreeStats:
    path: str
    exists: bool = False
    kind: str = "missing"
    status: str = "missing"
    size_bytes: int = 0
    allocated_bytes: int = 0
    files: int = 0
    directories: int = 0
    symlinks_skipped: int = 0
    special_skipped: int = 0
    unreadable_entries: int = 0
    depth_limited_entries: int = 0
    large_files: list[dict[str, Any]] = field(default_factory=list)
    top_entries: list[dict[str, Any]] = field(default_factory=list)


def measure_tree(
    path: Path,
    *,
    max_depth: int | None = None,
    large_file_limit: int = 0,
    min_file_size: int = 0,
    direct_children_limit: int = 0,
) -> TreeStats:
    """Measure a path without following symlinks.

    ``max_depth=None`` traverses every reachable directory. ``size_bytes`` is
    logical file size; ``allocated_bytes`` uses filesystem allocation blocks.
    Hard-linked regular files are counted once per inode.
    """
    result = TreeStats(path=str(path))
    try:
        root_stat = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return result
    except OSError:
        result.exists = True
        result.kind = "unknown"
        result.status = "unreadable"
        result.unreadable_entries = 1
        return result

    result.exists = True
    mode = root_stat.st_mode
    if stat.S_ISLNK(mode):
        result.kind = "symlink"
        result.status = "symlink_skipped"
        return result

    if stat.S_ISREG(mode):
        result.kind = "file"
        result.size_bytes = root_stat.st_size
        result.allocated_bytes = allocated_bytes(root_stat)
        result.files = 1
        result.status = "ok"
        if large_file_limit > 0 and root_stat.st_size >= min_file_size:
            result.large_files = [
                {
                    "path": str(path),
                    "size_bytes": root_stat.st_size,
                    "allocated_bytes": allocated_bytes(root_stat),
                }
            ]
        return result

    if not stat.S_ISDIR(mode):
        result.kind = "special"
        result.status = "unsupported"
        return result

    result.kind = "directory"
    result.directories = 1
    seen_inodes: set[tuple[int, int]] = set()
    file_heap: list[tuple[int, int, str]] = []
    top_totals: dict[str, dict[str, int]] = {}
    top_kinds: dict[str, str] = {}

    def record_top(name: str, *, is_file: bool, st: os.stat_result | None = None) -> None:
        if direct_children_limit <= 0:
            return
        record = top_totals.setdefault(
            name, {"size_bytes": 0, "allocated_bytes": 0, "files": 0}
        )
        top_kinds.setdefault(name, "file" if is_file else "directory")
        if is_file and st is not None:
            record["size_bytes"] += st.st_size
            record["allocated_bytes"] += allocated_bytes(st)
            record["files"] += 1

    stack: list[tuple[Path, int, str | None]] = [(path, 0, None)]
    while stack:
        current, depth, top_name = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            result.symlinks_skipped += 1
                            continue
                        child_top = entry.name if depth == 0 else top_name
                        if entry.is_dir(follow_symlinks=False):
                            result.directories += 1
                            if depth == 0:
                                record_top(entry.name, is_file=False)
                            if max_depth is None or depth < max_depth:
                                stack.append((Path(entry.path), depth + 1, child_top))
                            else:
                                result.depth_limited_entries += 1
                        elif entry.is_file(follow_symlinks=False):
                            st = entry.stat(follow_symlinks=False)
                            if st.st_nlink > 1:
                                key = (st.st_dev, st.st_ino)
                                if key in seen_inodes:
                                    continue
                                seen_inodes.add(key)
                            result.files += 1
                            result.size_bytes += st.st_size
                            result.allocated_bytes += allocated_bytes(st)
                            if child_top is not None:
                                record_top(child_top, is_file=True, st=st)
                            if large_file_limit > 0 and st.st_size >= min_file_size:
                                item = (allocated_bytes(st), st.st_size, str(entry.path))
                                if len(file_heap) < large_file_limit:
                                    heapq.heappush(file_heap, item)
                                elif item > file_heap[0]:
                                    heapq.heapreplace(file_heap, item)
                        else:
                            result.special_skipped += 1
                    except OSError:
                        result.unreadable_entries += 1
        except (OSError, NotADirectoryError):
            result.unreadable_entries += 1

    if result.unreadable_entries or result.depth_limited_entries:
        result.status = "partial"
    else:
        result.status = "ok"

    if file_heap:
        result.large_files = [
            {"path": file_path, "size_bytes": size, "allocated_bytes": allocated}
            for allocated, size, file_path in sorted(file_heap, reverse=True)
        ]

    if direct_children_limit > 0:
        entries: list[dict[str, Any]] = []
        for name, totals in top_totals.items():
            entries.append(
                {
                    "path": str(path / name),
                    "kind": top_kinds[name],
                    "size_bytes": totals["size_bytes"],
                    "allocated_bytes": totals["allocated_bytes"],
                    "files": totals["files"],
                }
            )
        entries.sort(
            key=lambda item: (item["allocated_bytes"], item["size_bytes"], item["path"]),
            reverse=True,
        )
        result.top_entries = entries[:direct_children_limit]

    return result


def directory_size(path: Path, max_depth: int | None = 99) -> tuple[int, int, int]:
    """Backward-compatible helper returning (logical bytes, files, unreadable)."""
    stats = measure_tree(path, max_depth=max_depth)
    return stats.size_bytes, stats.files, stats.unreadable_entries


@dataclass(frozen=True)
class Snapshot:
    fingerprint: str
    size_bytes: int
    allocated_bytes: int
    files: int
    directories: int
    symlinks: int


def snapshot_tree(path: Path) -> Snapshot:
    """Create a metadata-only fingerprint for a file or directory tree.

    Symlinks are recorded as links and never followed. Any read error makes
    the snapshot fail closed. File contents are not read.
    """
    try:
        root_stat = os.lstat(path)
    except OSError as exc:
        raise SnapshotError(f"cannot inspect {path}: {exc}") from exc
    if stat.S_ISLNK(root_stat.st_mode):
        raise SnapshotError(f"refusing to snapshot symlink root: {path}")
    if not (stat.S_ISDIR(root_stat.st_mode) or stat.S_ISREG(root_stat.st_mode)):
        raise SnapshotError(f"unsupported cleanup target type: {path}")

    digest = hashlib.sha256()
    seen_inodes: set[tuple[int, int]] = set()
    size_bytes = 0
    allocated = 0
    files = 0
    directories = 0
    symlinks = 0

    stack: list[tuple[Path, str]] = [(path, "")]
    while stack:
        current, relative = stack.pop()
        try:
            st = os.lstat(current)
        except OSError as exc:
            raise SnapshotError(f"cannot inspect {current}: {exc}") from exc

        mode = st.st_mode
        if stat.S_ISDIR(mode):
            kind = b"d"
        elif stat.S_ISREG(mode):
            kind = b"f"
        elif stat.S_ISLNK(mode):
            kind = b"l"
        else:
            kind = b"o"

        digest.update(kind)
        digest.update(b"\0")
        digest.update(os.fsencode(relative))
        digest.update(b"\0")
        fields = (
            st.st_dev,
            st.st_ino,
            st.st_mode,
            st.st_nlink,
            st.st_size,
            st.st_mtime_ns,
            st.st_ctime_ns,
        )
        digest.update("|".join(str(value) for value in fields).encode("ascii"))
        digest.update(b"\0")

        if kind == b"l":
            symlinks += 1
            try:
                target = os.readlink(current)
            except OSError as exc:
                raise SnapshotError(f"cannot inspect symlink {current}: {exc}") from exc
            digest.update(os.fsencode(target))
            digest.update(b"\0")
        elif kind == b"f":
            if st.st_nlink > 1:
                key = (st.st_dev, st.st_ino)
                if key in seen_inodes:
                    continue
                seen_inodes.add(key)
            files += 1
            size_bytes += st.st_size
            allocated += allocated_bytes(st)
        elif kind == b"d":
            directories += 1
            try:
                names = sorted(os.listdir(current))
            except OSError as exc:
                raise SnapshotError(f"cannot list {current}: {exc}") from exc
            for name in reversed(names):
                child_relative = f"{relative}/{name}" if relative else name
                stack.append((current / name, child_relative))
        else:
            digest.update(b"special\0")

    return Snapshot(
        fingerprint="sha256:" + digest.hexdigest(),
        size_bytes=size_bytes,
        allocated_bytes=allocated,
        files=files,
        directories=directories,
        symlinks=symlinks,
    )
