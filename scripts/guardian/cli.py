"""Command-line interface for scanning, planning, and guarded cleanup."""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any, Sequence

from . import __version__
from .audit import build_report
from .cleanup import (
    RECIPES,
    CleanupError,
    apply_plan,
    build_plan,
    load_plan_file,
    plan_protected_paths,
    recipe_catalog,
)
from .content import ContentError, scan_cloud, scan_duplicates
from .rendering import (
    render_cloud_text,
    render_duplicates_text,
    render_recipes_text,
    render_result_text,
    render_scan_text,
)


class CliError(RuntimeError):
    """Expected command-line or report-output failure."""


def _absolute_lexical(path: Path | str) -> Path:
    return Path(os.path.abspath(os.path.expanduser(str(path))))


def write_text_safely(
    path: Path | str,
    content: str,
    *,
    protected_paths: Sequence[str | Path] = (),
    overwrite: bool = False,
) -> Path:
    """Write a report/plan without touching protected scan or cleanup paths."""
    output = _absolute_lexical(path)
    try:
        resolved_output = output.resolve(strict=False)
    except OSError as exc:
        raise CliError(f"cannot resolve output path {output}: {exc}") from exc
    for raw in protected_paths:
        protected = Path(raw).expanduser()
        try:
            resolved_protected = protected.resolve(strict=False)
        except OSError:
            continue
        if resolved_output == resolved_protected or resolved_output.is_relative_to(
            resolved_protected
        ):
            raise CliError(
                f"refusing to write inside a scanned or cleanup path: {output}"
            )

    if os.path.islink(output):
        raise CliError(f"refusing to write through a symlink: {output}")
    if os.path.lexists(output):
        try:
            existing = os.lstat(output)
        except OSError as exc:
            raise CliError(f"cannot inspect existing output {output}: {exc}") from exc
        if stat.S_ISLNK(existing.st_mode):
            raise CliError(f"refusing to write through a symlink: {output}")
        if not stat.S_ISREG(existing.st_mode):
            raise CliError(f"refusing to overwrite non-regular file: {output}")
        if not overwrite:
            raise CliError(
                f"refusing to overwrite existing file {output}; choose a new path or pass --overwrite"
            )

    try:
        output.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise CliError(f"cannot create output directory for {output}: {exc}") from exc

    if overwrite:
        temp_path: Path | None = None
        try:
            fd, temp_name = tempfile.mkstemp(
                prefix=".disk-guardian-", dir=str(output.parent)
            )
            temp_path = Path(temp_name)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temp_path, 0o600)
            os.replace(temp_path, output)
            return output
        except OSError as exc:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise CliError(f"cannot write output {output}: {exc}") from exc

    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(output, flags, 0o600)
    except FileExistsError as exc:
        raise CliError(
            f"refusing to overwrite existing file {output}; choose a new path or pass --overwrite"
        ) from exc
    except OSError as exc:
        raise CliError(f"cannot create output {output}: {exc}") from exc
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
    except OSError as exc:
        try:
            output.unlink(missing_ok=True)
        except OSError:
            pass
        raise CliError(f"cannot write output {output}: {exc}") from exc
    return output


def _json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mac-disk-guardian",
        description=(
            "Safety-first macOS disk audit and fixed-recipe cleanup. "
            "Scanning and planning are read-only; cleanup requires a saved plan and --plan-id."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan = subparsers.add_parser(
        "scan", help="Run a read-only audit of known caches or one selected path."
    )
    scan.add_argument(
        "--scan",
        type=Path,
        help="Scan one explicitly selected directory or file instead of known cache locations.",
    )
    scan.add_argument(
        "--max-depth",
        type=int,
        default=None,
        help="Maximum directory depth; default is unlimited so totals are not silently truncated.",
    )
    scan.add_argument(
        "--top",
        type=int,
        default=10,
        help="Number of largest files and direct entries to include for --scan (default: 10).",
    )
    scan.add_argument(
        "--min-size-mb",
        type=float,
        default=50.0,
        help="Minimum logical file size for the --scan large-file list in MiB (default: 50).",
    )
    scan.add_argument("--json", action="store_true", help="Print JSON instead of text.")
    scan.add_argument(
        "--output",
        type=Path,
        help="Write the report to a new file (never inside scanned paths).",
    )
    scan.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow atomically replacing an existing regular output file.",
    )
    scan.set_defaults(handler=_run_scan)

    duplicates = subparsers.add_parser(
        "duplicates",
        help="List exact duplicate files in user-content locations (read-only).",
    )
    duplicates.add_argument(
        "--path",
        action="append",
        type=Path,
        help="Directory root to include; repeatable. If omitted, common user-content roots are scanned.",
    )
    duplicates.add_argument(
        "--min-size-mb",
        type=float,
        default=10.0,
        help="Minimum file size in MiB to consider for duplicate matching (default: 10).",
    )
    duplicates.add_argument(
        "--max-groups",
        type=int,
        default=50,
        help="Maximum duplicate groups to include; 0 includes all groups (default: 50).",
    )
    duplicates.add_argument("--json", action="store_true", help="Print JSON instead of text.")
    duplicates.add_argument(
        "--output",
        type=Path,
        help="Write the inventory to a new file (never inside scanned roots).",
    )
    duplicates.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow atomically replacing an existing regular output file.",
    )
    duplicates.set_defaults(handler=_run_duplicates)

    cloud = subparsers.add_parser(
        "cloud",
        help="Inventory locally materialized versus online-only Google Drive/Nutstore files.",
    )
    cloud.add_argument(
        "--top",
        type=int,
        default=50,
        help="Number of largest local cloud files to include; 0 includes all (default: 50).",
    )
    cloud.add_argument("--json", action="store_true", help="Print JSON instead of text.")
    cloud.add_argument(
        "--output",
        type=Path,
        help="Write the inventory to a new file (never inside CloudStorage).",
    )
    cloud.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow atomically replacing an existing regular output file.",
    )
    cloud.set_defaults(handler=_run_cloud)

    plan = subparsers.add_parser(
        "plan", help="Create a read-only cleanup plan for one fixed recipe."
    )
    plan.add_argument(
        "--recipe",
        required=True,
        choices=sorted(RECIPES),
        help="Fixed cleanup recipe to plan.",
    )
    plan.add_argument(
        "--output",
        type=Path,
        help="Save the JSON plan to a new file (required by apply).",
    )
    plan.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow atomically replacing an existing regular plan file.",
    )
    plan.set_defaults(handler=_run_plan)

    apply = subparsers.add_parser(
        "apply", help="Verify and execute a saved plan after explicit approval."
    )
    apply.add_argument("--plan", type=Path, required=True, help="Saved cleanup-plan JSON file.")
    apply.add_argument(
        "--plan-id",
        required=True,
        help="Exact plan_id the user explicitly approved.",
    )
    apply.add_argument("--json", action="store_true", help="Print JSON instead of text.")
    apply.add_argument(
        "--output",
        type=Path,
        help="Write the cleanup result to a new file (never inside plan targets).",
    )
    apply.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow atomically replacing an existing regular output file.",
    )
    apply.set_defaults(handler=_run_apply)

    recipes = subparsers.add_parser(
        "recipes", help="List the fixed cleanup recipes and local availability."
    )
    recipes.add_argument("--json", action="store_true", help="Print JSON instead of text.")
    recipes.set_defaults(handler=_run_recipes)
    return parser


def _run_scan(args: argparse.Namespace) -> int:
    if args.max_depth is not None and args.max_depth < 0:
        raise CliError("--max-depth must be zero or greater")
    if args.top < 0:
        raise CliError("--top must be zero or greater")
    if args.min_size_mb < 0:
        raise CliError("--min-size-mb must be zero or greater")
    min_file_size = int(args.min_size_mb * 1024 * 1024)
    report = build_report(
        args.scan,
        args.max_depth,
        top=args.top,
        min_file_size=min_file_size,
    )
    rendered = _json_text(report) if args.json else render_scan_text(report)
    if args.output:
        protected = [item["path"] for item in report["findings"]]
        if args.scan is not None:
            protected.append(str(args.scan))
        output = write_text_safely(
            args.output,
            rendered,
            protected_paths=protected,
            overwrite=args.overwrite,
        )
        print(f"Report written to {output}")
    else:
        print(rendered, end="")
    return 0


def _run_plan(args: argparse.Namespace) -> int:
    plan = build_plan(args.recipe)
    rendered = _json_text(plan)
    if args.output:
        output = write_text_safely(
            args.output,
            rendered,
            protected_paths=plan_protected_paths(plan),
            overwrite=args.overwrite,
        )
        print(f"Cleanup plan {plan['plan_id']} written to {output}")
        print("No files were changed. Review the plan and obtain explicit approval before apply.")
    else:
        print(rendered, end="")
    return 0


def _run_duplicates(args: argparse.Namespace) -> int:
    if args.min_size_mb < 0:
        raise CliError("--min-size-mb must be zero or greater")
    if args.max_groups < 0:
        raise CliError("--max-groups must be zero or greater")
    explicit_roots: list[Path] | None = None
    if args.path:
        explicit_roots = []
        for raw in args.path:
            root = _absolute_lexical(raw)
            if not os.path.lexists(root):
                raise CliError(f"duplicate root does not exist: {root}")
            if os.path.islink(root):
                raise CliError(f"refusing symlink duplicate root: {root}")
            if not root.is_dir():
                raise CliError(f"duplicate root is not a directory: {root}")
            explicit_roots.append(root)
    report = scan_duplicates(
        roots=explicit_roots,
        min_file_size=int(args.min_size_mb * 1024 * 1024),
        max_groups=args.max_groups,
    )
    rendered = _json_text(report) if args.json else render_duplicates_text(report)
    if args.output:
        output = write_text_safely(
            args.output,
            rendered,
            protected_paths=report["roots"],
            overwrite=args.overwrite,
        )
        print(f"Duplicate inventory written to {output}")
    else:
        print(rendered, end="")
    return 0


def _run_cloud(args: argparse.Namespace) -> int:
    if args.top < 0:
        raise CliError("--top must be zero or greater")
    report = scan_cloud(top=args.top)
    rendered = _json_text(report) if args.json else render_cloud_text(report)
    if args.output:
        protected = [report["cloud_root"]]
        protected.extend(item["root"] for item in report["providers"])
        output = write_text_safely(
            args.output,
            rendered,
            protected_paths=protected,
            overwrite=args.overwrite,
        )
        print(f"Cloud inventory written to {output}")
    else:
        print(rendered, end="")
    return 0


def _run_apply(args: argparse.Namespace) -> int:
    plan = load_plan_file(args.plan)
    result = apply_plan(plan, args.plan_id)
    rendered = (
        _json_text(result) if args.json else render_result_text(result)
    )
    if args.output:
        output = write_text_safely(
            args.output,
            rendered,
            protected_paths=plan_protected_paths(plan),
            overwrite=args.overwrite,
        )
        print(f"Cleanup result ({result['status']}) written to {output}")
    else:
        print(rendered, end="")
    return 0 if result["status"] == "completed" else 1


def _run_recipes(args: argparse.Namespace) -> int:
    recipes = recipe_catalog()
    if args.json:
        print(_json_text(recipes), end="")
    else:
        print(render_recipes_text(recipes))
    return 0


COMMANDS = {"scan", "plan", "apply", "recipes", "duplicates", "cloud"}


def main(argv: Sequence[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    # Preserve the original scan-first invocation style:
    # `disk_guardian.py --json` is equivalent to `disk_guardian.py scan --json`.
    if not raw:
        raw = ["scan"]
    elif raw[0] not in COMMANDS and raw[0] not in {
        "-h",
        "--help",
        "--version",
    }:
        raw.insert(0, "scan")
    parser = _build_parser()
    args = parser.parse_args(raw)
    try:
        return int(args.handler(args))
    except (CliError, CleanupError, ContentError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
