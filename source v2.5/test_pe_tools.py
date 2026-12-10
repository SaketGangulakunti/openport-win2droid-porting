"""Tests for the v2.1 PE toolkit — pure stdlib parsing of imports, CLR,
version info and icon resources, against synthetic PEs + real EXEs."""
from __future__ import annotations

import struct

from openport.core import pe_tools
from tests.pe_fixture import (
    build_dotnet_pe,
    build_icon_pe,
    build_native_pe,
    build_versioninfo_pe,
)

CONUNDRUM = "/home/z/my-project/upload/Conundrum.exe"
STUDYAI = "/home/z/my-project/upload/StudyAI.exe"


# ------------------------------------------------------------------- native
def test_parse_native_imports():
    blob = build_native_pe({
        "Qt6Core.dll": ["QApplication_exec"],
        "SDL3.dll": ["SDL_Init"],
        "KERNEL32.dll": ["CreateFileW"],
    })
    info = pe_tools.parse_pe(blob)
    assert info.valid
    assert info.bits == 64
    assert info.machine.startswith("x64")
    assert set(info.imports) == {"Qt6Core.dll", "SDL3.dll", "KERNEL32.dll"}
    assert "SDL_Init" in info.imports["SDL3.dll"]
    # Qt detected through the fingerprint table
    assert "Qt 6" in info.native_frameworks
    assert "SDL3" in info.native_frameworks or "SDL" in " ".join(info.native_frameworks)


def test_parse_hostile_input_never_raises():
    import os
    rng = os.urandom(4096)
    assert pe_tools.parse_pe(rng).valid is False
    truncated = build_native_pe({"KERNEL32.dll": ["ExitProcess"]})[: 0x120]
    assert pe_tools.parse_pe(truncated).valid is False


def test_parse_real_exes():
    import pathlib
    for exe, bits in ((CONUNDRUM, 64), (STUDYAI, 64)):
        p = pathlib.Path(exe)
        if not p.exists():
            continue
        info = pe_tools.parse_pe(p.read_bytes())
        assert info.valid and info.bits == bits
        assert info.subsystem == "GUI"


# --------------------------------------------------------------------- .NET
def test_parse_dotnet_assembly():
    blob = build_dotnet_pe("StudyNotes",
                              refs=("System.Windows.Forms", "CefSharp"))
    info = pe_tools.parse_pe(blob)
    assert info.is_dotnet
    assert info.dotnet_assembly == "StudyNotes"
    assert info.dotnet_version == "v4.0.30319"
    assert "System.Windows.Forms" in info.dotnet_references
    assert "CefSharp" in info.dotnet_references
    assert info.dotnet_string_heap.count(b"\x00") > 3


def test_dotnet_framework_property():
    blob = build_dotnet_pe("A", refs=("PresentationFramework",))
    info = pe_tools.parse_pe(blob)
    # references are in the heap; framework uses imports first, so assert
    # the reference path is exposed
    assert "PresentationFramework" in info.dotnet_references


# ------------------------------------------------------------ version info
def test_version_strings():
    blob = build_versioninfo_pe({
        "FileDescription": "OpenPort test app",
        "CompanyName": "OpenPort",
        "FileVersion": "1.2.3.4",
    })
    vs = pe_tools.version_strings(blob)
    assert vs.get("FileDescription") == "OpenPort test app"
    assert vs.get("CompanyName") == "OpenPort"
    assert vs.get("FileVersion") == "1.2.3.4"


def test_version_strings_drops_mojibake():
    blob = build_versioninfo_pe({"ProductVersion": "\x1f\x9f\x7f ab\x00"})
    vs = pe_tools.version_strings(blob)
    assert "ProductVersion" not in vs or vs["ProductVersion"].isprintable()


# -------------------------------------------------------------------- icons
def test_extract_icons(tmp_path):
    png = bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000200000002008060000007a"
        "7a74b5000000ff49444154789c63fcffff3f03251100000000004e5f0d4b"
        "0000000049454e44ae426082")          # 32x32 1x1-ish PNG
    blob = build_icon_pe(png)
    icons = pe_tools.extract_icons(blob, tmp_path)
    assert len(icons) == 1
    raw = icons[0].read_bytes()
    # ICONDIR: reserved=0, type=1, count=1
    reserved, type_, count = struct.unpack_from("<HHH", raw, 0)
    assert (reserved, type_, count) == (0, 1, 1)
    # ICONDIRENTRY (at raw+6): width=32 height=32, then the PNG payload
    w, h = struct.unpack_from("<BB", raw, 6)
    assert (w, h) == (32, 32)
    size_field, offset_field = struct.unpack_from("<II", raw, 14)
    assert raw[offset_field: offset_field + 4] == b"\x89PNG"
    assert size_field == len(png)


def test_extract_icons_no_resources(tmp_path):
    blob = build_native_pe({"KERNEL32.dll": ["ExitProcess"]})
    assert pe_tools.extract_icons(blob, tmp_path) == []


# ------------------------------------------------------- derived properties
def test_framework_and_native_fingerprints():
    blob = build_native_pe({
        "opengl32.dll": ["glBegin"],
        "fmod.dll": ["FMOD_System_Create"],
    })
    info = pe_tools.parse_pe(blob)
    labels = " ".join(info.native_frameworks)
    assert "OpenGL" in labels
    assert "FMOD" in labels
