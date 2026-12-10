"""Tests for the v2.3 self-fixing build mode (core/build/autofix.py).

Covers, without ever invoking real Gradle:
* diagnosis — every rule class matches its real-world failure text;
* fix application — each fix mutates a temp project correctly;
* the engine loop — diagnose → fix → retry, recorded on the BuildResult;
* the facade — `builder.run_build(auto_fix=...)` routes through the engine.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from openport.core.build import autofix as af
from openport.core.build.autofix import (AutoFixEngine, FixOutcome,
                                         diagnose, set_gradle_property,
                                         write_local_properties)
from openport.core.build.toolchain import Toolchain
from openport.core.models import BuildResult


# --------------------------------------------------------------- diagnosis
REAL_FAILURES = {
    "sdk-location": "FAILURE: Build failed with an exception. "
                    "* What went wrong: SDK location not found. Define a valid "
                    "SDK location with an ANDROID_HOME environment variable.",
    "daemon-died": "The Daemon has terminated unexpectedly",
    "jvm-memory": "java.lang.OutOfMemoryError: Java heap space",
    "jdk-mismatch": "error: invalid source release: 17",
    "dependency-cache": "Dependency resolution failed "
                        "because of corrupted Gradle cache / Could not resolve "
                        "all artifacts",
    "licenses": "To build this project, accept the license agreements and "
                "finish the licenses of some components are not accepted",
    "platform-missing": "Failed to find target with hash string 'android-34'",
    "namespace-missing": "A problem occurred configuring project ':app'. "
                        "> Namespace not specified. Specify a namespace",
    "gradle-too-old": "Minimum supported Gradle version is 8.7. Current version "
                      "is 7.6",
    "locked-dirs": "Unable to delete directory "
                   "/app/build/intermediates/merged_manifests",
}


@pytest.mark.parametrize("rule_id,text", sorted(REAL_FAILURES.items()))
def test_diagnose_matches_every_rule_class(rule_id, text):
    ids = {r.rule_id for r in diagnose(text).rules}
    assert rule_id in ids


def test_diagnose_unknown_output_matches_nothing():
    assert diagnose("some random unhandled failure text").rules == []


def test_gradlew_permission_rule_matches():
    ids = {r.rule_id for r in diagnose("/bin/sh: ./gradlew: Permission denied").rules}
    assert "gradlew-perm" in ids


def test_diagnosis_summary_lists_ids():
    assert "sdk-location" in diagnose(REAL_FAILURES["sdk-location"]).summary


# ------------------------------------------------------------ fix helpers
def test_write_local_properties_escapes_windows_paths(tmp_path):
    write_local_properties(tmp_path, Path("C:/Users/saket/Android/Sdk"))
    text = (tmp_path / "local.properties").read_text()
    assert text.startswith("sdk.dir=")
    assert "C:" not in text[8:] or "\\:" in text   # colon escaped for Java


def test_set_gradle_property_replaces_and_creates(tmp_path):
    (tmp_path / "gradle.properties").write_text(
        "org.gradle.jvmargs=-Xmx2048m\nkotlin.code.style=official\n")
    set_gradle_property(tmp_path, "org.gradle.jvmargs", "-Xmx1024m")
    set_gradle_property(tmp_path, "org.gradle.java.home", "/usr/lib/jvm/17")
    text = (tmp_path / "gradle.properties").read_text()
    assert "org.gradle.jvmargs=-Xmx1024m" in text
    assert "org.gradle.java.home=/usr/lib/jvm/17" in text
    assert "kotlin.code.style=official" in text
    assert "-Xmx2048m" not in text


# ------------------------------------------------------------ fix rules
def _project(tmp_path: Path) -> Path:
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "build.gradle.kts").write_text(
        'plugins { id("com.android.application") }\n'
        'android {\n    compileSdk 35\n    defaultConfig {\n'
        '        applicationId "app.openport.demo"\n'
        '        targetSdk 35\n    }\n}\n')
    return tmp_path


def test_fix_sdk_location_writes_properties(tmp_path):
    project = _project(tmp_path)
    tc = Toolchain(sdk=Path("/opt/android-sdk"))
    outcome = af._fix_sdk_location(project, tc, "SDK location not found")
    assert outcome is not None
    assert "sdk.dir=/opt/android-sdk" in (project / "local.properties").read_text()
    assert outcome.env_updates["ANDROID_HOME"] == "/opt/android-sdk"


def test_fix_sdk_location_needs_sdk(tmp_path):
    outcome = af._fix_sdk_location(tmp_path, Toolchain(), "SDK location not found")
    assert outcome is None


def test_fix_memory_caps_jvm(tmp_path):
    project = _project(tmp_path)
    outcome = af._fix_memory(project, Toolchain(), "OutOfMemoryError")
    assert outcome is not None
    assert "--no-daemon" in outcome.extra_args
    assert "org.gradle.jvmargs=-Xmx1536m" in (project / "gradle.properties").read_text()


def test_fix_jdk_pins_home(tmp_path, monkeypatch):
    project = _project(tmp_path)
    monkeypatch.setattr(af, "_find_jdk_homes", lambda: [Path("/usr/lib/jvm/temurin-17")])
    monkeypatch.setattr(af, "_jdk_major", lambda home: 17)
    outcome = af._fix_jdk(project, Toolchain(), "invalid source release: 17")
    assert outcome is not None
    props = (project / "gradle.properties").read_text()
    assert "org.gradle.java.home=" in props
    assert "temurin-17" in props
    assert outcome.env_updates["JAVA_HOME"].endswith("temurin-17")


def test_fix_jdk_without_any_jdk(tmp_path, monkeypatch):
    monkeypatch.setattr(af, "_find_jdk_homes", lambda: [])
    assert af._fix_jdk(tmp_path, Toolchain(), "invalid source release: 17") is None


def test_fix_namespace_injects_into_gradle(tmp_path):
    project = _project(tmp_path)
    assert af._fix_namespace(project, Toolchain(), "Namespace not specified") is not None
    text = (project / "app" / "build.gradle.kts").read_text()
    assert 'namespace = "app.openport.demo"' in text
    # idempotent — a second run has nothing to inject
    assert af._fix_namespace(project, Toolchain(), "Namespace not specified") is None


def test_fix_platform_lowers_sdk_levels(tmp_path, monkeypatch):
    project = _project(tmp_path)
    sdk = tmp_path / "sdk"
    platforms = sdk / "platforms" / "android-33"
    platforms.mkdir(parents=True)
    tc = Toolchain(sdk=sdk)
    monkeypatch.setattr(af, "_sdkmanager", lambda t: None)   # no sdkmanager
    outcome = af._fix_platform(project, tc,
                               "Failed to find target with hash string 'android-35'")
    assert outcome is not None
    text = (project / "app" / "build.gradle.kts").read_text()
    assert "compileSdk 33" in text and "compileSdk 35" not in text
    assert "targetSdk 33" in text


def test_fix_gradle_version_bumps_wrapper(tmp_path):
    project = _project(tmp_path)
    wrapper = project / "gradle" / "wrapper" / "gradle-wrapper.properties"
    wrapper.parent.mkdir(parents=True)
    wrapper.write_text(
        "distributionUrl=https\\://services.gradle.org/distributions/gradle-7.6-bin.zip\n")
    outcome = af._fix_gradle_version(project, Toolchain(),
                                     "Minimum supported Gradle version is 8.7")
    assert outcome is not None
    assert "gradle-8.7-bin.zip" in wrapper.read_text()


def test_fix_gradlew_exec_chmods_posix(tmp_path):
    gw = tmp_path / "gradlew"
    gw.write_text("#!/bin/sh\n")
    gw.chmod(0o644)
    outcome = af._fix_gradlew_exec(tmp_path, Toolchain(), "Permission denied")
    assert outcome is not None
    assert gw.stat().st_mode & 0o111


def test_fix_locked_dirs_removes_build_outputs(tmp_path):
    stale = tmp_path / "build" / "intermediates"
    stale.mkdir(parents=True)
    outcome = af._fix_locked_dirs(tmp_path, Toolchain(), "Unable to delete directory")
    assert outcome is not None
    assert not stale.exists()


# ------------------------------------------------------------ engine loop
class _ScriptedManager:
    """Replaces BuildManager.run: fails N times with given output, then OK."""

    calls = 0

    def __init__(self, fail_outputs: list[str]) -> None:
        self.fail_outputs = fail_outputs

    def __call__(self, project_dir, on_line=None, build_type="debug",
                 keystore_dir=None, env=None, extra_args=None):
        type(self).calls += 1
        if self.fail_outputs:
            text, self.fail_outputs = self.fail_outputs[0], self.fail_outputs[1:]
            if on_line:
                on_line(text)
            result = BuildResult(success=False, backend="gradle")
            result.stderr_tail = text
            return result
        return BuildResult(success=True, backend="gradle")


def _engine(project, tc=None):
    return AutoFixEngine(toolchain=tc or Toolchain(sdk=Path("/opt/android-sdk")))


def test_engine_retries_after_fix_and_records(monkeypatch, tmp_path):
    project = _project(tmp_path)
    monkeypatch.setattr(af.BuildManager, "run",
                        _ScriptedManager(["SDK location not found. Define a valid SDK location"]))
    result = _engine(project).run(project)
    assert result.success is True
    assert result.attempts == 2
    assert len(result.autofixes) == 1
    assert "local.properties" in result.autofixes[0]
    assert (project / "local.properties").exists()


def test_engine_stops_when_no_rule_matches(monkeypatch, tmp_path):
    project = _project(tmp_path)
    monkeypatch.setattr(af.BuildManager, "run",
                        _ScriptedManager(["a totally unknown failure"]))
    result = _engine(project).run(project)
    assert result.success is False
    assert result.attempts == 1
    assert result.autofixes == []


def test_engine_stops_when_rule_has_no_remedy(monkeypatch, tmp_path):
    # licenses matched, but no sdkmanager on the box → no remedy → stop
    project = _project(tmp_path)
    monkeypatch.setattr(af.BuildManager, "run",
                        _ScriptedManager(["You have not accepted the licenses"]))
    monkeypatch.setattr(af, "_sdkmanager", lambda t: None)
    result = _engine(project, Toolchain()).run(project)   # tc without sdk
    assert result.attempts == 1
    assert result.autofixes == []


def test_engine_max_attempts_bounds_loop(monkeypatch, tmp_path):
    project = _project(tmp_path)
    # sdk-location matches every time but was already applied → no new fixes
    # after attempt 1 → loop stops at 1 attempt (idempotent rule).
    monkeypatch.setattr(af.BuildManager, "run",
                        _ScriptedManager(["SDK location not found."] * 5))
    result = _engine(project).run(project)
    assert result.attempts == 2          # applied once, then no NEW fix → stop
    assert len(result.autofixes) == 1


def test_engine_on_fix_callback_fires(monkeypatch, tmp_path):
    project = _project(tmp_path)
    monkeypatch.setattr(af.BuildManager, "run",
                        _ScriptedManager(["SDK location not found."]))
    seen: list[str] = []
    _engine(project).run(project, on_fix=seen.append)
    assert seen and "local.properties" in seen[0]


# ------------------------------------------------------------ facade
def test_builder_run_build_facade_routes_to_engine(monkeypatch, tmp_path):
    from openport.core import builder
    calls = {"n": 0}

    def fake_autofix(project_dir, on_line=None, build_type="debug",
                     keystore_dir=None, toolchain=None, max_attempts=6,
                     on_fix=None):
        calls["n"] += 1
        return BuildResult(success=True, backend="gradle", attempts=max_attempts)

    monkeypatch.setattr("openport.core.build.manager.run_build_autofix",
                        fake_autofix)
    result = builder.run_build(tmp_path, auto_fix=True)
    assert calls["n"] == 1
    assert result.attempts == 6


def test_builder_run_build_auto_fix_off_single_shot(monkeypatch, tmp_path):
    from openport.core import builder
    from openport.core.build.manager import BuildManager

    ran = {"single": False}

    def fake_run(self, project_dir, on_line=None, build_type="debug",
                 keystore_dir=None, env=None, extra_args=None):
        ran["single"] = True
        return BuildResult(success=True, backend="gradle")

    monkeypatch.setattr(BuildManager, "run", fake_run)
    result = builder.run_build(tmp_path, auto_fix=False)
    assert ran["single"] is True
    assert result.success


# ------------------------------------------------------- wrapper shipping
def test_write_gradle_wrapper_complete(tmp_path):
    from openport.core.porters.templates import write_gradle_wrapper
    assert write_gradle_wrapper(tmp_path) is True
    gw = tmp_path / "gradlew"
    assert gw.is_file() and (gw.stat().st_mode & 0o111)
    assert (tmp_path / "gradlew.bat").is_file()
    jar = tmp_path / "gradle" / "wrapper" / "gradle-wrapper.jar"
    assert jar.is_file() and jar.stat().st_size > 40_000
    assert "gradle-8.7-bin.zip" in \
        (tmp_path / "gradle" / "wrapper" / "gradle-wrapper.properties").read_text()


# ------------------------------------------------------------ CLI surface
def test_build_parser_has_autofix_and_type_flags():
    from openport.cli import build_parser
    parser = build_parser()
    args = parser.parse_args(["build", "proj", "--type", "release",
                              "--no-autofix"])
    assert args.type == "release"
    assert args.no_autofix is True


def test_cli_has_no_gui_subcommand_left():
    from openport.cli import _SUBCOMMANDS
    assert "gui" not in _SUBCOMMANDS


def test_gui_package_is_gone():
    import importlib.util as u
    assert u.find_spec("openport.gui") is None
