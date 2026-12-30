# Safety Policy

Mac Disk Guardian separates **auditing**, **planning**, and **execution**. The default is read-only, and execution is restricted to reviewed recipes rather than arbitrary paths or commands.

## Allowed without cleanup approval

- Read filesystem capacity and metadata.
- Measure known cache locations or one path explicitly selected by the user.
- List the largest files and direct entries in a user-selected path.
- Generate a report or a cleanup plan at a path explicitly selected by the user, subject to the output guards below.
- List fixed recipes and their availability.
- Inspect a known cache with `plan`, which fingerprints targets without changing them.

## Not allowed without a separately approved plan

- Delete, move, rename, truncate, or overwrite scanned files.
- Run cleanup or prune commands, including package-manager commands.
- Change permissions or ownership.
- Disable system services or background processes.
- Modify APFS snapshots, local Time Machine backups, or system-managed storage.
- Inspect file contents or secrets, or upload directory listings or reports.
- Run as root or request administrator privileges.

## Risk classification

| Risk | Meaning | Default handling |
| --- | --- | --- |
| Low | Regenerable cache with a reviewed fixed cleanup recipe | Explain consequence; plan; execute only after explicit approval of that plan |
| Medium | Regenerable or application-managed data with extra effects, time cost, or configuration sensitivity | Explain consequences and broader effects; plan; execute only after explicit approval |
| High | Personal, project, release, credential, backup, or system data | Preserve; never routine cleanup |
| Unknown | Purpose or ownership cannot be established | Preserve or review manually; never `apply` |

The audit report adds a `disposition` to each finding:

- `cleanup_recipe`: a fixed recipe exists for that path.
- `review_only`: potentially reclaimable, but not automated by this version. Explain the manual tradeoff; do not run it through `apply`.
- `preserve`: protect by default; even the user asking for “more space” does not override this without a specific, separately understood action.

## Approval requirements for cleanup

Every `apply` must satisfy all of these conditions:

1. The user has seen the exact saved plan: recipe, risk, targets or argv, estimated size, consequences, recovery warning, and `plan_id`.
2. The user explicitly approves that `plan_id`. A generic “clean everything”, approval of a different plan, or assumed consent is insufficient.
3. The plan was created by `plan` for a recipe in the fixed allowlist. The `plan_id` is checked as a content digest, and the plan is regenerated at apply time; edited or stale plans are refused.
4. The tool is not running as root; no `sudo` is used.
5. Every target still matches its recorded metadata fingerprint. For direct deletion, each target must be a direct child of the allowlisted root. Symlinked roots are refused and symlinked children are skipped. Deletion uses no-follow directory descriptors and does not cross filesystem boundaries.
6. Command recipes use a fixed executable plus fixed arguments, no shell, a pinned cache target and working directory, and a timeout. They are not arbitrary user commands.
7. Output reports/plans/results are not written inside scanned or cleanup paths, do not follow symlinks, and do not overwrite existing files without explicit `--overwrite`.

If any check fails, nothing is intentionally changed by that check. If execution is interrupted partway through direct removal, the result is reported as `partial` with the removed and failed targets; do not hide that state.

## Recovery and reporting

Cleanup does not move files to Trash and should be treated as irreversible. Regenerable caches may cause re-downloads, re-indexing, slower builds, or temporary offline limitations. Do not promise that deleted data can be recovered.

`estimated_reclaimable_bytes` is an estimate based on file allocation metadata. `apply` reports observed target deltas, but actual free space can differ because of APFS snapshots, clones, shared blocks, compression, or purgeable space. Never promise that Finder's free-space figure will increase by the same amount.

Reports and plans contain local paths. Treat them as private, avoid uploading them, and redact before sharing. If permission or sandbox restrictions block an operation, report the block rather than bypassing it.

## Adding a recipe

New recipes are a code and safety change, not a runtime configuration option. A recipe needs a fixed allowlisted target, an explicit strategy, consequences and recovery text, an estimate note, and tests for stale/tampered plans, symlinks, failure reporting, and the intended target boundary. Never add a recipe by editing the tool during a user's cleanup request.
