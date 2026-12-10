"""Extractor unit tests on a synthetic CArchive (see fixtures.py)."""
from __future__ import annotations

import marshal
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openport.core.extractor import PyInstallerArchive  # noqa: E402
from tests.fixtures import build_fake_archive  # noqa: E402


def test_cookie_detection_and_toc(tmp_path):
    blob, _ = build_fake_archive(b"")
    assert PyInstallerArchive.is_pyinstaller(blob)
    arch = PyInstallerArchive(blob, "fake.exe").parse()
    names = [e.name for e in arch.entries]
    assert "app" in names and "python312.dll" in names and "PYZ.pyz" in names
    assert arch.is_onefile
    assert arch.python_version == "3.12"
    assert arch.python_lib == "python312.dll"
    assert arch.entry_point == "app"


def test_entry_decompression():
    blob, _ = build_fake_archive(b"print('hi')")
    arch = PyInstallerArchive(blob, "fake.exe").parse()
    app = next(e for e in arch.entries if e.name == "app")
    code = marshal.loads(app.data)
    assert code is not None


def test_pyz_names_and_extract_to(tmp_path):
    blob, _ = build_fake_archive(b"import webview\n")
    arch = PyInstallerArchive(blob, "fake.exe").parse()
    assert "webview" in arch.pyz_module_names
    written = arch.extract_to(tmp_path)
    assert (tmp_path / "app.pyc").exists()
    assert any(p.name == "python312.dll" for p in written)
    # pyc header present so marshal skips 16 bytes
    data = (tmp_path / "app.pyc").read_bytes()
    assert len(data) >= 16


def test_non_pyinstaller_rejected():
    with pytest.raises(Exception):
        PyInstallerArchive(b"nothing to see here " * 10, "x.exe").parse()
