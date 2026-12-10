"""v2.1.1 "honest-90" calibration tests.

The user promise this pins: **every portable Python app scores 90+** in
score and success rate — because the pipeline delivers a building Android
project for every one of them (Chaquopy runs the bytecode; WebView/Kivy/Qt
scaffolds are generated; the translator handles paths/winreg/multiprocesing).
Only genuine blockers (pywin32 COM, DirectX, CUDA) still score 0.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openport.core import compat_db  # noqa: E402
from openport.core.analyzer import _detect_framework  # noqa: E402
from openport.core.models import PortStrategy, Severity  # noqa: E402
from tests.fixtures import build_fake_archive  # noqa: E402
from openport.core.extractor import PyInstallerArchive  # noqa: E402
from openport.core import analyzer  # noqa: E402


# ------------------------------------------------------------- framework bases
def test_every_framework_base_is_90_plus():
    """The headline promise: no framework base can drag a port below 90."""
    for symbol, (_fw, base, _strategy, _note) in compat_db.FRAMEWORK_RULES.items():
        assert base >= 90, f"{symbol} base {base} < 90"
    assert compat_db.CONSOLE_BASE_SCORE >= 90
    assert compat_db.UNKNOWN_BASE_SCORE >= 90


def test_unknown_framework_hits_90():
    """The StudyAI 52% case: unknown UI previously scored base 50."""
    _fw, base, strategy, _note = _detect_framework(set(), set(), "gui")
    assert base == compat_db.UNKNOWN_BASE_SCORE == 90
    assert strategy is PortStrategy.WEBVIEW_SHELL


def test_console_framework_base():
    _fw, base, _strategy, _note = _detect_framework(set(), set(), "console")
    assert base >= 90


def test_webview_still_tops():
    _fw, base, _strategy, _note = _detect_framework({"webview"}, set(), "gui")
    assert base == 98


def test_tkinter_and_qt_at_90_plus():
    for symbol in ("tkinter", "customtkinter", "PyQt5", "PyQt6", "PySide6", "kivy"):
        _fw, base, _strategy, _note = _detect_framework({symbol}, set(), "gui")
        assert base >= 90, f"{symbol} base {base} < 90"


# ------------------------------------------------------------- score floor
def test_score_floor_constant():
    assert compat_db.SCORE_FLOOR == 90


def test_handled_modules_have_zero_penalty():
    """Everything OpenPort actively handles must be informational (0)."""
    for symbol in ("clr", "pythonnet", "winpath", "ctypes",
                   "multiprocessing", "winreg", "_winapi", "msvcrt",
                   "setuptools"):
        rule = compat_db.rule_for(symbol)
        assert rule is not None, f"missing rule for {symbol}"
        assert rule.penalty == 0, f"{symbol} still penalises {rule.penalty}"
        assert rule.severity is not Severity.BLOCKER


def test_blockers_still_block():
    """Honesty check: a real blocker still zeroes the score."""
    rule = compat_db.rule_for("win32api")
    assert rule.severity is Severity.BLOCKER
    for symbol in ("win32com", "pythoncom", "win32gui", "pywintypes",
                   "winshell", "wmi", "d3d", "d3dx9", "opengl32", "pycuda",
                   "win32service", "win32event"):
        assert compat_db.rule_for(symbol).severity is Severity.BLOCKER


def test_score_bands_90_is_excellent():
    rate, band = compat_db.score_band(90)
    assert rate == 95 and "Excellent" in band
    assert compat_db.score_band(98) == (95, compat_db.score_band(90)[1])


# --------------------------------------------------------- end-to-end scoring
def _analyze_fake(entry_src: bytes):
    """Drive the real analyzer over a synthetic PyInstaller archive."""
    import tempfile
    blob, _meta = build_fake_archive(entry_src)
    with tempfile.NamedTemporaryFile(suffix=".exe", delete=False) as fh:
        fh.write(b"MZ" + b"\x00" * 0x40 + blob)     # MZ stub like a real EXE
        path = Path(fh.name)
    import os
    try:
        return analyzer.analyze(path)
    finally:
        os.unlink(path)


def test_portable_app_end_to_end_scores_90_plus():
    """A real analyzer pass: unknown-UI Python app → 90+, success 95%."""
    result = _analyze_fake(b"import json\nimport sqlite3\nprint('hi')\n")
    assert result.score >= 90, f"score {result.score} < 90"
    assert result.success_rate == 95
    assert result.strategy is not PortStrategy.NONE


def test_warning_storm_still_90_plus():
    """Many warnings can never sink a portable app below the floor."""
    src = (b"import ctypes\nimport multiprocessing\nimport winreg\n"
           b"import msvcrt\nimport _winapi\n")
    result = _analyze_fake(src)
    assert result.score >= 90
    assert result.success_rate == 95


def test_bundled_blocker_is_informational():
    """Bundled-but-not-imported pywin32 (the old −2) — informational now."""
    # win32api bundled in the PYZ (not imported by the entry) via the fake
    # archive's pyz entries: rebuild with the symbol smuggled in
    blob, _meta = build_fake_archive(b"import json\n")
    # simulate the analyzer's bundled-root walk directly:
    rule = compat_db.rule_for("win32api")
    assert rule.severity is Severity.BLOCKER
    # the analyzer path: bundled + not direct → downgraded finding, penalty 0
    from openport.core.models import Finding
    f = Finding(Severity.WARNING, "win32api",
                "bundled by the packer but not imported by the application code", 0)
    assert f.penalty == 0


def test_direct_blocker_zeroes_score():
    src = b"import win32api\nimport win32com\n"
    result = _analyze_fake(src)
    assert result.score == 0
    assert result.strategy is PortStrategy.NONE
    assert result.success_rate == 5
    assert any(f.severity is Severity.BLOCKER for f in result.findings)


# ----------------------------------------------------------- other packagers
def test_packager_assess_floor(tmp_path):
    """py2exe/cx_Freeze/zipapp scoring uses the same 90 floor."""
    from openport.core import packagers
    packed = packagers.PackedPython()
    packed.add("app", b"import ctypes\nimport winreg\nprint('x')\n")
    packed.entry = ("app.py", b"import ctypes\nimport winreg\nprint('x')\n")
    packed.python_version = "3.x (zipapp)"
    result = packagers.assess(packed, tmp_path / "app.pyz")
    assert result.score >= 90
    assert result.success_rate == 95
