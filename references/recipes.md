# Fixed cleanup recipes

The executor accepts only recipes listed by `python3 scripts/disk_guardian.py recipes --json`. Each plan records a metadata fingerprint for every target and a `plan_id` that covers the full plan. `apply` checks the digest, requires the matching `--plan-id`, regenerates the plan from the fixed definition, and refuses changed targets or edited plans.

| Recipe | Risk | Strategy | Target | Notes |
| --- | --- | --- | --- | --- |
| `xcode-derived-data` | low | In-process direct-child removal | `~/Library/Developer/Xcode/DerivedData` | Quit Xcode first. Removes only direct child build directories/files that match the plan; rebuilds regenerate them. |
| `npm-cache-clean` | low | `npm cache clean --force` with pinned `--cache ~/.npm` | `~/.npm/_cacache` | Installed projects, npm logs, and `_npx` are outside the measured target. Reinstalls may need network access. |
| `pip-cache-purge` | low | `pip --cache-dir ~/Library/Caches/pip cache purge` | `~/Library/Caches/pip` | Does not uninstall packages or remove environments. Re-downloads may be needed. |
| `homebrew-cleanup` | medium | `brew cleanup --prune=all` with pinned `HOMEBREW_CACHE` | `~/Library/Caches/Homebrew` | The official command can also remove outdated installed formula/cask versions outside the measured cache. Explain that broader effect before approval. |

## Execution details

- **Direct removal:** `xcode-derived-data` identifies all non-symlink direct children of the allowlisted DerivedData root, fingerprints each, and plans only those children. Symlinked children are skipped and preserved. Deletion opens the root and nested directories with no-follow directory descriptors, refuses symlink roots and cross-device traversal, and unlinks nested symlinks rather than following them.
- **Command recipes:** `npm-cache-clean`, `pip-cache-purge`, and `homebrew-cleanup` resolve one of the fixed executable names from `PATH`, record the resolved executable and exact argv in the plan, run it without a shell, pin the cache path, set noninteractive/update-suppression environment overrides, and use a 600-second timeout. They measure the target before and after. A nonzero exit or timeout is reported as `failed`, even if some bytes were freed.
- **Unknown or unavailable tools:** If the executable is missing, the target directory is missing, or a target resolves outside the user's home, `plan` fails closed. It does not search the filesystem for another tool.
- **Plan integrity:** `plan_id` is a SHA-256 content digest for accidental-change detection, not a cryptographic user signature. `apply` regenerates the plan and requires the saved plan to be fresh; approval still comes from the human conversation, not from the digest.
- **Root privileges:** `apply` refuses to run when its effective UID is root. Do not use `sudo`.
- **Recovery:** None of these recipes puts removed data in Trash. Explain what will be re-downloaded or regenerated and what cannot be recovered.

## Manual-only and protected areas

The following findings are deliberately not executable through `apply` in this version:

- **Xcode Archives** — may be the only copy of a shipped build or dSYMs; preserve.
- **Xcode Device Support / CoreSimulator devices** — review with Xcode or the official simulator tooling; never delete the whole `Devices` directory.
- **pnpm store, Yarn cache, uv cache, CocoaPods cache** — store paths or cleanup behavior can depend on the active version/configuration. Review the owning tool's documented command manually; they are `review_only` here.
- **Gradle, Flutter, SwiftPM** — regenerable but can cause re-downloads/rebuilds or interact with running daemons; review manually.
- **Maven local repository, Android user data, Docker data image** — preserve. They can contain locally installed artifacts, credentials, emulator data, or managed VM storage that must not be treated as cache.

Manual suggestions are not an authorization to run destructive commands. If the user later approves a manual command outside `apply`, that is outside this tool's fixed executor and must still be exact, reviewed, and safe; do not disguise it as a recipe.
