# Mac Disk Guardian

[简体中文](README.zh-CN.md) | [English](README.md)

**A safety-first disk audit, duplicate/cloud inventory, and fixed-recipe cleanup skill for macOS.**

Mac Disk Guardian helps macOS users understand what is consuming disk space, locate large files, and clean selected developer caches through a reviewable, fingerprinted plan.

> **Safety first:** `scan` and `plan` are read-only. Only `apply --plan FILE --plan-id ID` changes files, and only through four reviewed recipes after the user has explicitly approved that exact plan. It never requires root privileges, never uses `sudo`, and does not upload data.

## What it does

- Audits 17 common macOS cache/data locations at **unlimited depth by default**, including Xcode, Homebrew, npm/pnpm/Yarn, pip/uv, CocoaPods, Gradle, Flutter, SwiftPM, Maven, Android, and Docker metadata.
- Reports both **allocated** and **logical** bytes, marks incomplete scans (`partial`), counts hard links once per scanned tree, and never follows symlinks.
- Scans a user-selected file or directory and reports the largest files and largest direct entries within bounded output.
- Lists exact duplicate groups across common user-content locations using size grouping plus local SHA-256, with every copy shown for the user to choose—not automatically deleted.
- Inventories Google Drive and Nutstore local copies versus online-only placeholders, without opening or downloading cloud placeholders.
- Ships a full-disk reconciliation playbook (APFS volumes, Data/`du` totals, TCC-protected residual) and an agent-workspace/project-copy audit procedure so a small fixed-cache result is not mistaken for the whole disk picture.
- Classifies each finding with risk (`low`/`medium`/`high`/`unknown`), handling (`cleanup_recipe`/`review_only`/`preserve`), owner, guidance, and an optional fixed `recipe_id`.
- Creates read-only cleanup plans with exact targets, a metadata fingerprint, consequences, recovery limits, and a content digest (`plan_id`).
- Executes cleanup only for a fixed allowlist of recipes: `xcode-derived-data`, `npm-cache-clean`, `pip-cache-purge`, and `homebrew-cleanup`.
- Ships a portable `SKILL.md` with progressive-disclosure references for AI agents, including DeepSeek Harness.

## Requirements

- Primary target: macOS
- Python 3.10+ (standard library only; no third-party dependencies)

## Quick start

```bash
git clone https://github.com/Junpgle/Mac-Disk-Guardian.git
cd Mac-Disk-Guardian
python3 scripts/disk_guardian.py scan
```

The original invocation style is preserved:

```bash
python3 scripts/disk_guardian.py
python3 scripts/disk_guardian.py --json
```

Scan a selected directory (metadata only) and list large files/direct entries:

```bash
python3 scripts/disk_guardian.py scan \
  --scan "$HOME/Library/Caches" \
  --top 15 \
  --min-size-mb 50
```

Export JSON:

```bash
python3 scripts/disk_guardian.py scan --json --output disk-report.json
```

`--output` refuses to write inside a scanned or cleanup path, refuses symlinks, and does not overwrite an existing file unless `--overwrite` is passed explicitly.

Run tests:

```bash
python3 -m unittest discover -s tests -v
```

## Read-only duplicate and cloud inventories

List exact duplicates (default: files at least 10 MiB in common user-content roots):

```bash
python3 scripts/disk_guardian.py duplicates --min-size-mb 10 --json
```

Use repeatable `--path` to choose specific roots, and `--max-groups 0` to include every group. Hidden files, generated build/dependency/VCS directories, bundles, symlinks, hard-linked aliases, and dataless cloud placeholders are skipped. The output shows each copy's path, modified time, allocation, and cloud/local marker; **the tool never picks a copy or deletes anything**.

Inventory Google Drive/Nutstore local materialization:

```bash
python3 scripts/disk_guardian.py cloud --json
```

`local_files` occupy local space; `dataless_files` are already online-only placeholders on macOS File Provider and are never opened or downloaded. Hidden provider internals (`.tmp`, `.Trash`, `.Encrypted`, `.shortcut-targets-by-id`) are excluded. To keep a file only in the cloud, verify the cloud copy and use the provider's own **Remove download** / **释放本地空间** control. Never delete or move a `~/Library/CloudStorage/...` file as a shortcut: sync can propagate the deletion to the cloud.

See [duplicate and cloud inventory details](references/duplicates-and-cloud.md) for scope, flags, fields, and safe provider actions.

## Full-disk reconciliation and agent project copies

A fixed-cache scan is not a whole-disk inventory: known developer caches can account for only a few GiB while most space is in installed apps, project builds, VMs, SDKs, cloud data, or TCC-protected locations. Use the [reconciliation playbook](references/reconciliation-playbook.md) to compare APFS container/volume consumption with layered `du` measurements, check snapshots explicitly, report the unattributed residual honestly, and classify installed software vs caches vs user data before suggesting any cleanup.

When the same project appears to exist in multiple AI-agent workspaces (`~/Documents/ChatGPT`, `~/Documents/Codex`, `~/Documents/antigravity`, or an IDE checkout), file overlap alone is not permission to delete a project. The [project-copy procedure](references/duplicates-and-cloud.md#project-level-copies-and-agent-working-folders) checks Git remotes, branches, commits, worktrees, untracked/modified files, and canonical ownership; guides the user to switch the working folder first; preserves fork-only/unique branch work; and only then allows removal of the exact old clone with explicit approval.

Agent state directories are not working checkouts: DSH sessions/attachments/runtimes, WorkBuddy logs and rollback snapshots, Doubao `sandbox_trash`, and OpenCode databases/internal snapshots can be large but do not contain a usable project to switch to. App-managed cleanup of those directories is separate and requires explicit approval; never delete them as “duplicate projects.”

## Safe cleanup workflow

List the fixed recipes available on this machine:

```bash
python3 scripts/disk_guardian.py recipes
```

Create a read-only plan and save it outside the target paths:

```bash
python3 scripts/disk_guardian.py plan \
  --recipe xcode-derived-data \
  --output plans/xcode-derived-data.json
```

Review the saved plan with the user. Only after they explicitly approve its exact `plan_id`:

```bash
python3 scripts/disk_guardian.py apply \
  --plan plans/xcode-derived-data.json \
  --plan-id PLAN_ID_FROM_PLAN \
  --json
```

Cleanup is never automatic. If files change between `plan` and `apply`, the plan is rejected as stale; generate, review, and approve a new plan. The `plan_id` digest detects accidental edits and enforces that the approved plan ID matches the saved plan, but it is not a cryptographic human signature—the approval boundary is the conversation and review.

### Fixed recipes in this version

| Recipe | Risk | What it does | Important consequence |
| --- | --- | --- | --- |
| `xcode-derived-data` | low | Removes only fingerprinted, non-symlink direct children of `~/Library/Developer/Xcode/DerivedData` | Quit Xcode first; the next build regenerates data and may be slower |
| `npm-cache-clean` | low | Runs `npm cache clean --force` pinned to `~/.npm` and measures `~/.npm/_cacache` | Future installs may need network; logs and `_npx` are not measured targets |
| `pip-cache-purge` | low | Runs pip's cache purge pinned to `~/Library/Caches/pip` | Future installs may re-download packages; environments are untouched |
| `homebrew-cleanup` | medium | Runs `brew cleanup --prune=all` with `HOMEBREW_CACHE` pinned | Homebrew may also remove outdated installed versions outside the measured cache |

See [fixed cleanup recipes](references/recipes.md) for exact behavior and why other findings are manual-only or preserved. The executor uses fixed argv with `shell=False`, no `sudo`, a timeout, no-follow directory descriptors for direct removal, and refuses root execution.

## Safety model

1. **Audit before action.** `scan` never removes, moves, truncates, or modifies files.
2. **No silent cleanup.** `plan` is read-only. `apply` requires a saved plan and matching `--plan-id`.
3. **Fixed allowlist, not arbitrary deletion.** Only reviewed recipes can execute. Unknown paths, `review_only` findings, and `preserve` findings are not executable through `apply`.
4. **Explain impact.** Each plan states exact targets or argv, estimated size, what creates the data, consequences, and recovery limits.
5. **Protect user data.** Archives, project sources, credentials, SSH/ADB keys, browser data, app databases, backups, local Maven artifacts, and Docker's managed disk image are preserved or require separate review—not routine cleanup.
6. **Verify freshness and boundaries.** Plans are regenerated at apply time; edited/stale plans fail closed. Symlink roots are refused, symlinked children are skipped, and direct removal does not follow links or cross filesystem boundaries.
7. **Report honestly.** `completed`, `partial`, and `failed` are distinct. Reclaimed bytes are measured target deltas or estimates, not a promise that Finder's free-space number will move by the same amount.
8. **Inventory is not authorization.** Exact duplicates stay listed until the user chooses a copy; cloud files stay untouched until the user uses the provider's online-only control. Neither command deletes, moves, syncs, or changes cloud availability.

See [the safety policy](references/safety-policy.md) for the full rules.

## AI agent integration

The repository is a portable skill directory: its root contains `SKILL.md` plus bundled scripts and references. Agents should resolve the absolute path of that directory and run its script from there without changing into a scanned folder.

### DeepSeek Harness

DeepSeek Harness's filesystem skill provider discovers a directory bundle at `~/.dsh/skills/<name>/SKILL.md` (user scope) or `<project>/.dsh/skills/<name>/SKILL.md` (project scope). Install this repository as `mac-disk-guardian`:

```bash
mkdir -p "$HOME/.dsh/skills"
git clone https://github.com/Junpgle/Mac-Disk-Guardian.git \
  "$HOME/.dsh/skills/mac-disk-guardian"
```

To use an existing checkout instead, link its absolute path:

```bash
mkdir -p "$HOME/.dsh/skills"
ln -s "/absolute/path/to/Mac-Disk-Guardian" \
  "$HOME/.dsh/skills/mac-disk-guardian"
```

The provider watches skill roots and reloads the catalog; a fresh session can confirm the loaded skill. The repository does not modify your DSH profile automatically.

The skill instructs agents to scan and summarize first, reconcile full-disk totals when cache findings do not explain them, list duplicate/cloud/project-copy candidates for user choice when asked, present an exact cleanup plan, wait for explicit approval of that plan ID, apply only then, and report partial/failed results honestly. It uses progressive disclosure: [SKILL.md](SKILL.md) is the entry point, with [safety policy](references/safety-policy.md), [recipes](references/recipes.md), [JSON schema](references/report-schema.md), [reconciliation playbook](references/reconciliation-playbook.md), and [duplicate/cloud/project-copy details](references/duplicates-and-cloud.md) loaded when needed.

## Supported areas

Detection is best-effort and based on common macOS paths. Missing directories are skipped; symlinks are not followed. The scanner does not assume every tool is installed.

| Area | Examples | Handling |
| --- | --- | --- |
| Xcode | DerivedData, Archives, DeviceSupport, CoreSimulator devices | DerivedData has a fixed recipe; Archives/DeviceSupport/simulators require review or preservation |
| Package managers | Homebrew, npm, pnpm, Yarn, pip, uv, CocoaPods | Homebrew/npm/pip have fixed recipes; others are review-only |
| Build tools | Gradle, Flutter, SwiftPM, Maven | Gradle/Flutter/SwiftPM review-only; Maven local repository preserve |
| Mobile / runtimes | Android user data, Docker Desktop disk image | Preserve; manage only through owning tools after separate review |
| General | User-selected files/directories and largest entries/files | Metadata-only audit; no automatic cleanup |
| Exact duplicates | Same-size candidates in user-content/cloud roots | Local SHA-256 groups listed for user choice; no deletion recipe |
| Cloud storage | Google Drive and Nutstore in `~/Library/CloudStorage` | Local vs dataless metadata inventory; provider UI is required to make files online-only |
| Reconciliation & agent workspaces | APFS/Data/`du` totals, TCC residual, AI-agent project folders vs app state | Read-only procedure guidance; project deletion requires workspace switch, branch preservation, and explicit approval |

## Limitations

- Directory sizes are estimates from metadata readable by the current user. Protected locations can produce `partial`/`unreadable` results; the tool deliberately does not request elevated access.
- APFS snapshots, purgeable space, cloud placeholders, compression, clones, and deduplication can make both logical and allocated byte totals differ from Storage Settings or actual reclaimable space.
- Default traversal is unlimited for accuracy. Very large trees may take longer; use `--max-depth` only when you accept the explicitly reported truncation.
- Docker storage is managed by Docker Desktop. This tool reports the disk-image metadata and never prunes images, containers, volumes, or the disk image.
- The fixed executor is intentionally small. Manual cleanup suggestions are not executable through `apply`; adding a new recipe requires code, tests, and safety review.
- Duplicate detection is bounded by the selected roots, threshold, and exclusions (hidden/generated/dependency/VCS content and dataless placeholders are skipped). It performs local hashing, so very large scans can be slower; it does not decide which copy is authoritative.
- Cloud inventory is a point-in-time snapshot; providers may hydrate or evict files between scans. It does not change sync mode or availability.
- Full-disk reconciliation and project-copy audits are procedural guidance, not automatic commands; TCC-protected data may remain unattributed until the user grants Full Disk Access or checks Storage settings. No automatic project-directory deletion recipe exists in this version.

## Contributing

Issues and pull requests are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md). Keep scans and plans read-only; any new recipe needs tests for its target boundary, stale/tampered plans, symlinks, and failure reporting.

## License

MIT. See [LICENSE](LICENSE).
