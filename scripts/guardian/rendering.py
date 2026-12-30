"""Human-readable output for the CLI."""

from __future__ import annotations

from typing import Any

from .audit import human_size


def render_scan_text(report: dict[str, Any]) -> str:
    fs = report["filesystem"]
    lines = ["Mac Disk Guardian — read-only audit"]
    if fs.get("total_bytes") is not None:
        lines.extend(
            [
                f"Disk total: {human_size(fs['total_bytes'])}",
                f"Disk used:  {human_size(fs['used_bytes'])}",
                f"Disk free:  {human_size(fs['free_bytes'])}",
                f"Volume path: {fs['path']}",
            ]
        )
    else:
        lines.append(f"Filesystem usage unavailable for {fs['path']}")
    lines.append("")
    lines.append(
        f"{'CATEGORY':28} {'ON DISK':>11} {'LOGICAL':>11} {'FILES':>9} "
        f"{'RISK':>8}  PATH"
    )
    lines.append("-" * 118)
    shown = 0
    for item in report["findings"]:
        if not item["exists"]:
            continue
        shown += 1
        lines.append(
            f"{item['label'][:28]:28} "
            f"{human_size(item['allocated_bytes']):>11} "
            f"{human_size(item['size_bytes']):>11} "
            f"{item['files']:>9} "
            f"{item['risk']:>8}  {item['path']}"
        )
        details: list[str] = []
        if item["status"] != "ok":
            details.append(f"status: {item['status']}")
        if item.get("unreadable_entries"):
            details.append(f"unreadable entries: {item['unreadable_entries']}")
        if item.get("depth_limited_entries"):
            details.append(
                f"depth-limited entries: {item['depth_limited_entries']}"
            )
        if item.get("disposition"):
            details.append(f"handling: {item['disposition']}")
        if item.get("recipe_id"):
            details.append(f"recipe: {item['recipe_id']}")
        if details:
            lines.append("  " + "; ".join(details))
    if shown == 0 and report.get("custom_scan") is None:
        lines.append("No matching paths found.")
    if report.get("custom_scan") is not None:
        custom = report["custom_scan"]
        if shown == 0:
            lines.append("Path not found.")
        if custom.get("largest_entries"):
            lines.append("")
            lines.append(
                f"Largest direct entries (top {custom['top']}):"
            )
            for entry in custom["largest_entries"]:
                lines.append(
                    f"  {human_size(entry['allocated_bytes']):>10} on disk  "
                    f"{human_size(entry['size_bytes']):>10} logical  "
                    f"{entry['kind']:<9} {entry['path']}"
                )
        if custom.get("large_files"):
            lines.append("")
            lines.append(
                f"Largest files (top {custom['top']}, "
                f"minimum {human_size(custom['min_file_size_bytes'])}):"
            )
            for entry in custom["large_files"]:
                lines.append(
                    f"  {human_size(entry['allocated_bytes']):>10} on disk  "
                    f"{human_size(entry['size_bytes']):>10} logical  {entry['path']}"
                )
    lines.append("")
    lines.append(report["note"])
    return "\n".join(lines)


def render_recipes_text(recipes: list[dict[str, Any]]) -> str:
    lines = [
        "Mac Disk Guardian — fixed cleanup recipes",
        "",
        f"{'RECIPE':24} {'RISK':8} {'STRATEGY':15} {'AVAILABLE':9}  TITLE",
        "-" * 100,
    ]
    for recipe in recipes:
        lines.append(
            f"{recipe['id']:24} {recipe['risk']:8} {recipe['strategy']:15} "
            f"{'yes' if recipe['available'] else 'no':9}  {recipe['title']}"
        )
        lines.append(f"  {recipe['summary']}")
        if recipe.get("target_path"):
            lines.append(f"  target: {recipe['target_path']}")
        if recipe.get("tool"):
            lines.append(f"  tool: {recipe['tool']}")
        if not recipe["available"] and recipe.get("unavailable_reason"):
            lines.append(f"  unavailable: {recipe['unavailable_reason']}")
    return "\n".join(lines)


def render_result_text(result: dict[str, Any]) -> str:
    lines = [
        "Mac Disk Guardian — cleanup result",
        f"Recipe: {result['recipe_id']}",
        f"Plan ID: {result['plan_id']}",
        f"Status: {result['status']}",
        f"Reclaimed (allocated estimate): {human_size(result['reclaimed_allocated_bytes'])}",
        f"Reclaimed (logical): {human_size(result['reclaimed_logical_bytes'])}",
        f"Changed: {'yes' if result['changed'] else 'no'}",
    ]
    if result.get("removed_targets"):
        lines.append("Removed targets:")
        lines.extend(f"  {path}" for path in result["removed_targets"])
    if result.get("failed_targets"):
        lines.append("Failed targets:")
        lines.extend(f"  {path}" for path in result["failed_targets"])
    if result.get("command"):
        lines.append("Command: " + " ".join(result["command"]))
    if result.get("exit_code") is not None:
        lines.append(f"Exit code: {result['exit_code']}")
    if result.get("error"):
        lines.append(f"Error: {result['error']}")
    if result.get("stdout"):
        lines.append("")
        lines.append("Tool stdout:")
        lines.append(result["stdout"].rstrip())
    if result.get("stderr"):
        lines.append("")
        lines.append("Tool stderr:")
        lines.append(result["stderr"].rstrip())
    lines.append("")
    lines.append(result["note"])
    return "\n".join(lines)
