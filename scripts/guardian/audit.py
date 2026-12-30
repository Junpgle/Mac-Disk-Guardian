"""Read-only disk audit reports and candidate classification."""

from __future__ import annotations

import os
import platform
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .fsops import measure_tree

SCHEMA_VERSION = 2


@dataclass(frozen=True)
class CandidateSpec:
    label: str
    relpath: str
    category: str
    owner: str
    risk: str
    disposition: str
    guidance: str
    recipe_id: str | None = None


CANDIDATE_SPECS: tuple[CandidateSpec, ...] = (
    CandidateSpec(
        "Xcode DerivedData",
        "Library/Developer/Xcode/DerivedData",
        "Xcode build cache",
        "Xcode",
        "low",
        "cleanup_recipe",
        "Build intermediates and indexes. Quit Xcode, then remove selected direct children; builds rebuild them and may take longer.",
        "xcode-derived-data",
    ),
    CandidateSpec(
        "Xcode Archives",
        "Library/Developer/Xcode/Archives",
        "Xcode release archives",
        "Xcode",
        "high",
        "preserve",
        "Archives can be the only copies of shipped builds, dSYMs, and release metadata. Preserve unless the user identifies a specific archive.",
    ),
    CandidateSpec(
        "Xcode Device Support",
        "Library/Developer/Xcode/iOS DeviceSupport",
        "Xcode device symbols",
        "Xcode",
        "medium",
        "review_only",
        "Recreated when a device reconnects; re-downloading and symbol processing can take time. Not automated by this skill.",
    ),
    CandidateSpec(
        "CoreSimulator devices",
        "Library/Developer/CoreSimulator/Devices",
        "iOS Simulator devices",
        "Xcode / CoreSimulator",
        "medium",
        "review_only",
        "Contains simulator apps and state. Remove only unavailable devices through Xcode or xcrun simctl delete unavailable after approval; never delete the Devices directory.",
    ),
    CandidateSpec(
        "Homebrew cache",
        "Library/Caches/Homebrew",
        "Homebrew downloads",
        "Homebrew",
        "medium",
        "cleanup_recipe",
        "Official brew cleanup removes cached downloads and may also remove outdated installed versions. Future installs may re-download packages.",
        "homebrew-cleanup",
    ),
    CandidateSpec(
        "npm cache",
        ".npm/_cacache",
        "npm content cache",
        "npm",
        "low",
        "cleanup_recipe",
        "Package content cache; npm refetches from the registry. npm logs and _npx are outside this target.",
        "npm-cache-clean",
    ),
    CandidateSpec(
        "pnpm store",
        "Library/pnpm/store",
        "pnpm package store",
        "pnpm",
        "low",
        "review_only",
        "A content-addressed package store. pnpm store prune removes only unreferenced packages; configured store paths and pnpm versions vary, so this skill does not automate it.",
    ),
    CandidateSpec(
        "Yarn cache",
        "Library/Caches/Yarn",
        "Yarn cache",
        "Yarn",
        "low",
        "review_only",
        "Cache location and cleanup command vary by Yarn version. Verify the active version before using an official cache command.",
    ),
    CandidateSpec(
        "pip cache",
        "Library/Caches/pip",
        "pip wheel cache",
        "pip",
        "low",
        "cleanup_recipe",
        "Cached wheels and HTTP data; pip re-downloads packages when needed. Does not remove installed packages.",
        "pip-cache-purge",
    ),
    CandidateSpec(
        "uv cache",
        "Library/Caches/uv",
        "uv cache",
        "uv",
        "low",
        "review_only",
        "Regenerable package cache. This fixed executor does not include uv; review and use the owning tool's documented cleanup command.",
    ),
    CandidateSpec(
        "CocoaPods cache",
        "Library/Caches/CocoaPods",
        "CocoaPods cache",
        "CocoaPods",
        "low",
        "review_only",
        "Downloaded pod specs and caches. Not automated by this fixed executor; review the official pod cache command first.",
    ),
    CandidateSpec(
        "Gradle cache",
        ".gradle/caches",
        "Gradle dependency cache",
        "Gradle",
        "medium",
        "review_only",
        "Regenerable but large. Stop Gradle daemons and expect re-downloads and rebuilds; there is no safe generic automatic recipe.",
    ),
    CandidateSpec(
        "Flutter cache",
        "Library/Caches/flutter",
        "Flutter cache",
        "Flutter",
        "medium",
        "review_only",
        "Artifacts can be re-downloaded by Flutter tooling. Review the active SDK and version before cleanup.",
    ),
    CandidateSpec(
        "SwiftPM cache",
        "Library/Caches/org.swift.swiftpm",
        "SwiftPM repository cache",
        "Swift Package Manager",
        "medium",
        "review_only",
        "Dependency repository data can be re-fetched. Builds may need network access after cleanup.",
    ),
    CandidateSpec(
        "Maven local repository",
        ".m2/repository",
        "Maven local repository",
        "Maven",
        "high",
        "preserve",
        "May contain locally installed artifacts that are not available from any remote repository. Preserve unless specific artifacts are verified.",
    ),
    CandidateSpec(
        "Android user data",
        ".android",
        "Android user and debug data",
        "Android SDK / emulator",
        "high",
        "preserve",
        "Contains ADB keys, emulator state, and user configuration. Never treat this directory as routine cache.",
    ),
    CandidateSpec(
        "Docker data image",
        "Library/Containers/com.docker.docker/Data/vms/0/data/Docker.raw",
        "Docker Desktop VM disk",
        "Docker Desktop",
        "high",
        "preserve",
        "Docker storage is inside a managed VM disk image. Never delete it as cache; inspect Docker Desktop or docker system df and use owner commands only after explicit approval.",
    ),
)

CUSTOM_SPEC = CandidateSpec(
    "Custom scan",
    "",
    "user-selected path",
    "unknown",
    "unknown",
    "review_only",
    "User-selected path. Identify each file's owner and purpose before proposing cleanup; unknown files are preserved.",
)


def home_path(home: Path | str | None = None) -> Path:
    raw = Path.home() if home is None else Path(home)
    return Path(os.path.abspath(os.path.expanduser(str(raw))))


def inspect_path(
    label: str,
    path: Path,
    max_depth: int | None = None,
    *,
    spec: CandidateSpec | None = None,
    large_file_limit: int = 0,
    min_file_size: int = 0,
    direct_children_limit: int = 0,
) -> dict[str, Any]:
    stats = measure_tree(
        path,
        max_depth=max_depth,
        large_file_limit=large_file_limit,
        min_file_size=min_file_size,
        direct_children_limit=direct_children_limit,
    )
    classification = spec or CUSTOM_SPEC
    result: dict[str, Any] = {
        "label": label,
        "path": str(path),
        "exists": stats.exists,
        "kind": stats.kind,
        "status": stats.status,
        "size_bytes": stats.size_bytes,
        "allocated_bytes": stats.allocated_bytes,
        "files": stats.files,
        "unreadable_entries": stats.unreadable_entries,
        "depth_limited_entries": stats.depth_limited_entries,
        "symlinks_skipped": stats.symlinks_skipped,
        "category": classification.category,
        "owner": classification.owner,
        "risk": classification.risk,
        "disposition": classification.disposition,
        "recipe_id": classification.recipe_id,
        "guidance": classification.guidance,
    }
    if large_file_limit > 0:
        result["large_files"] = stats.large_files
    if direct_children_limit > 0:
        result["largest_entries"] = stats.top_entries
    return result


def _nearest_existing(path: Path) -> Path:
    candidate = path
    while not candidate.exists():
        parent = candidate.parent
        if parent == candidate:
            break
        candidate = parent
    if candidate.exists() and candidate.is_file():
        return candidate.parent
    return candidate


def _now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def build_report(
    scan_path: Path | None,
    max_depth: int | None = None,
    *,
    home: Path | str | None = None,
    top: int = 10,
    min_file_size: int = 50 * 1024 * 1024,
) -> dict[str, Any]:
    """Build a read-only audit report.

    ``max_depth=None`` means unlimited traversal. For ``scan_path`` the report
    also includes the largest files and direct child entries, bounded by
    ``top``. ``min_file_size`` applies only to the large-file list.
    """
    if top < 0:
        raise ValueError("top must be zero or greater")
    if min_file_size < 0:
        raise ValueError("min_file_size must be zero or greater")
    home_dir = home_path(home)
    custom_scan: dict[str, Any] | None = None

    if scan_path is not None:
        absolute = Path(
            os.path.abspath(os.path.expanduser(str(scan_path)))
        )
        entry = inspect_path(
            "Custom scan",
            absolute,
            max_depth,
            spec=CUSTOM_SPEC,
            large_file_limit=top,
            min_file_size=min_file_size,
            direct_children_limit=top,
        )
        findings = [entry]
        custom_scan = {
            "path": str(absolute),
            "max_depth": max_depth,
            "top": top,
            "min_file_size_bytes": min_file_size,
            "large_files": entry.get("large_files", []),
            "largest_entries": entry.get("largest_entries", []),
        }
        usage_anchor = _nearest_existing(absolute)
    else:
        findings = [
            inspect_path(
                spec.label,
                home_dir / spec.relpath,
                max_depth,
                spec=spec,
            )
            for spec in CANDIDATE_SPECS
        ]
        usage_anchor = _nearest_existing(home_dir)

    findings.sort(
        key=lambda item: (
            item["allocated_bytes"],
            item["size_bytes"],
            item["label"],
        ),
        reverse=True,
    )
    try:
        usage = shutil.disk_usage(usage_anchor)
        filesystem = {
            "path": str(usage_anchor),
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "free_bytes": usage.free,
        }
    except OSError:
        filesystem = {
            "path": str(usage_anchor),
            "total_bytes": None,
            "used_bytes": None,
            "free_bytes": None,
            "error": "filesystem usage unavailable",
        }

    return {
        "schema_version": SCHEMA_VERSION,
        "tool": "Mac Disk Guardian",
        "tool_version": __version__,
        "command": "scan",
        "mode": "read-only",
        "generated_at": _now(),
        "no_changes_made": True,
        "platform": {
            "system": platform.system(),
            "python": platform.python_version(),
        },
        "filesystem": filesystem,
        "max_depth": max_depth,
        "findings": findings,
        "custom_scan": custom_scan,
        "note": (
            "Sizes are estimates from readable metadata. allocated_bytes uses filesystem "
            "allocation blocks; logical size is the sum of file lengths. Hard links are "
            "counted once per inode within each scanned tree. Symlinks are not followed. APFS clones, snapshots, "
            "purgeable space, compression, and deduplication can make reclaimable space "
            "different from either estimate. No files were changed."
        ),
    }


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"
