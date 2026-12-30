# Security Policy

## Supported versions

Security fixes are applied to the latest version on the default branch.

## Reporting a vulnerability

Please use GitHub's private vulnerability reporting feature if it is enabled for this repository. Otherwise, contact the maintainer privately through GitHub.

Do not publish personal file paths, directory listings, logs containing secrets, or other private information in a public issue.

## Scope

`scan` and `plan` are designed to be read-only and local. `plan` fingerprints metadata only and never reads file contents. `apply` is restricted to fixed, reviewed recipes and refuses root execution; it is not a general-purpose deletion tool.

Security-relevant areas include the fixed recipe allowlist, plan integrity/freshness checks, symlink handling and filesystem-boundary checks during deletion, command execution without a shell, and refusal to write reports/plans/results inside scanned or cleanup paths. Please report bypasses or unsafe behavior privately.

Reports, plans, and results may contain local filesystem paths and should be treated as private. Do not share them publicly without reviewing and redacting them first.
