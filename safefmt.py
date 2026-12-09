"""Crash-proof string formatting for every OpenPort template.

Why this module exists
---------------------
A ``str.format()`` call on a template that mixes ``{placeholders}`` with
*raw* braces — Kotlin blocks, Gradle DSL, CSS rules, JSON snippets,
Windows path examples — raises::

    ValueError: Single '}' encountered in format string

That single exception used to abort the whole porting pipeline mid-run.
It is a *template* bug or hostile app metadata (names containing ``{``,
``}``, ``%``, ``$``) — never a reason to lose a port.

Guarantees
----------
* ``safe_format`` **never raises** — a parse failure falls back to
  token-only substitution that only replaces ``{known}`` tokens and leaves
  every other brace untouched.
* Values are inserted verbatim: a value that itself contains ``{``, ``}``,
  ``%`` or ``$`` cannot break anything (values are never re-parsed).
* ``{{`` / ``}}`` escapes keep working exactly like ``str.format`` for the
  well-formed templates (Kotlin / Gradle), preserving backward
  compatibility with every existing template.
* Every fallback is logged (warning level) with the exception and the
  template head, so template bugs are visible in ``--verbose`` runs
  without ever being fatal.

Also provides :func:`sanitize_filename` — report / project filenames must
survive product names containing path separators, colons, braces and
control characters (Windows-invalid filename characters included).
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import PureWindowsPath

from openport.core.logging_setup import get_logger

LOG = get_logger("safefmt")

# Only pure identifiers are treated as tokens during the fallback sweep —
# CSS bodies (" color: red; ") never match, so they survive untouched.
_TOKEN_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")

# Windows-invalid filename characters + separators + braces + percent/dollar
# (the last two are legal on Windows but confuse shells / downstream tools).
_BAD_FILENAME_RE = re.compile(r'[<>:"/\\|?*{}%\x00-\x1f]')


class _KeepDict(dict):
    """``format_map`` helper: unknown ``{fields}`` stay literal."""

    def __missing__(self, key):          # noqa: D105
        return "{" + key + "}"


def safe_format(template: str, *args, **kwargs) -> str:
    """``str.format`` with a never-raise guarantee.

    Order of strategies:

    1. fast path — no ``{`` in the template: return as-is;
    2. ``format_map`` with :class:`_KeepDict` — full ``str.format``
       semantics (``{{``/``}}`` escapes, format specs, conversion) with
       unknown keys preserved instead of raising ``KeyError``;
    3. fallback — token-only substitution (only ``{known}`` tokens are
       replaced, ``{{``/``}}`` are unescaped, everything else is left
       exactly as written) + a warning log.

    The fallback is what makes hostile templates safe: a CSS rule like
    ``body { margin: 0 }`` passes through untouched because ``" margin: 0 "``
    is not an identifier token.
    """
    if not isinstance(template, str):
        template = str(template)
    if "{" not in template:
        return template

    # --- strategy 1/2: real str.format semantics -------------------------
    try:
        if args and not kwargs:
            return template.format(*args)          # e.g. "#{:02X}{:02X}"
        if kwargs:
            mapping = _KeepDict(kwargs)
            if args:
                return template.format(*args, **mapping)
            return template.format_map(mapping)
        return template                             # nothing to substitute
    except Exception as exc:                        # ValueError / IndexError /
        LOG.warning(                                 # TypeError — never fatal
            "format-string fallback engaged (%s: %s); template head: %r",
            type(exc).__name__, exc, template[:80],
        )

    # --- strategy 3: token-only substitution -----------------------------
    values = {k: v for k, v in kwargs.items()}
    if not values and not args:
        return _unescape_braces(template)

    def _sub(match: re.Match) -> str:
        key = match.group(1)
        if key in values:
            return str(values[key])
        return match.group(0)                        # keep unknown tokens

    out = _TOKEN_RE.sub(_sub, template)
    return _unescape_braces(out) if "{{" in out or "}}" in out else out


def _unescape_braces(text: str) -> str:
    """``{{`` -> ``{`` and ``}}`` -> ``}`` (str.format escape semantics)."""
    return text.replace("{{", "{").replace("}}", "}")


def sf(template: str, *args, **kwargs) -> str:
    """Short alias used across the codebase to keep call sites terse."""
    return safe_format(template, *args, **kwargs)


# ------------------------------------------------------------- filenames
def sanitize_filename(name: str, fallback: str = "report", max_len: int = 80) -> str:
    """Make any app-name-derived string safe as a filename on every OS.

    Handles braces, percent, dollar, path separators, Windows-illegal
    characters, control characters, reserved device names (CON, NUL, …)
    and Unicode confusables (normalised to NFC).  The result is never
    empty and never a bare dot.
    """
    if not isinstance(name, str) or not name.strip():
        return fallback
    # NFC-normalise so exotic code points do not surprise filesystems.
    name = unicodedata.normalize("NFC", name)
    name = _BAD_FILENAME_RE.sub("_", name).strip(" .")
    if not name:
        name = fallback
    # Windows reserved device names (CON, PRN, AUX, NUL, COM1..9, LPT1..9)
    stem = name.split(".")[0].upper()
    if re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", stem):
        name = "_" + name
    if len(name) > max_len:
        name = name[:max_len].rstrip(" .") or fallback
    return name


def safe_path(base: PureWindowsPath | Path, *parts: str) -> Path:
    """Join path parts after sanitising each textual part.

    Used when any part comes from application metadata (report filenames,
    project names).  Directory separators inside a name are collapsed so
    ``App{1}\\..\\x`` cannot escape the output folder.
    """
    from pathlib import Path as _Path
    base_path = _Path(base)
    for part in parts:
        cleaned = sanitize_filename(part, fallback="part") if part else "part"
        base_path = base_path / cleaned
    return base_path


__all__ = ["safe_format", "sf", "sanitize_filename", "safe_path"]
