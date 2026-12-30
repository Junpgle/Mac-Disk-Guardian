# JSON report and plan schema

All JSON outputs use `schema_version: 2` in this release. Timestamps are UTC strings. Fields may be extended in later releases; consumers should check `schema_version`.

## Scan: `mode: "read-only"`

Top-level fields:

- `tool`, `tool_version`, `command: "scan"`, `generated_at`
- `no_changes_made: true`
- `platform`: system and Python version strings
- `filesystem`: volume anchor `path`, `total_bytes`, `used_bytes`, `free_bytes` (values may be `null` with `error` if unavailable)
- `max_depth`: `null` means unlimited; a number is an explicit cap
- `findings`: sorted largest on-disk size first
- `custom_scan`: `null` for a known-cache audit, otherwise:
  - `path`, `max_depth`, `top`, `min_file_size_bytes`
  - `large_files`: bounded list of `{path, size_bytes, allocated_bytes}`
  - `largest_entries`: bounded direct children with `{path, kind, size_bytes, allocated_bytes, files}`
- `note`: methodology and limitations

Each finding contains:

- `label`, `path`, `exists`, `kind`, `status`
- `status`: `ok`, `partial`, `missing`, `unreadable`, `symlink_skipped`, or `unsupported`
- `size_bytes` (sum of file lengths), `allocated_bytes` (filesystem allocation blocks), `files`
- `unreadable_entries`, `depth_limited_entries`, `symlinks_skipped`
- `category`, `owner`, `risk` (`low`/`medium`/`high`/`unknown`)
- `disposition`: `cleanup_recipe`, `review_only`, or `preserve`
- `recipe_id`: fixed recipe ID or `null`
- `guidance`: explanation for an operator/agent

Hard-linked files are counted once per scanned tree. `partial` means totals are incomplete. Symlinks are never followed. APFS metadata can make both size values differ from reclaimable space.

## Duplicate inventory: `command: "duplicates", mode: "read-only"`

Created by `duplicates`; it lists candidates and never deletes.

- `roots`, `roots_missing`, `roots_skipped`: selected scan roots and skips
- `min_file_size_bytes`, `max_groups`
- `stats`: `files_seen`, `files_considered`, `files_below_min_size`, `dataless_skipped`, `hardlinks_skipped`, `unreadable`, `hash_skipped`, `bytes_hashed`
- `total_groups_found`, `groups_truncated`, `groups`
- Each group:
  - `group_id` (`dup-` prefix), full `sha256`, `file_count`
  - `size_bytes_each`, `total_logical_bytes`, `redundant_logical_bytes` (assumes one copy kept), `allocated_total_bytes`
  - `files`: each has `path`, `allocated_bytes`, `size_bytes`, `modified_at`, and `cloud_provider` (`Google Drive`, `坚果云`, other provider name, or `null`)
- `notes`: matching, exclusion, and safety limits

Files are grouped by size then matching full local SHA-256. Hidden files/directories, generated build/dependency/VCS directories, bundles, symlinks, hard-linked aliases, files below the threshold, and `dataless` cloud placeholders are excluded. `bytes_hashed` is local read volume, not file content output.

## Cloud inventory: `command: "cloud", mode: "read-only"`

Metadata-only snapshot; no cloud file is opened, downloaded, evicted, or modified.

- `cloud_root`
- `providers`: each has `name`, `root`, `files_total`, `local_files`, `dataless_files`, `local_allocated_bytes`, `local_logical_bytes`, `dataless_logical_bytes`, `unreadable_entries`
- `local_files_total`, `local_files_truncated`, `local_files`
- Each local file has `path`, `provider`, `group`, `allocated_bytes`, `size_bytes`, `modified_at`
- `local_groups`: `provider`, `group`, `local_files`, `local_allocated_bytes`, `local_logical_bytes`
- `notes`: placeholder semantics and provider-safe actions

`dataless_files` carry macOS `SF_DATALESS` (`0x40000000`): they are already online-only placeholders and are not opened or downloaded. `dataless_logical_bytes` is cloud-side length, not local usage. Hidden provider internals (`.tmp`, `.Trash`, `.Encrypted`, `.shortcut-targets-by-id`) and hidden files/directories are skipped. `local_groups` uses a display grouping of up to three path components after provider-specific prefixes; it is not a cleanup boundary.

Use `--top 0` to include all materialized files. Values are a point-in-time snapshot; providers can hydrate or evict files between scans.

## Cleanup plan: `mode: "cleanup-plan"`

Created by `plan` and saved with `--output`. Planning is read-only.

- `plan_id`: 16-hex-character SHA-256 prefix over the plan without `plan_id`
- `created_at`: informational; excluded when comparing a saved plan to the regenerated plan
- `tool`, `tool_version`, `command: "plan"`
- `no_changes_made: true`
- `recipe_id`, `title`, `risk`, `owner`, `summary`
- `targets`: one entry per exact target:
  - `path`, `kind`, `fingerprint`
  - `size_bytes`, `allocated_bytes`, `files`, `directories`, `symlinks`
  - `fingerprint` is a metadata digest (`sha256:...`) of path names, types, inode/device, mode, link count, size, and mtime/ctime; it is not a content hash
- `estimated_reclaimable_bytes`, `logical_bytes`, `estimate_note`
- `action`:
  - `{type: "remove_children", root, target_count}` for direct-child removal
  - `{type: "run_command", argv, cwd, env}` for a fixed official-tool command; `argv` is an array, not a shell string, and `env` contains only plan-time overrides
- `command`: `null` for direct removal, otherwise the same argv/cwd/env object
- `consequences`: list of user-visible effects
- `recovery`: recovery limits
- `protected_paths`: paths that reports must not be written into
- `skipped`: optional counts of symlink/special direct children skipped
- `plan_integrity`, `approval_instruction`: operator guidance

The supplied plan is not trusted as an executable specification. `apply` validates the digest and `--plan-id`, rebuilds a fresh plan for the fixed recipe, and compares every stable field before doing anything.

## Cleanup result: `mode: "cleanup-result"`

Returned by `apply` with exit code 0 only when `status` is `completed`. Any partial/failed result returns nonzero.

- `recipe_id`, `plan_id`, `generated_at`
- `status`: `completed`, `partial`, or `failed`
- `changed`: whether observed target state changed
- `reclaimed_allocated_bytes`, `reclaimed_logical_bytes`: removed-target sums or before/after command-target delta, never a promise about free-space increase
- `removed_targets`, `failed_targets`: absolute path lists
- `command`: argv for command recipes, otherwise `null`
- `exit_code`: tool exit code or `null`
- `stdout`, `stderr`: bounded tool output (truncated with a marker)
- `error`: error message or `null`
- `note`: measurement and recovery caveat; may add a no-change note after a successful command

For direct removal, reclaimed totals sum only fully removed targets. For command recipes, totals measure the pinned target before and after; tools may have other documented effects (notably Homebrew old-version cleanup).
