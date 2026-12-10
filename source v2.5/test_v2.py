"""OpenPort v2 feature tests — recognition, packagers, porters.

These run against the repo's own fixtures (built on the fly, no downloads):
the WebView2Loader-style helper, a real Electron app.asar, and a Unity-style
game folder.
"""
from __future__ import annotations

import struct
from pathlib import Path

import pytest

from openport.core import recognition
from openport.core.porters import electron, unity

CONUNDRUM = Path("/home/z/my-project/upload/Conundrum.exe")
STUDYAI = Path("/home/z/my-project/upload/StudyAI.exe")


# ------------------------------------------------------------ recognition
@pytest.mark.skipif(not CONUNDRUM.exists(), reason="fixture EXE not present")
def test_recognize_pyinstaller():
    rec = recognition.recognize(CONUNDRUM)
    assert rec.kind == recognition.PYINSTALLER
    assert rec.portable and rec.python


@pytest.mark.skipif(not STUDYAI.exists(), reason="fixture EXE not present")
def test_recognize_webview2_helper():
    """StudyAI.exe (the file the user dropped) is the WebView2 loader —
    OpenPort must classify it as a helper, not silently reject it."""
    rec = recognition.recognize(STUDYAI)
    assert rec.kind == recognition.WEBVIEW2LOADER
    assert not rec.portable
    assert rec.hints and "MAIN" in " ".join(rec.hints)


def test_recognize_zipapp(tmp_path):
    pyz = tmp_path / "app.pyz"
    pyz.write_bytes(b"BI\x0a\x0d" + b"\x00" * 40)
    assert recognition.recognize(pyz).kind == recognition.ZIPAPP


def test_recognize_nuitka(tmp_path):
    exe = tmp_path / "nuitka_app.exe"
    exe.write_bytes(b"MZ" + b"\x00" * 0x100 + b"NUITKA" + b"\x00" * 0x800)
    rec = recognition.recognize(exe)
    assert rec.kind == recognition.NUITKA
    assert any("pyinstaller" in h.lower() for h in rec.hints)


# ------------------------------------------------------------------ asar
def _build_asar(files: dict[str, bytes]) -> bytes:
    header = {"files": {}}
    blobs = []
    offset = 0
    for name, data in sorted(files.items()):
        header["files"][name] = {"size": len(data), "offset": str(offset)}
        blobs.append((offset, data))
        offset += len(data)
    import json
    hs = json.dumps(header, separators=(",", ":")).encode()
    pad = (4 - (8 + len(hs)) % 4) % 4
    out = bytearray()
    out += struct.pack("<I", 4 + len(hs) + pad) + struct.pack("<I", len(hs)) + hs
    out += b"\x00" * pad
    for _, data in blobs:
        out += data
    return bytes(out)


def test_asar_roundtrip(tmp_path):
    asar = tmp_path / "app.asar"
    payload = {
        "package.json": b'{"name":"t","main":"index.html"}',
        "index.html": b"<html><body>hi</body></html>" * 20,
        "js/app.js": b"console.log(1);" * 30,
    }
    asar.write_bytes(_build_asar(payload))
    out = tmp_path / "out"
    written = electron.asar_extract(asar.read_bytes(), out)
    assert len(written) == 3
    assert (out / "index.html").read_bytes() == payload["index.html"]
    assert (out / "js" / "app.js").read_bytes() == payload["js/app.js"]


def test_electron_port_end_to_end(tmp_path, monkeypatch):
    """A full Electron app (asar + resources folder) → complete Android project."""
    res = tmp_path / "MyApp" / "resources"
    res.mkdir(parents=True)
    (res / "app.asar").write_bytes(_build_asar({
        "package.json": b'{"name":"myapp","main":"index.html"}',
        "index.html": b"<html><body><h1>Hello Electron</h1></body></html>" * 5,
        "css/s.css": b"body{color:red}" * 10,
    }))
    info = electron.port_electron(tmp_path / "MyApp", tmp_path / "port")
    proj = Path(info["project_dir"])
    assert (proj / "app/src/main/AndroidManifest.xml").exists()
    assert (proj / "app/src/main/AndroidManifest.xml").read_text().startswith(
        '<?xml version="1.0"')
    assert (proj / "settings.gradle.kts").read_text().count('rootProject.name = "myapp-android"') == 1
    assert (proj / "app/src/main/assets/app/index.html").exists()
    assert (proj / "app/build.gradle.kts").read_text().startswith("//")
    assert (proj / "app/src/main/assets/app/index.html").exists()
    assert info["payload_files"] == 3
    # icons for every dpi
    for dpi in ("mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi"):
        assert (proj / f"app/src/main/res/mipmap-{dpi}/ic_launcher.png").exists()


# ----------------------------------------------------------------- unity
def test_unity_port_end_to_end(tmp_path):
    data = tmp_path / "HollowData"
    data.mkdir()
    (data / "globalgamemanagers").write_bytes(b"\x00" * 0x40 + b"2022.3.22f1")
    (data / "il2cpp_data").mkdir()
    (data / "level0").write_bytes(b"\x00" * 64)
    (data / "StreamingAssets").mkdir()
    (data / "StreamingAssets" / "cfg.json").write_bytes(b"{}")
    info = unity.port_unity(tmp_path, tmp_path / "port")
    ws = Path(info["workspace"])
    assert info["unity_version"] == "2022.3.22f1"
    assert info["backend"] == "IL2CPP"
    assert (ws / "asset-catalog.json").exists()
    assert (ws / "PORTING_PLAN.md").exists()
    assert (ws / "StreamingAssets" / "cfg.json").exists()
    plan = (ws / "PORTING_PLAN.md").read_text()
    assert "Made by Saket Gangulakunti" in plan
    assert "IL2CPP" in plan
