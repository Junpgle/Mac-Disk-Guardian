#!/usr/bin/env python3
"""Entrypoint for Mac Disk Guardian.

The original read-only invocation style is preserved:
``python3 scripts/disk_guardian.py --json`` runs ``scan --json``.
Cleanup is available only through ``plan`` followed by an explicitly approved
``apply --plan FILE --plan-id ID`` for a fixed recipe.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.guardian.audit import (  # noqa: E402
    build_report,
    human_size,
    inspect_path,
)
from scripts.guardian.cli import main  # noqa: E402
from scripts.guardian.fsops import directory_size  # noqa: E402
from scripts.guardian.rendering import render_scan_text  # noqa: E402


def text_report(report: dict[str, Any]) -> str:
    return render_scan_text(report)


__all__ = [
    "build_report",
    "directory_size",
    "human_size",
    "inspect_path",
    "main",
    "text_report",
]


if __name__ == "__main__":
    raise SystemExit(main())
