"""v2.0.1 console-lifetime regression tests — the "window closes after the
banner" fix.

Covers: interactive wizard, bare-file dispatch normalization
(``openport StudyAI.exe`` == ``openport port StudyAI.exe``), parent-flag
hoisting, and the pause-before-exit gating.  Everything runs headless (piped
stdin), so the Windows-only double-click detection is exercised through its
pure logic, not a real console.
"""
from __future__ import annotations

from pathlib import Path

from openport import cli
from openport.cli import _normalize

CONUNDRUM = Path("/home/z/my-project/upload/Conundrum.exe")


# ------------------------------------------------------- _normalize dispatch
def test_normalize_bare_file_becomes_port():
    # use a real existing file so the is_file() gate triggers:
    if CONUNDRUM.exists():
        out = _normalize([str(CONUNDRUM)])
        assert out[0] == "port" and str(CONUNDRUM) in out


def test_normalize_keeps_subcommands():
    for argv in (["doctor"], ["analyze", "x.exe"], ["port", "x.exe", "--build"],
                 ["unity", "game"], ["wizard"]):
        assert _normalize(argv) == argv


def test_normalize_hoists_parent_flags():
    assert _normalize(["doctor", "--no-banner"]) == ["--no-banner", "doctor"]
    assert _normalize(["--no-banner", "doctor"]) == ["--no-banner", "doctor"]
    if CONUNDRUM.exists():
        out = _normalize([str(CONUNDRUM), "--no-banner"])
        assert out[0] == "--no-banner" and out[1] == "port"


def test_normalize_nonexistent_token_untouched():
    # a non-file token is left alone (argparse gives its own clear error)
    assert _normalize(["nosuchcmd"]) == ["nosuchcmd"]


# --------------------------------------------------------------- exit gates
def test_console_owned_false_off_windows():
    # on this non-win32 host the double-click gate can never trigger
    assert cli._console_owned() is False


def test_pause_is_noop_when_not_owned(monkeypatch):
    monkeypatch.setattr(cli, "_console_owned", lambda: False)
    monkeypatch.delenv("OPENPORT_ASK_EXIT", raising=False)
    cli.pause_before_exit()      # must return instantly (no input() hang)


def test_pause_runs_when_ask_exit(monkeypatch):
    monkeypatch.setenv("OPENPORT_ASK_EXIT", "1")
    monkeypatch.setattr("sys.stdin", open("/dev/null"))   # EOF -> instant return
    cli.pause_before_exit()      # EOFError swallowed, no crash


# ------------------------------------------------------------- wizard
def test_wizard_piped_falls_back_to_help(capsys):
    """Bare `openport` with non-tty stdin prints help instead of hanging."""
    import sys
    real_isatty = sys.stdin.isatty
    sys.stdin.isatty = lambda: False
    try:
        rc = cli._wizard()
    finally:
        sys.stdin.isatty = real_isatty
    assert rc == 0
    out = capsys.readouterr().out
    assert "usage" in out or "start here" in out


def test_wizard_quit_immediately():
    import io
    import contextlib
    import os
    import sys
    os.environ["OPENPORT_WIZARD"] = "1"
    old = sys.stdin
    sys.stdin = io.StringIO("q\n")
    try:
        rc = cli._wizard()
    finally:
        sys.stdin = old
        del os.environ["OPENPORT_WIZARD"]
    assert rc == 0


# ------------------------------------------------------- end-to-end port
def test_main_ports_bare_file(tmp_path, monkeypatch):
    """The reported crash: `openport StudyAI.exe` (no subcommand) now ports
    instead of 'invalid choice' + instant close."""
    if not CONUNDRUM.exists():
        return
    monkeypatch.chdir(tmp_path)
    rc = cli.main([str(CONUNDRUM), "--no-banner"])
    assert rc == 0
    assert (tmp_path / "openport-output" / "Conundrum" / "android").is_dir()
