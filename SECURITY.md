# Security Policy

## Supported versions

Security fixes are applied to the latest version on the default branch.

## Reporting a vulnerability

Please use GitHub's private vulnerability reporting feature if it is enabled for this repository. Otherwise, contact the maintainer privately through GitHub.

Do not publish personal file paths, directory listings, logs containing secrets, or other private information in a public issue.

## Scope

`scan`, `plan`, `duplicates`, and `cloud` are designed to be read-only and local. `scan`/`plan`/`cloud` read metadata only; `duplicates` reads eligible files locally only to compute SHA-256 and never prints or uploads contents. `cloud` never opens or downloads `dataless` placeholders. `apply` is restricted to fixed, reviewed recipes and refuses root execution; it is not a general-purpose deletion tool.

Security-relevant areas include the fixed recipe allowlist, plan integrity/freshness checks, symlink handling and filesystem-boundary checks during deletion, command execution without a shell, duplicate hashing scope/exclusions, cloud placeholder handling, and refusal to write reports/plans/results inside scanned or cleanup paths. Please report bypasses or unsafe behavior privately.

Full-disk reconciliation and project-copy audits are read-only guidance; they must not bypass macOS privacy controls (TCC) with `sudo` or permission changes, and they must not present protected/unmeasured space as known freeable data. Project deletion requires preserving unique Git branches/work, guiding the user to switch working folders, and explicit approval of the exact old directory.

Reports, plans, and results may contain local filesystem paths and should be treated as private. Do not share them publicly without reviewing and redacting them first.
