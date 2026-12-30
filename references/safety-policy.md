# Safety Policy

Mac Disk Guardian is an auditing tool, not an autonomous deletion tool.

## Allowed by default

- Read filesystem capacity and metadata.
- List known cache directories.
- Calculate approximate directory sizes.
- Identify large files in a path explicitly selected by the user.
- Generate a report file at a path explicitly selected by the user.

## Not allowed by default

- Delete, move, rename, truncate, or overwrite scanned files.
- Run cleanup or prune commands.
- Change permissions or ownership.
- Disable system services or background processes.
- Modify APFS snapshots, local Time Machine backups, or system-managed storage.
- Inspect secrets or upload directory listings to remote services.

## Risk classification

| Risk | Meaning | Default handling |
| --- | --- | --- |
| Low | Clearly regenerable cache with a documented owner-managed cleanup flow | Explain; do not execute |
| Medium | App-managed data that may require re-download, re-indexing, or sign-in | Explain consequences and ask |
| High | Personal, project, application state, backup, or system data | Preserve |
| Unknown | Purpose or ownership cannot be established | Preserve |

## Approval requirements for any future executor

A cleanup feature must:
1. Show exact absolute paths and estimated sizes.
2. Explain what creates the data and what happens after removal.
3. Offer a dry-run preview.
4. Require explicit, separate approval for each cleanup category.
5. Re-check that the target path has not changed since approval.
6. Refuse paths outside the approved target set.
7. Never follow symlinks during deletion.
8. Log what was changed without collecting unrelated personal data.
9. Provide a recovery warning; do not promise recovery is possible.

A generic confirmation such as "clean everything" is not sufficient authorization for unknown or high-risk paths.
