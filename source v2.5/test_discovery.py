"""Tests for the v2.1 disk scanner — the "exes in Downloads / Desktop /
Music / … folders" fix — against a synthetic home tree."""
from __future__ import annotations

from pathlib import Path

import pytest

from openport.core import discovery


def _make_exe(path: Path, size_kb: int, cookie: bytes = b"") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = b"MZ" + b"\x00" * 0x40 + b"PE\x00\x00" + b"\x00" * (size_kb * 1024 - 6)
    if cookie:
        blob = blob[:-len(cookie)] + cookie
    path.write_bytes(blob)


@pytest.fixture()
def fake_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(discovery.Path, "home", lambda: home)
    for sub in ("Downloads", "Desktop", "Documents", "Music",
                "Pictures", "Videos"):
        (home / sub).mkdir(parents=True, exist_ok=True)
    return home


def test_finds_exes_in_every_user_folder(fake_home):
    _make_exe(fake_home / "Downloads" / "MyGame.exe", 900,
              b"MEI\x0c\x0b\x0a\x0b\x0e")
    _make_exe(fake_home / "Desktop" / "Tool.exe", 700)
    _make_exe(fake_home / "Music" / "Player.exe", 600)
    _make_exe(fake_home / "Pictures" / "Editor.exe", 500)

    apps = discovery.scan()
    by_name = {a.path.name: a for a in apps}
    assert "MyGame.exe" in by_name            # Downloads
    assert "Tool.exe" in by_name              # Desktop
    assert "Player.exe" in by_name            # Music
    assert "Editor.exe" in by_name            # Pictures
    assert by_name["MyGame.exe"].kind == "pyinstaller"
    assert by_name["MyGame.exe"].folder == "Downloads"
    assert by_name["Player.exe"].folder == "Music"


def test_filters_installers_and_tiny_stubs(fake_home):
    _make_exe(fake_home / "Downloads" / "setup.exe", 900)      # installer
    _make_exe(fake_home / "Downloads" / "unins000.exe", 900)  # uninstaller
    _make_exe(fake_home / "Music" / "tinyhelper.exe", 5)      # tiny stub
    _make_exe(fake_home / "Desktop" / "RealApp.exe", 800)
    apps = discovery.scan()
    names = {a.path.name for a in apps}
    assert "RealApp.exe" in names
    assert "setup.exe" not in names
    assert "unins000.exe" not in names
    assert "tinyhelper.exe" not in names


def test_deep_scan_reaches_nested_folders(fake_home):
    nested = fake_home / "Pictures" / "holiday" / "2023" / "old"
    _make_exe(nested / "App.exe", 800)
    shallow = discovery.scan()
    deep = discovery.scan(deep=True)
    assert "App.exe" not in {a.path.name for a in shallow}
    assert "App.exe" in {a.path.name for a in deep}


def test_ranking_best_candidates_first(fake_home):
    _make_exe(fake_home / "Music" / "Player.exe", 600)
    _make_exe(fake_home / "Downloads" / "MyGame.exe", 500,
              b"MEI\x0c\x0b\x0a\x0b\x0e")
    apps = discovery.scan()
    assert apps[0].path.name == "MyGame.exe"     # PyInstaller outranks native


def test_scan_never_raises_on_locked_tree(fake_home, monkeypatch):
    def _boom(path):
        raise PermissionError("locked")
    monkeypatch.setattr(discovery.Path, "iterdir", _boom)
    assert discovery.scan() == []            # graceful, empty


def test_systemish_regex_shared_with_wizard():
    from openport.cli import _SYSTEMISH_RE
    assert _SYSTEMISH_RE.pattern == discovery.SYSTEMISH_RE.pattern
    assert _SYSTEMISH_RE.search("Setup.exe")
    assert not _SYSTEMISH_RE.search("MyGame.exe")


def test_scan_limit(fake_home):
    for i in range(30):
        _make_exe(fake_home / "Downloads" / f"app{i}.exe", 300)
    apps = discovery.scan(limit=5)
    assert len(apps) == 5


def test_explicit_folder_scan(tmp_path):
    folder = tmp_path / "portable"
    _make_exe(folder / "found.exe", 400)
    apps = discovery.scan(folders=[folder])
    assert [a.path.name for a in apps] == ["found.exe"]
    assert apps[0].folder == "portable"
