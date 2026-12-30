# Safety Policy

Mac Disk Guardian separates **auditing**, **planning**, and **execution**. The default is read-only, and execution is restricted to reviewed recipes rather than arbitrary paths or commands.

## Allowed without cleanup approval

- Read filesystem capacity and metadata.
- Measure known cache locations or one path explicitly selected by the user.
- List the largest files and direct entries in a user-selected path.
- Generate a report or a cleanup plan at a path explicitly selected by the user, subject to the output guards below.
- List fixed recipes and their availability.
- Inspect a known cache with `plan`, which fingerprints targets without changing them.
- List exact duplicate groups for user-selected content roots by reading eligible files locally to compute SHA-256; file contents are never printed or uploaded.
- Read CloudStorage file metadata and macOS `dataless` flags to inventory local versus already online-only files. Dataless placeholders are never opened, hashed, or caused to download.

## Not allowed without a separately approved plan

- Delete, move, rename, truncate, or overwrite scanned files.
- Run cleanup or prune commands, including package-manager commands.
- Change permissions or ownership.
- Disable system services or background processes.
- Modify APFS snapshots, local Time Machine backups, or system-managed storage.
- Inspect file contents or secrets, or upload directory listings or reports.
- Automatically choose or delete one of several duplicate copies.
- Delete, move, rename, or truncate files under `~/Library/CloudStorage` to free local space, or change provider sync/availability settings.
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

## Duplicate and cloud handling

`duplicates` and `cloud` are inventories, not cleanup authorizations:

- **User chooses duplicates.** Show every copy in a group, including location, size, modified time, and cloud/local status. The user decides which copy is authoritative and which (if any) to remove. Copies in a synced Google Drive folder, a working tree, or a backup directory may have different roles even when their content hash is equal.
- **No automatic duplicate deletion in this version.** If a future executor is added, it needs a separately approved, fingerprinted plan naming the exact selected path(s); it must revalidate that at least one verified copy remains and must refuse symlinks, CloudStorage paths, and dataless placeholders. A generic “delete duplicates” is not approval for a particular copy.
- **Cloud-only means provider eviction, not file deletion.** Use the provider's own Remove download / 释放本地空间 control only after verifying the cloud copy is available in the provider UI/web. Do not delete, move, or truncate `~/Library/CloudStorage/...` files, and never target them with `apply`: the sync client may propagate the deletion to the cloud.
- **Clarify deletion vs eviction wording.** Requests such as “Drive delete copy” are ambiguous: they can mean deleting the cloud copy or only removing its local download. Ask before acting unless the user has explicitly said “keep the cloud copy / remove local download only” or “delete the cloud copy.” Never assume cloud deletion from a terse phrase.
- **Recover CloudStorage mistakes carefully.** If a synced file was accidentally unlinked while the intent was only to remove its download, stop other operations and check the provider's `.Trash` for a recoverable copy. Restore only after verifying exact identity/content (hash when possible); never empty provider trash, and report the mistake and final state honestly.
- **Do not silently change sync mode.** Mirror/Stream settings affect an entire provider root and can change download/eviction behavior beyond the files the user selected. Explain the tradeoff and let the user change it in the provider UI.
- **Cloud inventories are snapshots.** Providers may hydrate or evict files between scans, and hidden files/internals are excluded. Report these limits rather than claiming the snapshot is exact.

## Batch, project and sandbox safeguards

- **Literal expansion of example-based approvals.** If the user says “do the same for every three-copy group,” include only groups that match that exact shape. Four-/five-copy variants are outside scope; list them separately and ask. Do not quietly widen a batch because the extra copies look similar.
- **Name the keeper.** When the user says “keep only one” but does not choose which copy, either ask or state a deterministic safe keeper (for example, the newest timestamp—not the oldest) and confirm the exact target list before deleting. A fixed plan and manifest should record which copy was kept.
- **Preflight the whole batch before the first deletion.** Verify every target exists, is a regular file (not a symlink), matches the recorded hash/identity, and that the keeper copy still exists and verifies. Only then delete. Afterward verify all targets are gone, all keepers remain, and write a manifest with the result. Stop and report partial failure rather than retrying blindly.
- **Manual ad-hoc actions are exact and outside `apply`.** Duplicate removal, project retirement, and app trash cleanup do not use the fixed `apply` executor in this version. They require explicit user selection of exact targets, the same preflight/keeper/manifest discipline, and never target CloudStorage by unlink/trash or use broad `rm`. `apply` remains limited to its reviewed recipes.
- **Project copies: switch, preserve, then delete.** Whole project directories need the canonical-repository and Git-branch checks in `duplicates-and-cloud.md`. An AI workspace can reference the same canonical repo without holding a copy; state directories (`~/.dsh`, `~/.workbuddy`, `~/.doubao/sandbox_trash`, `~/.local/share/opencode` snapshots/db, etc.) are not working checkouts. Do not delete them as duplicate projects.
- **Sandbox error ≠ completed cleanup.** If `workspace-write` returns `Operation not permitted`, record that zero targets were changed. Only retry the exact approved operation with user-approved wider access; never use `sudo`, ask for admin rights, or silently change permissions. If a report must be written and the target is inside a scanned root, write it to a safe outside location first and copy the finished report intentionally.
- **Unattributed disk usage is not cleanup authorization.** Follow `reconciliation-playbook.md`; label TCC-protected or otherwise unmeasured space as unresolved, not freeable. Do not use `sudo` or permission changes to fill the accounting gap.

## Recovery and reporting

Cleanup does not move files to Trash and should be treated as irreversible. Regenerable caches may cause re-downloads, re-indexing, slower builds, or temporary offline limitations. Do not promise that deleted data can be recovered.

`estimated_reclaimable_bytes` is an estimate based on file allocation metadata. `apply` reports observed target deltas, but actual free space can differ because of APFS snapshots, clones, shared blocks, compression, or purgeable space. Never promise that Finder's free-space figure will increase by the same amount.

Reports and plans contain local paths. Treat them as private, avoid uploading them, and redact before sharing. If permission or sandbox restrictions block an operation, report the block rather than bypassing it.

## Adding a recipe

New recipes are a code and safety change, not a runtime configuration option. A recipe needs a fixed allowlisted target, an explicit strategy, consequences and recovery text, an estimate note, and tests for stale/tampered plans, symlinks, failure reporting, and the intended target boundary. Never add a recipe by editing the tool during a user's cleanup request.
