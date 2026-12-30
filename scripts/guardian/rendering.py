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


def render_duplicates_text(report: dict[str, Any]) -> str:
    groups = report["groups"]
    total_redundant = sum(
        group["redundant_logical_bytes"] for group in groups
    )
    lines = [
        "Mac Disk Guardian — exact duplicate inventory (read-only)",
        f"Minimum file size: {human_size(report['min_file_size_bytes'])}",
        f"Files considered: {report['stats']['files_considered']}",
        f"Groups found: {report['total_groups_found']} "
        f"(showing {len(groups)})",
        f"Redundant logical bytes in shown groups: {human_size(total_redundant)}",
        "No files were changed.",
        "",
    ]
    if not groups:
        lines.append("No exact duplicate groups matched the current thresholds.")
    for group in groups:
        lines.append(
            f"[{group['group_id']}] {group['file_count']} identical copies × "
            f"{human_size(group['size_bytes_each'])} — "
            f"redundant logical {human_size(group['redundant_logical_bytes'])}"
        )
        files = group["files"]
        for index, item in enumerate(files[:20], start=1):
            provider = item.get("cloud_provider") or "local"
            lines.append(
                f"  {index:>2}. {human_size(item['allocated_bytes']):>10} on disk  "
                f"{item['modified_at'][:10]}  {provider:<10}  {item['path']}"
            )
        if len(files) > 20:
            lines.append(f"  … {len(files) - 20} more copies in JSON")
        lines.append("")
    if groups:
        lines.append(
            "Choose a copy to keep in each group; nothing is selected or deleted automatically. "
            "Generated/dependency/VCS directories, hidden files, symlinks, and dataless cloud placeholders were skipped."
        )
    lines.extend(report.get("notes", []))
    return "\n".join(lines)


def render_cloud_text(report: dict[str, Any]) -> str:
    lines = [
        "Mac Disk Guardian — cloud local-copy inventory (read-only)",
        "No files were opened, downloaded, evicted, or modified.",
        "",
    ]
    if not report["providers"]:
        lines.append("No CloudStorage provider roots found.")
    for provider in report["providers"]:
        lines.append(
            f"{provider['name']}: local {provider['local_files']} files / "
            f"{human_size(provider['local_allocated_bytes'])} on disk; "
            f"already online-only {provider['dataless_files']} files / "
            f"{human_size(provider['dataless_logical_bytes'])} cloud-side logical"
        )
    if report["providers"]:
        lines.append("")
        lines.append("Largest locally materialized cloud files:")
        for item in report["local_files"][:25]:
            lines.append(
                f"  {human_size(item['allocated_bytes']):>10} on disk  "
                f"{item['modified_at'][:10]}  {item['provider']:<11}  "
                f"{item['path']}"
            )
        if report["local_files_total"] > 25:
            lines.append(
                f"  … {report['local_files_total'] - 25} more local files in JSON"
            )
        lines.append("")
        lines.append("Largest local groups (provider / folder):")
        for group in report["local_groups"][:20]:
            lines.append(
                f"  {human_size(group['local_allocated_bytes']):>10}  "
                f"{group['local_files']:>5} files  "
                f"{group['provider']} / {group['group']}"
            )
        lines.append("")
        lines.append(
            "To keep a file only in the cloud, verify the cloud copy and use the provider's "
            "'Remove download' / '释放本地空间' control. Never delete or move a CloudStorage "
            "file as a shortcut: sync can propagate that deletion to the cloud."
        )
    lines.extend(report.get("notes", []))
    return "\n".join(lines)
