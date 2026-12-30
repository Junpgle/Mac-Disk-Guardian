#!/usr/bin/env python3
"""Read-only macOS disk usage auditor. Never deletes or modifies scanned files."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

HOME = Path.home()

CANDIDATES = [
    ("Xcode DerivedData", HOME / "Library/Developer/Xcode/DerivedData"),
    ("Xcode Archives", HOME / "Library/Developer/Xcode/Archives"),
    ("Xcode Device Support", HOME / "Library/Developer/Xcode/iOS DeviceSupport"),
    ("CoreSimulator", HOME / "Library/Developer/CoreSimulator/Devices"),
    ("Homebrew cache", HOME / "Library/Caches/Homebrew"),
    ("npm cache", HOME / ".npm"),
    ("pnpm store", HOME / "Library/pnpm/store"),
    ("Yarn cache", HOME / "Library/Caches/Yarn"),
    ("pip cache", HOME / "Library/Caches/pip"),
    ("uv cache", HOME / "Library/Caches/uv"),
    ("CocoaPods cache", HOME / "Library/Caches/CocoaPods"),
    ("Gradle cache", HOME / ".gradle/caches"),
    ("Flutter cache", HOME / "Library/Caches/flutter"),
    ("Android user data", HOME / ".android"),
]


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def directory_size(path: Path, max_depth: int = 99) -> tuple[int, int, int]:
    """Return (bytes, files, unreadable entries), without following symlinks."""
    total = 0
    files = 0
    unreadable = 0
    stack: list[tuple[Path, int]] = [(path, 0)]

    while stack:
        current, depth = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if depth < max_depth:
                                stack.append((Path(entry.path), depth + 1))
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                            files += 1
                    except (OSError, PermissionError):
                        unreadable += 1
        except (OSError, PermissionError, NotADirectoryError):
            unreadable += 1

    return total, files, unreadable


def inspect_path(label: str, path: Path, max_depth: int) -> dict[str, Any]:
    exists = path.exists()
    result: dict[str, Any] = {
        "label": label,
        "path": str(path),
        "exists": exists,
        "size_bytes": 0,
        "files": 0,
        "unreadable_entries": 0,
        "status": "missing",
    }
    if not exists:
        return result

    if path.is_symlink():
        result["status"] = "symlink_skipped"
        return result
    if not path.is_dir():
        try:
            result["size_bytes"] = path.stat().st_size
            result["files"] = 1
            result["status"] = "ok"
        except OSError:
            result["status"] = "unreadable"
            result["unreadable_entries"] = 1
        return result

    size, files, unreadable = directory_size(path, max_depth=max_depth)
    result.update(
        size_bytes=size,
        files=files,
        unreadable_entries=unreadable,
        status="ok" if unreadable == 0 else "partial",
    )
    return result


def build_report(scan_path: Path | None, max_depth: int) -> dict[str, Any]:
    usage = shutil.disk_usage(HOME)
    if scan_path is not None:
        entries = [inspect_path("Custom scan", scan_path.expanduser().resolve(), max_depth)]
    else:
        entries = [inspect_path(label, path, max_depth) for label, path in CANDIDATES]

    entries.sort(key=lambda item: item["size_bytes"], reverse=True)
    return {
        "tool": "Mac Disk Guardian",
        "mode": "read-only",
        "filesystem": {
            "path": str(HOME),
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "free_bytes": usage.free,
        },
        "max_depth": max_depth,
        "findings": entries,
        "note": "Sizes are estimates of readable file contents; symlinks are not followed. No files were changed.",
    }


def print_report(report: dict[str, Any]) -> None:
    fs = report["filesystem"]
    print("Mac Disk Guardian — read-only audit")
    print(f"Disk total: {human_size(fs['total_bytes'])}")
    print(f"Disk used:  {human_size(fs['used_bytes'])}")
    print(f"Disk free:  {human_size(fs['free_bytes'])}")
    print()
    print(f"{'CATEGORY':28} {'SIZE':>12} {'FILES':>10}  PATH")
    print("-" * 100)
    for item in report["findings"]:
        if not item["exists"]:
            continue
        print(
            f"{item['label'][:28]:28} "
            f"{human_size(item['size_bytes']):>12} "
            f"{item['files']:>10}  {item['path']}"
        )
        if item["status"] != "ok":
            print(f"  status: {item['status']}; unreadable entries: {item['unreadable_entries']}")
    if not any(item["exists"] for item in report["findings"]):
        print("No matching paths found.")
    print()
    print(report["note"])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit common macOS developer caches without changing files."
    )
    parser.add_argument("--scan", type=Path, help="Scan one explicitly selected directory or file.")
    parser.add_argument("--max-depth", type=int, default=5, help="Maximum directory traversal depth (default: 5).")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of a text report.")
    parser.add_argument("--output", type=Path, help="Write the report to a file (creates/overwrites only this report file).")
    args = parser.parse_args()
    if args.max_depth < 0:
        parser.error("--max-depth must be zero or greater")
    return args


def main() -> int:
    args = parse_args()
    report = build_report(args.scan, args.max_depth)
    rendered = json.dumps(report, ensure_ascii=False, indent=2) if args.json else None

    if args.output:
        output = args.output.expanduser()
        try:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(rendered if rendered is not None else text_report(report), encoding="utf-8")
        except OSError as exc:
            print(f"Unable to write report: {exc}", file=sys.stderr)
            return 2
        print(f"Report written to {output}")
    elif rendered is not None:
        print(rendered)
    else:
        print_report(report)
    return 0


def text_report(report: dict[str, Any]) -> str:
    from io import StringIO
    from contextlib import redirect_stdout

    buffer = StringIO()
    with redirect_stdout(buffer):
        print_report(report)
    return buffer.getvalue()


if __name__ == "__main__":
    raise SystemExit(main())
