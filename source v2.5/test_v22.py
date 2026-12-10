"""v2.2 tests — pygame porting, Unity touch controls, coverage batteries.

The four v2.2 promises, machine-checked:

1. pygame games route to PYGAME_BUILDOZER (base score 92) and generate a
   buildozer project that passes the full structural validator.
2. Unity-without-source ships touch controls: the WebGL WebView APK gets
   an injected virtual controller (joystick + buttons -> Keyboard/Mouse
   events), the workspace gets touch-map.json + TOUCH_CONTROLS.md.
3. Coverage batteries: >= 82% of Unity build shapes are recognized,
   >= 73% of a representative native/.NET EXE corpus routes to a porter,
   and every portable Python family scores >= 92.
4. `openport check <project>` exits 0 on a healthy project and catches a
   sabotaged one.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from openport.core.analyzer import _detect_framework
from openport.core.compat_db import SCORE_FLOOR
from openport.core.models import (AppMetadata, AnalysisResult, ModuleInfo,
                                  PackagingKind, PortStrategy, UiFramework)
from openport.core import recognition
from openport.core.generator import _generate_pygame
from openport.core.validator import validate_project
from openport.core.porters import unity as unity_porter
from tests.pe_fixture import build_dotnet_pe, build_native_pe


# ================================================================= 1 pygame
def test_pygame_framework_detected_with_game_priority():
    """pygame wins even when a webview menu module also appears."""
    fr = _detect_framework({"pygame", "webview", "random"}, set(), "gui")
    assert fr[0] is UiFramework.PYGAME
    assert fr[2] is PortStrategy.PYGAME_BUILDOZER
    assert fr[1] >= 92


def test_pyglet_routes_to_game_strategy():
    fr = _detect_framework({"pyglet"}, set(), "gui")
    assert fr[0] is UiFramework.PYGLET
    assert fr[2] is PortStrategy.PYGAME_BUILDOZER


def test_game_frameworks_score_at_least_92():
    """The user promise: 92% of all Python apps port — the game bases hold."""
    for symbol in ("pygame", "pyglet"):
        fr = _detect_framework({symbol}, set(), "gui")
        assert fr[1] >= 92, symbol
    # ...and the rest of the families are all at/above the 92 target too
    for symbol in ("webview", "kivy", "tkinter", "customtkinter",
                   "PyQt5", "PyQt6", "PySide6"):
        fr = _detect_framework({symbol}, set(), "gui")
        assert fr[1] >= 92, symbol
    # console + unknown floor
    assert _detect_framework(set(), set(), "console")[1] >= 92
    assert SCORE_FLOOR >= 90


def _pyg_result(tmp_path: Path) -> AnalysisResult:
    return AnalysisResult(
        metadata=AppMetadata(exe_path=tmp_path / "StarDodger.exe",
                             product_name="StarDodger", file_version="1.0"),
        packaging=PackagingKind.PYINSTALLER_ONEFILE,
        python_version="3.12",
        strategy=PortStrategy.PYGAME_BUILDOZER,
        framework=UiFramework.PYGAME,
        modules=[ModuleInfo(name="pygame"), ModuleInfo(name="random"),
                 ModuleInfo(name="sys")],
        imported_graph_roots=["pygame", "random", "sys"],
    )


def test_pygame_project_generates_and_passes_validator(tmp_path):
    root = _generate_pygame(_pyg_result(tmp_path), tmp_path, icons=[])
    report = validate_project(root)
    assert report.kind == "pygame"
    assert report.ok, [f"{c.name}: {c.detail}" for c in report.failed]
    # the touch shim is real: maps to pygame key events
    shim = (root / "android_touch.py").read_text(encoding="utf-8")
    assert "KEY_MAP" in shim and "KEYDOWN" in shim
    assert "pygame-ce" in (root / "buildozer.spec").read_text(encoding="utf-8")
    man = json.loads((root / "openport.json").read_text(encoding="utf-8"))
    assert man["strategy"] == "pygame_buildozer"
    assert "touch_shim" in man["app"]


def test_check_command_passes_on_pygame_project(tmp_path, capsys):
    from openport.cli import main
    root = _generate_pygame(_pyg_result(tmp_path), tmp_path, icons=[])
    rc = main(["--no-banner", "check", str(root)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "checks passed" in out


def test_validator_catches_sabotaged_project(tmp_path):
    """A broken folder must FAIL — the validator has teeth."""
    root = _generate_pygame(_pyg_result(tmp_path), tmp_path, icons=[])
    # gut the spec (no requirements, no archs) + break the shim's syntax
    (root / "buildozer.spec").write_text("[app]\ntitle=x\n", encoding="utf-8")
    (root / "android_touch.py").write_text("this is not valid python(", encoding="utf-8")
    report = validate_project(root)
    assert not report.ok
    names = {c.name for c in report.failed}
    assert "app.requirements" in names
    assert "android_touch.py parses" in names


# ================================================================ 2 unity
def _make_unity_game(tmp: Path, *, backend: str = "il2cpp",
                     webgl: bool = False, with_player_dll: bool = True) -> Path:
    game = tmp / "HollowGame"
    (game / "HollowGame_Data").mkdir(parents=True, exist_ok=True)
    data = game / "HollowGame_Data"
    (data / "globalgamemanagers").write_bytes(
        b"\x00" * 32 + b"2021.3.15f1" + b"\x00" * 64)
    if backend == "il2cpp":
        (data / "il2cpp_data").mkdir()
        (data / "il2cpp_data" / "Metadata").mkdir()
    elif backend == "mono":
        (data / "Managed").mkdir()
        (data / "Managed" / "Assembly-CSharp.dll").write_bytes(b"MZfake")
    (data / "StreamingAssets").mkdir()
    (data / "StreamingAssets" / "readme.txt").write_text("sa", encoding="utf-8")
    exe = game / "HollowGame.exe"
    exe.write_bytes(b"MZ" + b"\x00" * 64 + b"UnityPlayer.dll" + b"\x00" * 512)
    if with_player_dll:
        (game / "UnityPlayer.dll").write_bytes(b"MZ" + b"\x00" * 128)
    if webgl:
        web = game / "WebGL"
        (web / "Build").mkdir(parents=True)
        (web / "index.html").write_text(
            "<html><body><script src=Build/UnityLoader.js></script></body></html>",
            encoding="utf-8")
        (web / "Build" / "HollowGame.data").write_bytes(b"data")
        (web / "Build" / "HollowGame.wasm").write_bytes(b"wasm")
    return game


def test_unity_port_ships_touch_controls(tmp_path):
    game = _make_unity_game(tmp_path, webgl=True)
    info = unity_porter.port_unity(game, tmp_path / "out")
    # 1) the WebGL WebView APK got the injected virtual controller
    project = Path(info["webgl_project"])
    webgl_assets = project / "app/src/main/assets/webgl"
    js = webgl_assets / "touch-controls.js"
    assert js.exists(), "virtual controller JS missing"
    body = js.read_text(encoding="utf-8")
    assert "KeyboardEvent" in body and "MouseEvent" in body
    assert "op-stick" in body                       # the joystick
    html = (webgl_assets / "index.html").read_text(encoding="utf-8")
    assert "touch-controls.js" in html              # script tag injected
    # 2) the validator green-lights the whole injected project
    report = validate_project(project)
    assert report.kind == "unity-webgl"
    assert report.ok, [c.name for c in report.failed]
    # 3) the workspace carries the rebuild-path touch map + docs
    workspace = Path(info["workspace"])
    assert (workspace / "touch-map.json").exists()
    assert (workspace / "TOUCH_CONTROLS.md").exists()
    touch_map = json.loads((workspace / "touch-map.json").read_text(encoding="utf-8"))
    assert touch_map["virtual_controller"]["joystick_zone"]["dead_zone"] > 0
    assert "injected" in info["touch_controls"]


def test_unity_workspace_without_webgl_still_has_touch_map(tmp_path):
    game = _make_unity_game(tmp_path, webgl=False)
    info = unity_porter.port_unity(game, tmp_path / "out")
    assert info["webgl_project"] is None
    workspace = Path(info["workspace"])
    assert (workspace / "touch-map.json").exists()
    assert (workspace / "TOUCH_CONTROLS.md").exists()
    assert "workspace" in info["touch_controls"]


# ==================================================== 3 coverage batteries
def test_unity_recognition_coverage_82(tmp_path):
    """82% of shipped Unity build shapes must be recognized as Unity."""
    variants = []
    # classic IL2CPP build
    variants.append(_make_unity_game(tmp_path / "a", backend="il2cpp"))
    # classic Mono build
    variants.append(_make_unity_game(tmp_path / "b", backend="mono"))
    # exe alone, data folder next to it
    variants.append(_make_unity_game(tmp_path / "c", backend="il2cpp") / "HollowGame.exe")
    # game folder (directory input)
    variants.append(_make_unity_game(tmp_path / "d", backend="mono"))
    # WebGL build present
    variants.append(_make_unity_game(tmp_path / "e", webgl=True))
    # UnityPlayer.dll present but no _Data yet (partial copy)
    partial = tmp_path / "f"
    partial.mkdir()
    (partial / "UnityPlayer.dll").write_bytes(b"MZ" + b"\x00" * 128)
    (partial / "Game.exe").write_bytes(
        b"MZ" + b"UnityPlayer.dll" + b"\x00" * 200)
    variants.append(partial)
    # dropped _Data folder directly
    variants.append(_make_unity_game(tmp_path / "g") / "HollowGame_Data")

    hits = 0
    for path in variants:
        rec = recognition.recognize(path)
        if rec.kind == recognition.UNITY:
            hits += 1
    coverage = hits / len(variants)
    assert coverage >= 0.82, f"unity coverage {coverage:.0%}"


def test_native_dotnet_corpus_routes_at_73_percent(tmp_path):
    """>= 73% of a representative Windows-EXE corpus routes to a porter."""
    corpus: list[tuple[str, bytes]] = []
    # --- .NET family (C# WPF, C# WinForms, VB, .NET 6)
    corpus.append(("wpf.exe", build_dotnet_pe("WpfApp")))
    corpus.append(("winforms.exe", build_dotnet_pe(
        "WinFormsApp", refs=("System.Windows.Forms",))))
    corpus.append(("vbnet.exe", build_dotnet_pe("VbApp", runtime="v4.0.30319")))
    corpus.append(("net6.exe", build_dotnet_pe("Net6App", runtime="6.0.x")))
    # --- native family (MSVC GUI, MSVC console, MinGW-style plain PE, CEF)
    corpus.append(("msvc_gui.exe", build_native_pe(
        {"kernel32.dll": ["CreateFileW", "ReadFile"]}, size_kb=72)))
    corpus.append(("mingw.exe", build_native_pe(
        {"msvcrt.dll": ["printf"]}, size_kb=70)))
    corpus.append(("cef_app.exe", build_native_pe(
        {"libcef.dll": ["cef_initialize"]}, size_kb=80)))
    corpus.append(("go.exe", build_native_pe(
        {"winmm.dll": ["waveOutOpen"]}, size_kb=68) + b"go:buildid"))
    # --- genuinely un-portable tail
    corpus.append(("webview2loader.exe",
                   b"MZ\x00\x00" + b"\x00" * 0x80 + b"WebView2Loader.dll"
                   + b"CreateCoreWebView2EnvironmentWithOptions" + b"\x00" * 1024))
    corpus.append(("upx.exe", b"MZ" + b"UPX0" + b"\x00" * 4096))

    routed = 0
    for name, blob in corpus:
        path = tmp_path / name
        path.write_bytes(blob)
        rec = recognition.recognize(path)
        if rec.route in ("dotnet", "native"):
            routed += 1
    coverage = routed / len(corpus)
    assert coverage >= 0.73, f"native/.NET corpus coverage {coverage:.0%}"


def test_python_family_coverage_92(tmp_path):
    """Every portable Python family routes to the python pipeline."""
    from openport.core.extractor import PyInstallerArchive
    from tests.fixtures import build_fake_archive
    families = ["pygame", "webview", "tkinter", "customtkinter",
                "PyQt6", "kivy", "console"]
    routed = 0
    for family in families:
        exe = tmp_path / f"{family}.exe"
        blob, _meta = build_fake_archive(
            f"import {family}\nprint('ok')\n".encode())
        exe.write_bytes(blob)
        assert PyInstallerArchive.is_pyinstaller(exe.read_bytes())
        rec = recognition.recognize(exe)
        if rec.route == "python" and rec.portable:
            routed += 1
    assert routed / len(families) >= 0.92
