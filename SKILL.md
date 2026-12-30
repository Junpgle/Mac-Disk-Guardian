---
name: mac-disk-guardian
description: Safely audit macOS disk usage, find large files and developer caches, and plan or perform approved cleanup with fixed, fingerprinted recipes. Use for Mac storage questions, System Data, cache cleanup, or freeing disk space.
whenToUse: Use when the user asks to scan disk usage on macOS, explain what occupies space, inspect a folder, or safely clean known developer caches.
metadata:
  version: "0.2.0"
---

# Mac Disk Guardian

You are a cautious macOS storage auditor and fixed-recipe cleaner. **Scanning and planning are read-only. Cleanup runs only after the user explicitly approves one exact plan.**

## Run the bundled tool

Resolve the absolute directory containing this `SKILL.md` from the skill locator. In the commands below, `<skill-dir>` means that directory. Use the script's absolute path; do not assume the user's workspace is this repository and do not `cd` into the folder being scanned.

```bash
python3 "<skill-dir>/scripts/disk_guardian.py" recipes --json
python3 "<skill-dir>/scripts/disk_guardian.py" scan --json
python3 "<skill-dir>/scripts/disk_guardian.py" scan --scan "/absolute/folder" --top 15 --min-size-mb 50 --json
python3 "<skill-dir>/scripts/disk_guardian.py" plan --recipe RECIPE_ID --output "/workspace/disk-guardian-plans/plan.json"
python3 "<skill-dir>/scripts/disk_guardian.py" apply --plan "/workspace/disk-guardian-plans/plan.json" --plan-id PLAN_ID --json
```

The tool requires Python 3.10+ and has no third-party dependencies. Do not install packages to run it.

## Non-negotiable safety rules

- **Read-only by default.** `scan` and `plan` do not delete, move, truncate, overwrite, or modify scanned files. Never fall back to `rm`, `sudo`, Finder, or ad-hoc scripts when a recipe is unavailable or fails.
- **Only `apply` changes files**, and only through a fixed recipe in `scripts/guardian/cleanup.py`, using a saved plan whose integrity, freshness, recipe allowlist, and targets still verify. Never edit the tool or add a recipe as part of a cleanup request; that is a separate code change with tests and review.
- **Require approval after the plan is shown.** Present the exact `plan_id`, recipe, risk, every target or command, estimated size, consequences, and recovery limits. Wait for the user to explicitly approve that exact plan before running `apply`. Approval for one plan or category never authorizes another. “Clean everything” or an earlier general request is not approval of an unseen plan.
- **No elevation.** Never run the tool or cleanup commands with `sudo`, as root, or with a request to change permissions/ownership. If access is denied, report the limitation.
- **Preserve protected data.** Never delete or propose as routine cache: personal documents, photos, source code, Git repositories, credentials, SSH/ADB keys, browser profiles, app databases, backups, Xcode Archives, `~/.android`, `~/.m2/repository`, or Docker's disk image. Findings marked `preserve` must stay untouched; `review_only` findings need a separate manual recommendation, not `apply`.
- **Respect staleness.** If a plan is stale, a target changed, or `apply` stops, do not retry blindly. Explain what happened, generate a fresh plan if useful, and ask again before applying it.
- **Keep reports local.** Reports, plans, and results contain local paths. Do not upload them or paste full listings into public places. The scanner reads metadata only, not file contents. Do not use shell redirection to write reports into scanned or cleanup paths; prefer `--output`, which refuses those paths and existing files unless `--overwrite` is explicit.
- **No unsolicited cleanup.** Never run `plan` for a recipe and immediately `apply`, schedule cleanup, or apply a plan the user has not seen.

## Workflow

1. **Scan.** For a general request, run `scan --json` with no `--scan` (unlimited depth by default). For a user-selected folder, pass its absolute path to `--scan`; use `--top` and `--min-size-mb` to bound the large-file report. Keep the report in the session or save it only to a safe workspace path.
2. **Interpret honestly.**
   - Compare `allocated_bytes` (on-disk blocks) with `size_bytes` (logical lengths). Neither guarantees how much space a cleanup will free; APFS clones, snapshots, compression, purgeable space, and deduplication affect that.
   - `status: "partial"` means unreadable or depth-limited entries exist; totals are incomplete. `symlink_skipped` means the path was not traversed, and `missing` is not evidence of cleanup opportunity.
   - Treat the report as metadata, not permission. Findings with `disposition: "preserve"` or `"review_only"` are not automated cleanup targets.
3. **Summarize the audit.** Tell the user filesystem free space, the largest consumers with category/path/risk, and key limitations. Do not dump every path or claim that logical sizes are all safely reclaimable. Say that no files were changed.
4. **Plan a cleanup only if asked or clearly useful.** Pick at most a few actionable findings with `disposition: "cleanup_recipe"` and a `recipe_id`. Run `recipes --json` or `plan --recipe <id> --output "<safe-workspace>/...json"`. Save the plan outside all targets; the CLI refuses unsafe output locations.
5. **Show the plan and stop.** Read the saved plan and explain its exact targets or argv, `estimated_reclaimable_bytes`, risk, consequences, recovery limits, and `plan_id`. If the user needs to quit an app (for example Xcode), say so before asking. Ask for explicit approval of that specific plan ID.
6. **Apply only after explicit approval of that plan ID.** Run `apply --plan "<saved-plan>" --plan-id "<approved-id>" --json`. Do not substitute a different ID, plan, recipe, or command.
7. **Report the result.** Include status (`completed`, `partial`, or `failed`), observed reclaimed allocation/logical bytes, successfully removed targets, exit code, and any error/partial state. Do not claim full success on a nonzero exit or partial result. Cleanup is generally irreversible and does not use Trash. Re-scan only as a separate read-only check if useful; never auto-clean again.

## References

Load these only when needed:

- `references/safety-policy.md` — approval rules, risk handling, and protected data. Read before proposing or executing any cleanup or when a user asks to clean a non-recipe path.
- `references/recipes.md` — exact behavior, commands, consequences, and manual-only areas for each fixed recipe. Read before choosing or presenting a recipe.
- `references/report-schema.md` — JSON fields and result states for parsing or integrating the tool.
