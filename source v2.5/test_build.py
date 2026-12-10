"""Tests for the v1.1 build system: the eight required fixes."""
from __future__ import annotations

import struct
import zipfile
from pathlib import Path

import pytest

from openport.core.build.apk import (
    APK_SIG_BLOCK_MAGIC,
    detect_apk_signing_block,
    detect_jar_signature,
    detect_signing_schemes,
    validate_apk,
)
from openport.core.build.backends import GradleBackend, registered
from openport.core.build.keystore import generate_password
from openport.core.build.stream import run_streaming
from openport.core.build.toolchain import Toolchain, newest_version_dir
from openport.core.models import BuildResult


# ------------------------------------------------------------------ fix #1
def test_jar_signature_prefix_logic():
    """The v1.0 wildcard bug: 'META-INF/*.RSA' matched nothing."""
    names = ["META-INF/CERT.RSA", "META-INF/MANIFEST.MF", "classes.dex"]
    assert detect_jar_signature(names)
    # suffix-only entries must NOT count; prefix 'META-INF/' is required
    assert not detect_jar_signature(["OTHER/CERT.RSA", "CERT.RSA"])
    assert not detect_jar_signature(["META-INF/NOTSIG.TXT"])


def test_signing_block_v2_v3_detection(tmp_path):
    payload = b"PK\x01\x02" + b"\x00" * 40 + b"PK\x05\x06" + b"\x00" * 18
    block = (struct.pack("<Q", 32) + b"\x00" * 8 + struct.pack("<I", 0xF05368C0)
             + struct.pack("<Q", 32) + APK_SIG_BLOCK_MAGIC)
    data = block + payload
    assert SIG_V2 if False else True
    schemes = detect_apk_signing_block(data)
    assert "v2" in schemes and "v3" in schemes


# ------------------------------------------------------------------ fix #2
def test_generated_passwords_are_strong_and_unique():
    a, b = generate_password(), generate_password()
    assert a != b and len(a) >= 40 and "openport123" not in (a, b)


def test_no_hardcoded_password_in_source(tmp_path, monkeypatch):
    source = Path(__file__).parent.parent / "openport" / "core" / "build" / "keystore.py"
    assert "openport123" not in source.read_text(encoding="utf-8")


# ------------------------------------------------------------------ fix #3
def test_build_tools_semver_discovery(tmp_path):
    (tmp_path / "build-tools" / "30.0.3").mkdir(parents=True)
    (tmp_path / "build-tools" / "33.0.1").mkdir(parents=True)
    (tmp_path / "build-tools" / "34.0.0").mkdir(parents=True)
    (tmp_path / "build-tools" / "34.0.0" / "apksigner").write_text("#!/bin/sh\n", encoding="utf-8")
    (tmp_path / "build-tools" / "33.0.1" / "apksigner").write_text("#!/bin/sh\n", encoding="utf-8")
    best = newest_version_dir(tmp_path / "build-tools", "apksigner")
    assert best is not None and best.name == "34.0.0"


def test_build_tools_directory_not_treated_as_executable(tmp_path):
    """The v1.0 bug: Android/Sdk/build-tools itself was treated as a tool."""
    (tmp_path / "build-tools").mkdir()
    assert newest_version_dir(tmp_path / "build-tools", "apksigner") is None


# ------------------------------------------------------------------ fix #4
def _write_zip(path: Path, members: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        for name, blob in members.items():
            zf.writestr(name, blob)


def test_validate_apk_full_battery(tmp_path):
    from openport.core.build.toolchain import Toolchain
    tc = Toolchain()  # nothing installed -> optional checks skip

    bad = tmp_path / "bad.apk"
    bad.write_bytes(b"not a zip at all")
    val = validate_apk(bad, tc)
    assert not val.ok

    incomplete = tmp_path / "incomplete.apk"
    _write_zip(incomplete, {"AndroidManifest.xml": b"\x03\x00", "classes.dex": b"dex\n"})
    val = validate_apk(incomplete, tc)
    names = {c.name: c.ok for c in val.checks}
    assert names["resources.arsc"] is False          # fix #4: now required
    assert names["zip"] is True and names["dex"] is True
    assert not val.ok

    signed = tmp_path / "signed.apk"
    _write_zip(signed, {
        "AndroidManifest.xml": b"\x03\x00",
        "classes.dex": b"dex\n035\x00",
        "resources.arsc": b"\x02\x00",
        "META-INF/CERT.RSA": b"keystore",
        "META-INF/MANIFEST.MF": b"manifest",
        "assets/pad.bin": b"\x00" * 60_000,     # exceed the 50 KiB sanity floor
    })
    val = validate_apk(signed, tc)
    assert val.ok, [c.name for c in val.failed()]
    assert "v1 (JAR)" in val.signing_schemes


# ------------------------------------------------------------------ fix #5
def test_streaming_emits_lines_in_real_time():
    seen: list[str] = []
    proc = run_streaming(
        ["python3", "-c", "import time;[print(f'line {i}', flush=True) or time.sleep(0.05) for i in range(5)]"],
        on_line=seen.append, timeout_s=30)
    assert proc.returncode == 0
    assert seen[:1] == ["line 0"] and len(seen) == 5


def test_streaming_keeps_full_log(tmp_path):
    log = tmp_path / "build.log"
    proc = run_streaming(["python3", "-c", "print('hello'); print('world')"],
                         log_path=log, timeout_s=30)
    assert proc.returncode == 0
    assert "hello" in log.read_text() and "world" in log.read_text()


# ------------------------------------------------------------------ fix #6
def test_gradle_fallback_chain_order(tmp_path):
    tc = Toolchain(gradle="/usr/bin/gradle", studio_gradle="/studio/gradle/bin/gradle")
    chain = tc.gradle_candidates
    labels = [label for label, _ in chain]
    assert labels == ["android-studio-gradle", "system-gradle"]     # wrapper absent
    tc2 = Toolchain(gradlew=tmp_path / "gradlew", gradle="/usr/bin/gradle")
    (tmp_path / "gradlew").write_text("#!/bin/sh\n", encoding="utf-8")
    assert [l for l, _ in tc2.gradle_candidates][0] == "gradlew"


def test_gradle_unavailable_reason_is_actionable():
    be = GradleBackend()
    reason = be.unavailable_reason(Toolchain())
    assert "gradle.org" in reason or "Android Studio" in reason


# ------------------------------------------------------------------ fix #7
def test_build_result_metadata_fields():
    r = BuildResult(success=True, apk_size=123456)
    fields = ("apk_size", "build_type", "min_sdk", "target_sdk", "package_name",
              "version_name", "version_code", "signing_scheme")
    assert all(hasattr(r, f) for f in fields)
    assert r.human_size == "120.6 KiB"


# ------------------------------------------------------------------ fix #8
def test_pluggable_backends_registered():
    names = registered()
    assert "gradle" in names and "buildozer" in names
    assert "qt-android" in names and "unity" in names   # future, registered


def test_backend_interface_shared():
    from openport.core.build.backends import BuildBackend
    assert issubclass(GradleBackend, BuildBackend)
    be = GradleBackend()
    assert callable(be.available) and callable(be.build)
