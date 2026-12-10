"""Analyzer / translator / compat_db unit tests."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openport.core import compat_db, translator  # noqa: E402
from openport.core.models import Severity  # noqa: E402


def test_score_band():
    assert compat_db.score_band(95)[0] == 95
    assert compat_db.score_band(80)[0] == 80
    assert compat_db.score_band(20)[0] == 5


def test_rules_lookup():
    assert compat_db.rule_for("winreg").severity is Severity.WARNING
    assert compat_db.rule_for("win32com").severity is Severity.BLOCKER
    assert compat_db.rule_for("webview") is None  # framework, not module rule


def test_translate_path():
    assert translator.translate_path(r"C:\Users\bob\AppData\Local\MyApp") == \
        "/sdcard/Users/bob/AppData/Local/MyApp"
    assert translator.translate_path("%APPDATA%\\cfg", "com.x") == "/data/data/com.x/files/cfg"
    assert translator.is_windows_path(r"D:\games\data.bin")
    assert not translator.is_windows_path("/home/user/file")


def test_translate_source_guards_winreg():
    src = "import winreg\nprint('x')\n"
    out, notes = translator.translate_source(src)
    assert "sys.platform" in out
    assert notes


def test_translate_source_freeze_support():
    src = "import multiprocessing\nif __name__ == '__main__':\n    pass\n"
    out, _ = translator.translate_source(src)
    assert "freeze_support" in out
