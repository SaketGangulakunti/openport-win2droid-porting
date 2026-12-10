"""OpenPort entry point — runs on bundled (Windows) or system (any) Python.

Armor: faulthandler + a global catch-all that prints a red box with the
log path and keeps the console open. Nothing kills this process silently.
"""
import faulthandler
import os
import sys

faulthandler.enable()

_here = os.path.dirname(os.path.abspath(__file__))
_pkg_root = os.path.dirname(_here)          # contains the 'openport' package
if _pkg_root not in sys.path:
    sys.path.insert(0, _pkg_root)


def _fatal(kind, e):
    import traceback
    try:
        sys.stdout.flush()
    except Exception:
        pass
    print()
    print("\x1b[1m\x1b[38;5;196m╭ OpenPort hit an unexpected error "
          "──────────────────╮\x1b[0m")
    print(f"\x1b[38;5;196m│\x1b[0m {kind}: {str(e)[:54]}")
    print("\x1b[38;5;196m│\x1b[0m The session was NOT lost — details are in:")
    print("\x1b[38;5;196m│\x1b[0m   logs/openport.log")
    print("\x1b[38;5;196m╰──────────────────────────────────────────────╯\x1b[0m")
    sys.stderr.write(traceback.format_exc() + "\n")


def main():
    from openport import util
    kit = os.path.dirname(_pkg_root)
    util.setup_logging(os.path.join(kit, "logs"))
    from openport.cli import main as cli_main
    return cli_main(sys.argv[1:])


if __name__ == "__main__":
    _code = 1
    try:
        _code = main() or 0
    except SystemExit as e:
        _code = e.code if isinstance(e.code, int) else 1
    except KeyboardInterrupt:
        _fatal("interrupted", "Ctrl+C")
    except BaseException as e:                  # noqa: BLE001 - last resort
        _fatal(type(e).__name__, e)
    sys.exit(_code)
