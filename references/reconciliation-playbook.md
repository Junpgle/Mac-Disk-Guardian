# Full-disk reconciliation playbook

Use this when a fixed-cache `scan` explains only a small part of used space, when the user asks “where is the big space actually going?”, or when storage is nearly full. A cache-candidate audit is **not** a whole-disk inventory: it can show only a few GiB on a disk with hundreds of GiB used.

All steps below are read-only. Do not use them as authorization to delete an application, VM, project, cloud file, or protected directory.

## 1. Establish the accounting baseline

Start from the filesystem's own numbers, not from a directory sum:

```bash
df -h / /System/Volumes/Data
diskutil info /System/Volumes/Data
diskutil apfs list
diskutil list
tmutil listlocalsnapshots /
```

Useful distinctions:

- A macOS APFS container can contain separate volumes for the sealed system, Data, Preboot, Recovery, and VM. `df` on `/` or Data alone does not show the whole container. Sum the consumed volumes and compare with “Capacity In Use By Volumes”.
- `diskutil apfs list` shows volume capacity consumed; `diskutil apfs listSnapshots <volume-device>` checks a specific volume. Do not assume snapshots are responsible for unexplained space—inspect first.
- Synthesized APFS volumes backed by a disk image (for example simulator runtimes) are not automatically separate physical consumption. State the evidence and avoid adding them blindly to the folder totals.
- `df` available bytes, container free bytes, purgeable space, snapshots, and Finder's displayed free space can differ. Never promise that deleting N GiB of files increases a particular free-space number by N GiB.

## 2. Measure accessible data in layers

Use allocated blocks (`du -x -k`) and drill from broad to specific:

```bash
du -x -k -d 1 /System/Volumes/Data 2> /safe/path/data-du.err | sort -nr
du -x -k -d 2 "$HOME" 2> /safe/path/home-du.err | sort -nr
du -x -k -d 1 "$HOME/Library" 2>/dev/null | sort -nr
```

`-x` stays on one filesystem; `-k` reports KiB (divide by 1,048,576 for GiB). Record stderr separately; a missing error log makes an undercount look like a clean total. Drill into the top one or two levels only as needed, not into every leaf.

Typical large consumers to classify, not just measure:

| Area | What it may really be | Default stance |
| --- | --- | --- |
| `/Applications` | Installed applications and their bundled resources | Not cache; uninstall only by user decision |
| `~/Library/Application Support`, `~/Library/Caches`, `~/Library/Developer` | App data, caches, SDKs, Xcode/CoreSimulator data | Per-owner review; caches need app-specific handling |
| `~/Library/CloudStorage` | Google Drive / Nutstore user files or online-only placeholders | Provider UI for availability; never delete/move to evict |
| `~/Library/Android/sdk`, `~/.gradle`, `~/.pub-cache`, `~/.ollama`, Flutter/SwiftPM/Maven caches | SDKs, package stores, local models, dependency caches | May be regenerable but can cost downloads/rebuilds; not routine deletion |
| Project directories (`.dart_tool`, `build`, `.venv`, `node_modules`) | Generated or dependency files living inside a project | Confirm project ownership; project-level cleanup is separate |
| `~/Parallels/*.pvm`, VM disk images | User virtual machines and their data | Preserve unless the user explicitly removes or owns a VM |
| `/opt/homebrew/Caskroom`, `/opt/homebrew/Cellar` | Installed Homebrew packages, including large SDK installers | Installed software, not automatic cache |
| `/System/Volumes/Data/System`, `/private/var`, `/private/tmp` | System-managed assets, VM/swap, logs, temporary working data | Do not manually delete system areas; consider only user-owned leftovers after review |

Also check the user's actual work: repositories, editor projects, downloads, movies/music, and CloudStorage can be far larger than all “cache” folders combined. Report the top concrete paths with sizes and ownership, not just category labels.

## 3. Reconcile the residual

Calculate the gap explicitly:

```text
APFS Data volume consumed − accessible du measured bytes = unattributed residual
```

Label the result **unattributed**, not “free”, “garbage”, or “snapshots”. Before blaming it:

1. Check snapshot commands and report what they actually returned.
2. Inspect the `du` error log. Common unmeasured locations on macOS include Photos Library, browser profiles, CloudDocs/FileProvider, Mail/Messages, Safari, and parts of `~/Library/Containers` and `~/Library/Group Containers`. They are protected by macOS privacy controls (TCC).
3. A sandbox escalation is not a Full Disk Access grant. If these paths still return `Operation not permitted`, do not try `sudo`, permission changes, or another bypass. Tell the user that splitting the residual requires Full Disk Access for the running app/terminal or checking Storage in System Settings.
4. Residuals can also include APFS metadata, clones/shared blocks, compression, or purgeable space; do not attribute the whole gap to one unverified cause.

If you cannot inspect a protected path, state its innocence/guilt is unknown. A small `~/.Trash` directory or empty snapshot list is evidence, but absence of permission is not evidence of large hidden files.

## 4. Report the reconciliation clearly

A useful answer has two levels:

1. **Container/volume table:** capacity, consumed by each APFS volume, container free, and the Data-volume residual.
2. **Actionable user-space table:** the largest accessible directories and what they are—installed apps, app data, SDKs, generated project output, VM, cloud data, or protected/unresolved.

Include:

- GiB (allocated) and, where useful, logical size; avoid mixing decimal GB and GiB without saying so.
- Exact paths for the top items.
- Which totals are measured, which are TCC-blind, and which are estimates.
- At least one sentence explaining why the earlier fixed-cache report was not the whole answer.

End with the boundary: if the user wants cleanup, move to an exact plan for a specific target; do not treat “biggest folder” as permission to delete it.

## 5. Turn findings into safe next steps

- **Installed apps:** explain that uninstalling unused apps is the lever; do not silently remove apps or their support data.
- **VM images:** explain that removing the VM deletes its state; keep it unless explicitly selected.
- **Project build output:** inspect project ownership and regenerate cost; use the project-copy workflow when the whole repository is duplicated.
- **Cloud files:** use provider Remove download / 释放本地空间 after confirming the cloud copy; never delete CloudStorage paths to save local space.
- **File duplicates:** list exact groups for the user (see `duplicates-and-cloud.md`); never auto-pick a copy.
- **Protected/system areas:** report the limitation; do not request admin rights for routine audits.
- **Exact cleanup only:** fixed recipes go through `plan` and approved `apply`. Ad-hoc duplicates/project copies require separate exact confirmation and preflight checks; this version has no delete recipe for them.

## 6. Common analysis mistakes

- Trusting a default depth limit: truncated scans undercount and may hide depth-limited entries; prefer unlimited depth and report `partial`.
- Treating `du`/`size_bytes` as freeable space: APFS clones, snapshots, compression, shared blocks, and deduplication break that equivalence.
- Stopping after known cache candidates: they may be only 1–5% of a large used disk.
- Treating a provider's hidden cache as user data or vice versa: `.tmp`/`.Trash` in CloudStorage are provider-managed; user files and dataless placeholders need separate handling.
- Assuming a project is duplicated because one file matches: compare project identity, Git state, and file-level overlap as described in `duplicates-and-cloud.md`.
- Assuming “Drive delete copy” means “remove local download”: ask which semantics is intended. Removing a local download keeps the cloud file; deleting a synced cloud file is a different, destructive action.
