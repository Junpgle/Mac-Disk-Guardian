# Contributing

Thanks for helping improve Mac Disk Guardian.

## Before opening an issue

- Include macOS version and Python version.
- Describe the command you ran and the relevant output.
- Remove usernames, personal paths, filenames, and other private information from logs.
- Do not attach full home-directory listings.

## Pull requests

- Keep `scan` and `plan` read-only; only `apply` may change files, and only through a reviewed fixed recipe.
- Add tests for new scanning behavior, including symlinks, depth truncation, and malformed inputs.
- Handle missing paths and permission errors gracefully.
- Do not follow symlinks when traversing directories.
- Avoid adding third-party dependencies without a clear need.
- Document new supported paths and known limitations.
- Do not expand cleanup behavior through runtime configuration, user-supplied paths, shell strings, or automatic/scheduled execution.
- A new cleanup recipe requires a separate safety review and tests covering:
  - its fixed target boundary, symlink roots and symlink children, and cross-device behavior;
  - stale and edited/tampered plans, wrong or missing plan IDs, and root-privilege refusal;
  - failure paths for command recipes, including nonzero exit, missing tools, stale targets, and honest result reporting;
  - refusal to write report/plan/result files inside scanned or cleanup paths.
- Keep the skill's approval protocol intact: show the exact saved plan, wait for explicit user approval of its `plan_id`, then apply only that plan. Never auto-apply or treat a generic "clean everything" as approval.

## Development

```bash
python3 -m unittest discover -s tests -v
python3 scripts/disk_guardian.py scan
python3 scripts/disk_guardian.py recipes
```

## Security issues

Please do not publish sensitive security or privacy issues in a public issue. Contact the repository maintainer privately through GitHub.
