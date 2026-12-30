# Mac Disk Guardian

[简体中文](README.zh-CN.md) | [English](README.md)

**A safety-first disk auditing and cleanup assistant for macOS.**

Mac Disk Guardian helps macOS users understand what is consuming disk space, identify low-risk cleanup opportunities, and review every proposed action before anything is deleted.

> **Safety first:** the included scanner is read-only. It does not delete files, require administrator privileges, or upload your data.

## What it does

- Reports filesystem capacity and available space.
- Audits common developer caches (Xcode, SwiftPM, CocoaPods, Homebrew, npm, pnpm, Yarn, pip, uv, Gradle, Android, Flutter, and Docker metadata where available).
- Reports large files in user-selected locations.
- Produces human-readable and JSON reports.
- Supports AI agents through a portable `SKILL.md` instruction file.

## Quick start

Requires macOS and Python 3.10+.

```bash
git clone https://github.com/Junpgle/Mac-Disk-Guardian.git
cd Mac-Disk-Guardian
python3 scripts/disk_guardian.py
```

Scan a specific directory (the scanner only reads metadata):

```bash
python3 scripts/disk_guardian.py --scan ~/Library/Caches --max-depth 3
```

Export JSON:

```bash
python3 scripts/disk_guardian.py --json --output disk-report.json
```

Run tests:

```bash
python3 -m unittest discover -s tests -v
```

## Safety model

1. **Audit before action.** Scanning never removes, moves, truncates, or modifies files.
2. **No silent cleanup.** This project does not automatically execute deletion commands.
3. **Explain the impact.** A cleanup proposal should identify the exact path, size, purpose, and likely consequence.
4. **Preserve user data.** Never recommend deleting personal documents, photos, project source, credentials, SSH keys, browser profiles, app databases, or unknown files as routine cleanup.
5. **Prefer official tools.** For app-managed caches, use the owning application's documented cleanup workflow.
6. **Require explicit consent.** Any future cleanup executor must show a dry-run plan and require a separate confirmation for each category.

See [the safety policy](references/safety-policy.md).

## AI agent integration

The repository root contains `SKILL.md`, a portable agent instruction file. You can provide it to an AI coding agent or install it using a compatible Agent Skills installer.

The skill instructs agents to:
- inspect before recommending;
- distinguish caches from user data;
- never run destructive commands without explicit approval;
- avoid broad commands such as `rm -rf ~/Library/*`;
- report uncertainty instead of guessing.

See [Agent skill instructions](SKILL.md).

## Supported areas

Detection is best-effort and based on common macOS paths. Missing directories are skipped. The scanner does not assume every tool is installed.

| Area | Examples |
| --- | --- |
| Apple developer tools | Xcode DerivedData, Archives, device support, simulators |
| Apple/mobile development | CocoaPods, SwiftPM, Flutter, Android Gradle |
| JavaScript | npm, pnpm, Yarn |
| Python | pip, uv |
| Build tools | Gradle, Maven |
| Package managers | Homebrew |
| Containers | Docker data directory metadata (not container pruning) |
| General | User-selected folders and large files |

## Limitations

- Directory sizes are estimates based on files visible to the current user.
- Symlinks are not followed.
- Some protected locations may be inaccessible without elevated permissions; the tool deliberately does not request them.
- APFS snapshots, purgeable space, cloud placeholders, and filesystem-level deduplication can make reported sizes differ from Storage Settings.
- Docker storage can be managed by Docker Desktop; this tool does not prune images, volumes, or containers.

## Contributing

Issues and pull requests are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) and keep the scanner read-only.

## License

MIT. See [LICENSE](LICENSE).
