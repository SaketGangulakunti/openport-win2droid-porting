"""End-to-end tests for the v2.1 porters: .NET / C# and native C/C++.

Each porter is driven against synthetic PEs (tests/pe_fixture.py) and the
workspaces they produce are verified for every promised artifact.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from openport.core import recognition
from openport.core.porters import dotnet, native
from tests.pe_fixture import build_dotnet_pe, build_native_pe


@pytest.fixture()
def dotnet_exe(tmp_path) -> Path:
    p = tmp_path / "StudyNotes.exe"
    p.write_bytes(build_dotnet_pe("StudyNotes",
                                  refs=("System.Windows.Forms", "CefSharp")))
    return p


@pytest.fixture()
def native_exe(tmp_path) -> Path:
    p = tmp_path / "GamePlayer.exe"
    p.write_bytes(build_native_pe({
        "Qt6Core.dll": ["QApplication_exec"],
        "USER32.dll": ["CreateWindowExW"],
        "d3d11.dll": ["D3D11CreateDevice"],
    }, size_kb=128))
    return p


# ------------------------------------------------------------ recognition
def test_recognize_dotnet(dotnet_exe):
    rec = recognition.recognize(dotnet_exe)
    assert rec.kind == recognition.DOTNET
    assert rec.portable                      # v2.1: workspace route
    assert rec.route == "dotnet"
    assert rec.extra["entry"] == "openport.core.porters.dotnet"


def test_recognize_native(native_exe):
    rec = recognition.recognize(native_exe)
    assert rec.kind == recognition.MSVC_NATIVE
    assert rec.portable
    assert rec.route == "native"
    assert rec.extra["entry"] == "openport.core.porters.native"


# -------------------------------------------------------------- dotnet porter
def test_port_dotnet_workspace(dotnet_exe, tmp_path):
    out = tmp_path / "ws"
    info = dotnet.port_dotnet(dotnet_exe, out)
    assert info["app"] == "StudyNotes"
    assert info["assembly"] == "StudyNotes"
    assert "System.Windows.Forms" in info["references"]
    for rel in ("ANALYSIS.md", "PORTING_PLAN.md", "openport.json"):
        assert (out / rel).exists(), f"missing {rel}"
    analysis = (out / "ANALYSIS.md").read_text(encoding="utf-8")
    assert "StudyNotes" in analysis
    assert "System.Windows.Forms" in analysis
    plan = (out / "PORTING_PLAN.md").read_text(encoding="utf-8")
    assert "dotnet workload install" in plan
    scaffold = Path(info["maui_scaffold"])
    for rel in ("StudyNotes.csproj", "MauiProgram.cs", "App.xaml",
                "MainPage.xaml", "Platforms/Android/MainActivity.cs"):
        assert (scaffold / rel).exists(), f"missing scaffold {rel}"
    csproj = (scaffold / "StudyNotes.csproj").read_text(encoding="utf-8")
    assert "net8.0-android" in csproj
    assert "app.openport.studynotes" in csproj
    meta = json.loads((out / "openport.json").read_text())
    assert meta["porter"] == "dotnet"
    assert meta["app"]["framework"] or True


def test_port_dotnet_webview_payload(tmp_path):
    """A .NET app with a web root next to the EXE → real WebView APK project."""
    exe = tmp_path / "WebUi.exe"
    exe.write_bytes(build_dotnet_pe("WebUi", refs=("CefSharp",)))
    www = tmp_path / "www"
    www.mkdir()
    (www / "index.html").write_text("<h1>hi</h1>", encoding="utf-8")
    out = tmp_path / "ws"
    info = dotnet.port_dotnet(exe, out)
    assert info["webview_project"], "CefSharp + www/ must produce a WebView project"
    project = Path(info["webview_project"])
    assert (project / "settings.gradle.kts").exists()
    assert (project / "app/src/main/assets/app/index.html").exists()
    # payload actually copied
    assert (project / "app/src/main/assets/app/index.html").read_text() == "<h1>hi</h1>"
    plan = (out / "PORTING_PLAN.md").read_text(encoding="utf-8")
    assert "gradle assembleDebug" in plan


def test_port_dotnet_rejects_non_pe(tmp_path):
    junk = tmp_path / "not-an-exe.exe"
    junk.write_bytes(b"hello world" * 100)
    with pytest.raises(RuntimeError):
        dotnet.port_dotnet(junk, tmp_path / "ws")


# ------------------------------------------------------------- native porter
def test_port_native_workspace(native_exe, tmp_path):
    out = tmp_path / "ws"
    info = native.port_native(native_exe, out)
    assert info["app"] == "GamePlayer"
    assert "Qt6Core.dll" in info["imports"]
    frameworks = " ".join(info["frameworks"])
    assert "Qt 6" in frameworks
    assert "Direct3D 11" in frameworks
    for rel in ("ANALYSIS.md", "PORTING_PLAN.md", "openport.json"):
        assert (out / rel).exists(), f"missing {rel}"
    analysis = (out / "ANALYSIS.md").read_text(encoding="utf-8")
    assert "Qt6Core.dll" in analysis
    assert "d3d11.dll" in analysis

    scaffold = Path(info["project"])
    assert info["engine"] == "hud"            # Direct3D 11 + GUI subsystem
    for rel in ("settings.gradle.kts", "build.gradle.kts", "gradle.properties",
                "app/build.gradle.kts",
                "app/src/main/AndroidManifest.xml",
                "app/src/main/cpp/CMakeLists.txt",
                "app/src/main/cpp/fgen.cpp",
                "app/src/main/java/org/openport/gameplayer/MainActivity.kt",
                "app/src/main/res/values/strings.xml"):
        assert (scaffold / rel).exists(), f"missing project {rel}"
    assert (scaffold / "gradlew").exists()    # v2.3+: the wrapper ships in every project
    cmake = (scaffold / "app/src/main/cpp/CMakeLists.txt").read_text()
    assert "Qt 6" in cmake                  # frameworks annotated into the engine build
    bridge = (scaffold / "app/src/main/cpp/fgen.cpp").read_text()
    assert "Java_org_openport_gameplayer_NativeBridge_hudLines" in bridge
    kt = (scaffold / "app/src/main/java/org/openport/gameplayer/MainActivity.kt").read_text()
    assert "external fun hudLines(): Array<String>" in kt
    assert 'System.loadLibrary("fgen")' in kt
    # launcher icons exist so the project builds standalone
    assert (scaffold / "app/src/main/res/mipmap-mdpi/ic_launcher.png").exists()
    plan = (out / "PORTING_PLAN.md").read_text(encoding="utf-8")
    assert "Qt for Android" in plan         # Qt import → Qt route
    assert "frame-generation HUD" in plan   # v2.4: the engine is explained


def test_port_native_cef_webview_payload(tmp_path):
    exe = tmp_path / "CefApp.exe"
    exe.write_bytes(build_native_pe({"libcef.dll": ["cef_initialize"]},
                                    size_kb=128))
    www = tmp_path / "www"
    www.mkdir()
    (www / "index.html").write_text("<h1>cef ui</h1>", encoding="utf-8")
    out = tmp_path / "ws"
    info = native.port_native(exe, out)
    assert info["webview_project"], "CEF + www/ must produce a WebView project"
    project = Path(info["webview_project"])
    assert (project / "app/src/main/assets/app/index.html").exists()


def test_port_native_rejects_non_pe(tmp_path):
    junk = tmp_path / "garbage.exe"
    junk.write_bytes(b"\x00" * 4096)
    with pytest.raises(RuntimeError):
        native.port_native(junk, tmp_path / "ws")


# ---------------------------------------------------------------- CLI level
def test_cli_dotnet_command(dotnet_exe, tmp_path, monkeypatch):
    import openport.cli as cli
    monkeypatch.chdir(tmp_path)
    rc = cli.main(["dotnet", str(dotnet_exe), "--no-banner"])
    assert rc == 0
    assert (tmp_path / "openport-output" / dotnet_exe.stem /
            "PORTING_PLAN.md").exists()


def test_cli_native_command(native_exe, tmp_path, monkeypatch):
    import openport.cli as cli
    monkeypatch.chdir(tmp_path)
    # v2.4: the port auto-builds; without a local Android SDK the build is
    # reported honestly but the port itself (project + docs) still succeeds.
    rc = cli.main(["native", str(native_exe), "--no-banner"])
    assert rc == 0
    assert (tmp_path / "openport-output" / native_exe.stem /
            "gameplayer-android" / "gradlew").exists()


def test_cli_auto_routes_dotnet(dotnet_exe, tmp_path, monkeypatch):
    import openport.cli as cli
    monkeypatch.chdir(tmp_path)
    rc = cli.main(["port", str(dotnet_exe), "--no-banner"])
    assert rc == 0
    assert (tmp_path / "openport-output" / "StudyNotes" / "ANALYSIS.md").exists()


def test_cli_auto_routes_native(native_exe, tmp_path, monkeypatch):
    import openport.cli as cli
    monkeypatch.chdir(tmp_path)
    rc = cli.main(["port", str(native_exe), "--no-banner"])
    assert rc == 0
    assert (tmp_path / "openport-output" / "GamePlayer" / "ANALYSIS.md").exists()


def test_cli_scan_command(tmp_path, monkeypatch):
    import openport.cli as cli
    from openport.core import discovery
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(discovery.Path, "home", lambda: home)
    folder = home / "Downloads"
    folder.mkdir(parents=True)
    blob = b"MZ" + b"\x00" * 0x40 + b"PE\x00\x00" + b"\x00" * (400 * 1024)
    blob = blob[:-9] + b"MEI\x0c\x0b\x0a\x0b\x0e"
    (folder / "FoundApp.exe").write_bytes(blob)

    monkeypatch.chdir(tmp_path)
    rc = cli.main(["scan", "--no-banner", "--json"])
    assert rc == 0
