# Contributing

Thanks for helping improve Mac Disk Guardian.

## Before opening an issue

- Include macOS version and Python version.
- Describe the command you ran and the relevant output.
- Remove usernames, personal paths, filenames, and other private information from logs.
- Do not attach full home-directory listings.

## Pull requests

- Keep the default scanner read-only.
- Add tests for new scanning behavior.
- Handle missing paths and permission errors gracefully.
- Do not follow symlinks when traversing directories.
- Avoid adding third-party dependencies without a clear need.
- Document new supported paths and known limitations.
- Never introduce automatic deletion or cleanup behavior without a separate design discussion and explicit safety review.

## Development

```bash
python3 -m unittest discover -s tests -v
python3 scripts/disk_guardian.py
```

## Security issues

Please do not publish sensitive security or privacy issues in a public issue. Contact the repository maintainer privately through GitHub.
