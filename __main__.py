"""``python -m openport`` — routes through the unified CLI.

v2.3: the CLI *is* the whole product (the PyQt6 desktop GUI was
removed), so the module entry simply calls :func:`openport.cli.main`.
"""
from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    from openport.cli import main as cli_main
    return cli_main(list(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    raise SystemExit(main())
