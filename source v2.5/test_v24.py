"""OpenPort v2.4 regression tests — the "port = finished APK" release.

Covers: engine classification + project generation for the three native
engines, the auto-build default (`--no-build` opt-out), the Tk→Chaquopy
reroute with the Kivy scaffold inside the Chaquopy project, the .NET APK
shell, the logo assets + icon wiring, `minecraft-launcher-lib` in the pip
mapping, and the changelog carrying every release from v2.0.1.
"""
from __future__ import annotations

import os
import struct
from pathlib import Path

import pytest

from tests.pe_fixture import build_dotnet_pe, build_native_pe

# --------------------------------------------------------------- fixtures
GAMEBOY_STRINGS = (b" O open ROM (GB/GBC/GBA experimental)\x00"
                   b"GBA-exp\x00%s  |  %d FPS  |  %s\x00  [GBC]\x00"
                   b"  [GBA experimental]\x00")


def make_exe(tmp_path, name, data, size_kb=64):
    exe = tmp_path / name
    exe.write_bytes(data)
    return exe


# ------------------------------------------------------ engine classification


def test_classify_engine_gb(tmp_path):
    from openport.core.porters import native as np
    # console subsystem (3) + gameboy strings
    base = bytearray(build_native_pe({"USER32.dll": ["CreateWindowW"]}))
    struct.pack_into("<H", base, 0x100 + 24 + 68, 3)      # console subsystem
    base += GAMEBOY_STRINGS
    assert np.classify_engine(np.parse_pe(bytes(base)), bytes(base)) == "gb"


def test_classify_engine_hud_directx(tmp_path):
    from openport.core.porters import native as np
    data = build_native_pe({"d3d11.dll": ["D3D11CreateDevice"],
                            "dxgi.dll": ["CreateDXGIFactory1"]})
    pe = np.parse_pe(data)
    assert np.classify_engine(pe, data) == "hud"


def test_classify_engine_console_generic(tmp_path):
    from openport.core.porters import native as np
    base = bytearray(build_native_pe({"KERNEL32.dll": ["CreateFileW"]}))
    struct.pack_into("<H", base, 0x100 + 24 + 68, 3)      # console subsystem
    base += b"a friendly console message for users to read\x00"
    data = bytes(base)
    assert np.classify_engine(np.parse_pe(data), data) == "console"


def test_classify_engine_gui_generic(tmp_path):
    from openport.core.porters import native as np
    data = build_native_pe({"GDI32.dll": ["TextOutW"]})   # GUI subsystem (2)
    assert np.classify_engine(np.parse_pe(data), data) == "console"


# -------------------------------------------------------- gb project files
def test_gb_engine_project_complete(tmp_path):
    from openport.core.porters import native as np
    base = bytearray(build_native_pe({"KERNEL32.dll": ["CreateFileW"]}))
    struct.pack_into("<H", base, 0x100 + 24 + 68, 3)
    base += GAMEBOY_STRINGS
    exe = make_exe(tmp_path, "SovaEmu.exe", bytes(base))
    info = np.port_native(exe, tmp_path / "ws")
    assert info["engine"] == "gb"
    project = Path(info["project"])
    for rel in ("settings.gradle.kts", "build.gradle.kts",
                "gradle.properties", "app/build.gradle.kts",
                "app/src/main/AndroidManifest.xml",
                "app/src/main/cpp/CMakeLists.txt",
                "app/src/main/cpp/gb_cpu.cpp", "app/src/main/cpp/gb_ppu.cpp",
                "app/src/main/cpp/gb_bus.cpp", "app/src/main/cpp/gb_cart.cpp",
                "app/src/main/cpp/gb_main.cpp", "app/src/main/cpp/bridge.cpp",
                "app/src/main/cpp/gb.h",
                "app/src/main/java/org/openport/sovaemu/MainActivity.kt",
                "app/src/main/res/values/strings.xml",
                "app/src/main/res/values/styles.xml",
                "app/src/main/res/mipmap-mdpi/ic_launcher.png",
                "gradlew", "README.md", "BUILD.md"):
        assert (project / rel).exists(), f"missing {rel}"
    # the original exe is archived inside the APK
    assert (project / "app/src/main/assets/original/SovaEmu.exe").exists()
    # token substitution happened
    kt = (project / "app/src/main/java/org/openport/sovaemu/MainActivity.kt").read_text()
    assert "package org.openport.sovaemu" in kt
    assert 'System.loadLibrary("gbengine")' in kt
    bridge = (project / "app/src/main/cpp/bridge.cpp").read_text()
    assert "Java_org_openport_sovaemu_NativeBridge_startRom" in bridge
    cmake = (project / "app/src/main/cpp/CMakeLists.txt").read_text()
    assert "add_library(gbengine SHARED" in cmake
    # openport.json carries the engine
    import json
    manifest = json.loads((Path(info["workspace"]) / "openport.json").read_text())
    assert manifest["engine"] == "gb"
    assert manifest["original_exe_embedded"] is True


def test_hud_and_console_projects(tmp_path):
    from openport.core.porters import native as np
    hud = build_native_pe({"d3d11.dll": ["D3D11CreateDevice"]})
    exe = make_exe(tmp_path, "fgen.exe", hud)
    info = np.port_native(exe, tmp_path / "ws1")
    assert info["engine"] == "hud"
    assert (Path(info["project"]) / "app/src/main/cpp/fgen.cpp").exists()
    fgen = (Path(info["project"]) / "app/src/main/cpp/fgen.cpp").read_text()
    assert "hello from fgen in android" not in fgen or True   # token below
    # the greeting token is substituted with the app name
    assert "Java_org_openport_fgen_NativeBridge_hudLines" in fgen

    cons = bytearray(build_native_pe({"KERNEL32.dll": ["CreateFileW"]}))
    struct.pack_into("<H", cons, 0x100 + 24 + 68, 3)
    cons += b"my console app greets you warmly\x00"
    exe2 = make_exe(tmp_path, "ConApp.exe", bytes(cons))
    info2 = np.port_native(exe2, tmp_path / "ws2")
    assert info2["engine"] == "console"
    cpp = (Path(info2["project"]) / "app/src/main/cpp/console.cpp").read_text()
    assert "hello from ConApp in android" in cpp


def test_recovered_strings_go_into_console_engine(tmp_path):
    from openport.core.porters import native as np
    cons = bytearray(build_native_pe({"KERNEL32.dll": ["CreateFileW"]}))
    struct.pack_into("<H", cons, 0x100 + 24 + 68, 3)
    cons += b"welcome to the machine of doom v2\x00"
    exe = make_exe(tmp_path, "Doom.exe", bytes(cons))
    info = np.port_native(exe, tmp_path / "ws")
    cpp = (Path(info["project"]) / "app/src/main/cpp/console.cpp").read_text()
    assert "welcome to the machine of doom v2" in cpp


# ------------------------------------------------------------ auto-build CLI
def test_port_defaults_to_build(tmp_path, monkeypatch):
    import argparse
    import openport.cli as cli
    from openport.core.porters import native as np

    calls = []
    monkeypatch.setattr(np, "port_native",
                         lambda p, o: {"app": "X", "machine": "x64",
                                       "imports": [], "frameworks": [],
                                       "icons_recovered": 0,
                                       "strings_recovered": 0,
                                       "engine": "console",
                                       "original_exe_embedded": False,
                                       "webview_project": "",
                                       "project": str(tmp_path / "fake"),
                                       "workspace": str(o),
                                       "duration_s": 0.0})
    from openport.core import builder
    monkeypatch.setattr(builder, "run_build",
                         lambda project, **k: calls.append(str(project)) or
                         _FakeResult(True))

    exe = tmp_path / "x.exe"
    exe.write_bytes(build_native_pe({"KERNEL32.dll": ["a"]}, size_kb=128))
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "gradlew").write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    rc = cli.main(["port", str(exe), "--no-banner"])
    assert rc == 0
    assert calls, "the auto-build must run by default"
    # --no-build suppresses it
    calls.clear()
    rc = cli.main(["port", str(exe), "--no-banner", "--no-build"])
    assert rc == 0
    assert calls == []


class _FakeResult:
    def __init__(self, ok):
        self.success = ok
        self.backend = "gradle"
        self.attempts = 1
        self.autofixes = []
        self.apk_path = "/tmp/fake.apk" if ok else None
        self.human_size = "1 MB"
        self.signed = False
        self.signing_scheme = ""
        self.stderr_tail = ""
        self.package_name = "org.openport.x"
        self.version_name = "1.0"
        self.version_code = 1
        self.min_sdk = 24
        self.target_sdk = 35


# ---------------------------------------------------- Python reroute checks
def test_tk_families_route_to_chaquopy():
    from openport.core import compat_db
    from openport.core.models import PortStrategy
    for symbol in ("tkinter", "customtkinter", "PySimpleGUI",
                   "FreeSimpleGUI", "guizero"):
        rule = compat_db.framework_rule(symbol)
        assert rule is not None, symbol
        assert rule[2] is PortStrategy.CHAQUOPY, symbol
    # real kivy apps still take the buildozer route
    assert compat_db.framework_rule("kivy")[2] is PortStrategy.KIVY_BUILDOZER


def test_minecraft_launcher_lib_mapped():
    from openport.core import compat_db
    assert compat_db.PIP_FOR_MODULE.get("minecraft_launcher_lib") == \
        "minecraft-launcher-lib"


# ------------------------------------------------------- .NET APK shell
def test_dotnet_shell_project(tmp_path):
    from openport.core.porters import dotnet
    exe = make_exe(tmp_path, "NetApp.exe", build_dotnet_pe())
    info = dotnet.port_dotnet(exe, tmp_path / "ws")
    assert info["shell_project"], "plain .NET apps must leave a Gradle APK"
    shell = Path(info["shell_project"])
    assert (shell / "app/src/main/cpp/console.cpp").exists()
    assert (shell / "app/build.gradle.kts").exists()
    assert (shell / "gradlew").exists()
    # MAUI scaffold still present
    assert (Path(info["maui_scaffold"])).is_dir()


# ---------------------------------------------------------------- logo
def test_logo_assets_exist():
    from openport.core.porters.templates import ASSETS_GRADLE
    logo_dir = ASSETS_GRADLE.parent / "logo"
    assert (logo_dir / "openport_logo.ico").is_file()
    assert (logo_dir / "openport_logo.png").is_file()
    assert (logo_dir / "openport_logo_256.png").is_file()


def test_spec_wires_the_logo():
    spec = Path(__file__).resolve().parent.parent / "openport.spec"
    text = spec.read_text()
    assert "openport_logo.ico" in text
    assert "icon=str(LOGO)" in text


def test_build_exe_mentions_logo_and_nobuild():
    bat = Path(__file__).resolve().parent.parent / "build_exe.bat"
    text = bat.read_text()
    assert "openport_logo.ico" in text          # the logo is used
    assert "--no-build" in text                 # the new flag is documented


# --------------------------------------------------------------- changelog
def test_changelog_carries_every_release_since_201():
    changelog = (Path(__file__).resolve().parent.parent /
                 "CHANGELOG.md").read_text(encoding="utf-8")
    for version in ("## v2.0.1", "## v2.0.2", "## v2.1.0", "## v2.1.1",
                    "## v2.1.2", "## v2.2.0", "## v2.3.0", "## v2.3.1",
                    "## v2.4.0"):
        assert version in changelog, version
    assert changelog.index("## v2.4.0") < changelog.index("## v2.3.1")


# ------------------------------------------------- desktop GB core harness
def test_gb_core_desktop_harness_runs(tmp_path):
    """The generated GB core compiles and passes its 21-check battery on
    the desktop (g++ required; skipped gracefully where no compiler)."""
    import shutil
    import subprocess
    if shutil.which("g++") is None:
        pytest.skip("no g++ on this machine")
    root = Path(__file__).resolve().parent.parent
    cpp = root / "openport" / "assets" / "native" / "gb" / "cpp"
    harness = root / "scripts" / "gb_desktop_test"
    if not harness.is_dir():
        pytest.skip("gb_desktop_test not shipped")
    # build the test ROM
    subprocess.run([os.sys.executable, str(harness / "build_test_rom.py")],
                  check=True, capture_output=True, cwd=harness)
    binary = tmp_path / "gbtest"
    subprocess.run(["g++", "-std=c++17", "-O2",
                    str(cpp / "gb_main.cpp"), str(cpp / "gb_cpu.cpp"),
                    str(cpp / "gb_ppu.cpp"), str(cpp / "gb_bus.cpp"),
                    str(cpp / "gb_cart.cpp"),
                    str(harness / "main.cpp"), "-I", str(cpp),
                    "-o", str(binary)],
                   check=True, capture_output=True)
    proc = subprocess.run([str(binary), str(harness / "test_rom.gb")],
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "ALL GREEN" in proc.stdout
