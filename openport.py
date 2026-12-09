#!/usr/bin/env python3
"""OpenPort launcher — the CLI is the product (v2.3: the desktop GUI was
removed). Bare launch opens the interactive wizard; any argument runs
that command."""
from __future__ import annotations

import sys
from pathlib import Path

# Make the bundled package importable when launched from source.
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from openport.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
