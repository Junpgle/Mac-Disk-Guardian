# Duplicate and cloud-local inventories

These are read-only discovery tools, not deletion commands. They exist so a user can choose what to remove or make online-only after seeing exact paths and sizes.

## `duplicates`

```bash
python3 scripts/disk_guardian.py duplicates --min-size-mb 10 --json
python3 scripts/disk_guardian.py duplicates --path ~/Downloads --path ~/Documents --min-size-mb 1
```

- **Default roots:** `Downloads`, `Desktop`, `Documents`, `Pictures`, `Music`, `Movies`, `StudioProjects`, `PycharmProjects`, `WebstormProjects`, `CLionProjects`, `develop`, `Library/Parallels/Downloads`, and `Library/CloudStorage`.
- **Matching:** files are grouped by size, then hashed locally with full SHA-256 only for same-size candidates. A group is exact content equality. No external hashing or upload occurs.
- **Minimum size:** default 10 MiB; `--min-size-mb` changes it. Lower thresholds may produce many small-file groups.
- **Skipped:** hidden files/directories, generated build/dependency/VCS folders (`node_modules`, `build`, `dist`, `.git`, `.dart_tool`, `DerivedData`, `JianyingPro`, etc.), bundle/package directories (`.app`, `.photoslibrary`, `.musiclibrary`, `.pvm`, `.xcarchive`, …), symlinks, hard-linked aliases (same inode), dataless cloud placeholders, and files below the threshold. Explicit `--path` roots still obey the hidden/generated rules inside them.
- **Output:** groups contain `group_id`, full SHA-256, one-copy size, count, redundant logical bytes, allocated total, and per-copy path/allocated bytes/modified time/cloud provider. `--max-groups 0` includes all groups; larger thresholds can be requested.
- **Interpretation:** `redundant_logical_bytes` assumes one copy is kept; it is not a promise of freed filesystem space. Copies of course materials in Google Drive and a project may be intentional backups or working copies. The tool does not choose which copy is authoritative. Check that the selected deletion candidate is not the only usable copy or a working tree with uncommitted changes.
- **Output safety:** reports cannot be written inside a scanned root; use `--output` with a safe path outside the roots (for example a temporary directory). If the desired workspace is nested under a scanned root, write the report outside first and copy the finished report deliberately.

This version has no duplicate-deletion recipe. If a future executor is added, it must require an explicit selected path, revalidate its content hash and the presence of at least one verified remaining copy, refuse symlinks/cloud placeholders, and show a fingerprinted plan before approval.

## `cloud`

```bash
python3 scripts/disk_guardian.py cloud --json
python3 scripts/disk_guardian.py cloud --top 0 --json --output /tmp/cloud-inventory.json
```

`cloud` inventories `~/Library/CloudStorage` provider roots:

| Provider | Root prefix | Notes |
| --- | --- | --- |
| Google Drive | `GoogleDrive-*` | Includes `我的云端硬盘` and `其他计算机` user content visible in CloudStorage |
| 坚果云 (Nutstore) | `坚果云-*` | Includes `我的坚果云` |

macOS marks online-only File Provider placeholders with the `SF_DATALESS` flag (`0x40000000`). These files are counted as `dataless_files`; they are never opened, hashed, or caused to download. Files without that flag are materialized and contribute to `local_allocated_bytes`. Provider internals (`.tmp`, `.Trash`, `.Encrypted`, `.shortcut-targets-by-id`) and hidden files/directories are excluded. Hidden files may still occupy local space; the report states this explicitly.

`local_groups` aggregates materialized files by provider and a display folder (up to three path components after provider-specific prefixes). `local_files` contains the largest local files up to `--top`; `--top 0` includes all local files in the JSON. Values are a snapshot and providers may evict or hydrate files between scans.

### Making a file online-only safely

The correct action depends on the provider client and its current sync mode. In Google Drive for desktop, use the provider's **Remove download** / online-only control from its own UI. In Nutstore, use the provider's **释放本地空间** / online-only control. Verify the cloud copy exists and is accessible in the provider's web/UI before evicting. If a provider is in Mirror mode, individual eviction may require changing the sync mode or may not be supported; do not silently change provider settings.

Never implement “free local space” by deleting, moving, or truncating files under `~/Library/CloudStorage`: those paths are synced, and the provider may propagate the deletion to the cloud. `apply` recipes never target CloudStorage.

Before acting on terse requests such as “Drive delete copy,” ask whether the user means deleting the cloud copy or only removing its local download while keeping the cloud copy. If a CloudStorage file is accidentally unlinked, stop other actions, check the provider `.Trash` for a recoverable copy, restore only after verifying identity/hash, and never empty provider trash. A dataless placeholder with zero allocated blocks and an empty provider trash is evidence that the cloud item remains—not permission to permanently remove it.

## Project-level copies and agent working folders

Exact duplicate files do not prove that a whole project directory is redundant. An agent workspace may contain a clone with its own branch, untracked scripts, experiment outputs, or a locally modified working tree. Treat project copies as a separate, higher-risk decision:

1. **Identify the canonical repository.** Compare project identity (Git remote, repository name, manifests/common source paths), branch/HEAD, worktrees, and modified/untracked files. Common working roots seen in practice are an IDE project directory plus agent-created roots such as `~/Documents/ChatGPT`, `~/Documents/Codex`, and `~/Documents/antigravity`. The largest or newest directory is not automatically canonical; the active IDE checkout, matching remote, and newest relevant work are clues, not proof.
2. **Guide the workspace switch.** Show the user the canonical absolute path and tell them how to open/select it in the relevant app or IDE, then close the old workspace. Do not silently edit app settings, recent-project lists, or agent config.
3. **Preserve unique Git/work state.** A mostly identical clone can still contain the only local ref for a branch. Run read-only Git checks before deciding:

   ```bash
   git -C "<copy>" remote -v
   git -C "<copy>" branch -vv
   git -C "<copy>" status --short --branch
   git -C "<copy>" ls-remote --heads "<remote>"
   git -C "<canonical>" cat-file -t "<commit>"
   git -C "<canonical>" branch --all --contains "<commit>"
   git -C "<canonical>" worktree list
   ```

   A branch can be pushed to a GitHub fork yet absent from the canonical local repository. Before deletion, fetch it into the canonical repo (without switching the working tree), then confirm the commit is reachable. Preserve uncommitted/untracked files. If the canonical working tree is dirty, do not switch branches or discard changes for the user; ask them to commit/stash first.
4. **Delete only after confirmation.** Once the user confirms the canonical folder is their working folder and the old clone has no unique work, propose deleting that exact old directory with explicit approval. Report the size breakdown (Git history, dependencies, generated caches vs actual project files) separately so the user knows what will be lost or regenerated. Never delete both copies, and never clean a canonical project merely because it has a matching clone elsewhere.

### Agent locations: working copies vs state

An agent can also be working directly in an existing canonical checkout; check its workspace references/session paths instead of assuming it owns a copy. Session metadata may outlive a deleted directory, so a referenced path is not proof that a duplicate exists.

| Agent/app | Possible working-project location | Usually state/cache, not a checkout |
| --- | --- | --- |
| ChatGPT desktop / projects | `~/Documents/ChatGPT/...` (may hold real clones or loose deliverables) | Browser/app caches elsewhere |
| Codex | A normal repo/IDE folder; `~/Documents/Codex/<date>/<name>/work` and `outputs` are often scratch scaffolds | `~/.codex` session/runtime data, `~/Library/Application Support/Codex`, `~/Library/Caches/Codex` |
| Gemini / Antigravity | `~/Documents/antigravity/<generated-name>` can be a real canonical Git repo | `~/.gemini/antigravity/{brain,scratch,...}`, caches, plugins |
| Doubao | Normally works in a user-selected project, not in its state folder | `~/.doubao/sandbox_trash/...` is discarded sandbox content; it may mix binaries/course assets with a few exact duplicates of canonical files and many unmatched generated files. Do not treat it as a project or switch a workspace there. |
| DeepSeek Harness (DSH) | Workspace paths such as an IDE project, `~/Documents/antigravity/...`, or its normal workspace | `~/.dsh/sessions`, `attachments`, `cache`, `dsh-runtimes`, profile state. `workspace.json` references directories but may contain stale entries after a folder disappears. |
| WorkBuddy | Actual projects often live in `~/StudioProjects/...`; `~/WorkBuddy/...` may only hold small config/memory spaces | `~/.workbuddy/projects` (conversation logs), `~/.workbuddy/workspace` (small file-modification rollback snapshots), binaries/plugins/connector sources/app data |
| OpenCode | Usually operates on an existing user checkout | `~/.local/share/opencode/opencode.db` (session/tool state), `snapshot/` internal Git snapshots, logs; `repos/` may be empty |
| MimoCode / CodeBuddy / AIoT / Vela | User projects opened in their IDE/CLI | Binaries, extensions, SDK/system images/emulators, memory/log state; not agent project clones |

Before calling something a duplicate project, verify that it is a real usable checkout or deliverable set (manifest/source files, Git repository, or user-visible data) and show overlap plus size. A `sandbox_trash` snapshot with partial overlap is an **app-managed cleanup candidate**, not a project to delete after switching folders. Similarly, do not delete WorkBuddy/DSH/OpenCode state databases or snapshots as “duplicate projects”; if their size matters, discuss app-specific cleanup separately with explicit approval and preservation of rollback/session history.

When a project copy is finally retired, do not assume the agent's folder switch automatically happened. Ask the user to confirm the new working folder, and state explicitly that the old copy will be removed only after that confirmation.

These checks are currently an operator/agent procedure. There is no automatic project-directory deletion recipe in this version; file-level `duplicates` output is only a starting clue.
