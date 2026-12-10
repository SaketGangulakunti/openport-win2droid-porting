"""v2.3.1 regression tests — the "no read errors, build always runs" fixes.

Each test pins one bug fixed in v2.3.1:

1. the stream hang — a grandchild holding the stdout pipe (the Gradle
   daemon) must never block ``run_streaming`` forever;
2. the stream watchdog must actually *return* (kill the process group);
3. the Gradle backend must invoke an ABSOLUTE wrapper path (relative
   ``openport build <folder>`` used to die with "No such file or
   directory" because the child's cwd changed);
4. ``openport.core.build.manager.run_build_autofix`` exists on the
   manager module (the facade routes / tests patch it there);
5. ``_detect_framework`` returns the 4-tuple public shape
   (``UiFramework, base, strategy, note``);
6. ``openport build <folder>`` proceeds on a machine with NO system
   Gradle when the project ships its own gradlew wrapper.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

from openport.core.build.stream import run_streaming


# ------------------------------------------------------------------ 1 the hang
def test_streaming_unblocks_when_grandchild_holds_pipe(tmp_path):
    """The v2.3.1 hang: the Gradle daemon inherits the stdout pipe and
    stays alive after the client exits — the reader must still finish.

    Simulated with a parent that spawns a sleeping grandchild (which
    inherits stdout) and then exits.  The old main-thread reader blocked
    on EOF forever; now the group kill closes the pipe.
    """
    holder = tmp_path / "holder.py"
    holder.write_text(
        "import subprocess, sys\n"
        "print('parent line', flush=True)\n"
        "# grandchild: holds the inherited stdout pipe for 60 s\n"
        "subprocess.Popen([sys.executable, '-c',\n"
        "                  'import time; time.sleep(60)'])\n"
        "print('parent done', flush=True)\n",
        encoding="utf-8")
    t0 = time.monotonic()
    proc = run_streaming([sys.executable, str(holder)], timeout_s=30)
    took = time.monotonic() - t0
    assert "parent line" in proc.stdout and "parent done" in proc.stdout
    assert proc.returncode == 0 and not proc.timed_out
    assert took < 20, f"run_streaming hung for {took:.1f}s — the daemon-pipe bug is back"


def test_streaming_timeout_kills_group_and_returns():
    """The watchdog must actually break a stuck command AND return."""
    t0 = time.monotonic()
    proc = run_streaming([sys.executable, "-c",
                          "import time; time.sleep(60)"], timeout_s=2)
    took = time.monotonic() - t0
    assert proc.timed_out and proc.returncode != 0
    assert took < 15, f"watchdog did not return ({took:.1f}s)"


def test_streaming_grandchild_survives_normal_return(tmp_path):
    """The grace-kill only touches the child's own group — the parent
    process itself must exit cleanly while a grandchild lingers."""
    holder = tmp_path / "spawn_and_exit.py"
    holder.write_text(
        "import subprocess, sys\n"
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
        "print('bye', flush=True)\n",
        encoding="utf-8")
    proc = run_streaming([sys.executable, str(holder)], timeout_s=20)
    assert proc.returncode == 0 and "bye" in proc.stdout


# ---------------------------------------------------- 3 absolute wrapper path
def test_gradle_backend_uses_absolute_wrapper(tmp_path, monkeypatch):
    """`python -m openport build <relative-folder>` used to fail: the
    wrapper path was relative, the child's cwd changed to the project,
    and the command died with ENOENT.  The backend must resolve absolute.
    """
    from openport.core.build.backends import GradleBackend
    from openport.core.build.toolchain import Toolchain

    project = tmp_path / "rel-proj"
    project.mkdir()
    (project / "gradlew").write_text("#!/bin/sh\n", encoding="utf-8")
    captured: dict = {}
    import openport.core.build.backends as backends_mod

    def fake_stream(cmd, **kwargs):
        captured["cmd"] = list(cmd)
        class _P:
            ok = True
            returncode = 0
            timed_out = False
            tail = "ok"
            stdout = "ok"
            duration_s = 0.1
            lines = ["ok"]
        return _P()

    monkeypatch.setattr(backends_mod, "run_streaming", fake_stream)
    tc = Toolchain(gradlew=project / "gradlew")
    # a RELATIVE project dir, like the user typing `build my-project`
    rel = Path("rel-proj")
    monkeypatch.chdir(tmp_path)
    result = GradleBackend().build(rel, tc, build_type="debug")
    assert result.success
    wrapper = Path(captured["cmd"][0])
    assert wrapper.is_absolute(), captured["cmd"]
    assert wrapper == (project / "gradlew").resolve()


# --------------------------------------------- 4 the manager module surface
def test_manager_module_has_run_build_autofix():
    """The facade (`builder.run_build`) and the tests route/patch the
    engine at `openport.core.build.manager.run_build_autofix` — it must
    exist as a module attribute (v2.3.1 fix)."""
    from openport.core.build import manager
    assert callable(manager.run_build_autofix)
    assert "run_build_autofix" in manager.__all__


def test_run_build_facade_routes_through_manager_patch_point(
        monkeypatch, tmp_path):
    """builder.run_build(auto_fix=True) must go through the manager-level
    name so monkeypatching it there intercepts the call."""
    from openport.core import builder
    from openport.core.models import BuildResult

    seen = {"calls": 0}

    def fake_autofix(project_dir, **kwargs):
        seen["calls"] += 1
        return BuildResult(success=True, backend="gradle",
                           attempts=kwargs.get("max_attempts", 6))

    monkeypatch.setattr("openport.core.build.manager.run_build_autofix",
                        fake_autofix)
    result = builder.run_build(tmp_path, auto_fix=True)
    assert seen["calls"] == 1
    assert result.attempts == 6


# ---------------------------------------------------- 5 detection 4-tuple API
def test_detect_framework_returns_four_tuple():
    from openport.core.analyzer import _detect_framework
    from openport.core.models import PortStrategy, UiFramework

    fr = _detect_framework({"pygame"}, set(), "gui")
    assert len(fr) == 4
    fw, base, strategy, note = fr
    assert fw is UiFramework.PYGAME
    assert base >= 92
    assert strategy is PortStrategy.PYGAME_BUILDOZER
    assert isinstance(note, str)

    fw, base, strategy, _n = _detect_framework(set(), set(), "gui")
    assert fw is UiFramework.UNKNOWN and strategy is PortStrategy.WEBVIEW_SHELL


def test_detect_framework_full_keeps_symbol():
    from openport.core.analyzer import _detect_framework_full
    symbol, fw, base, strategy, note = _detect_framework_full(
        {"streamlit"}, set(), "gui")
    assert symbol == "streamlit" and "streamlit" in note.lower()


# ------------------------------------------- 6 wrapper build without gradle
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX gradlew shim")
def test_cli_build_proceeds_with_project_wrapper_only(tmp_path, monkeypatch,
                                                      capsys):
    """A generated project ships gradlew — `openport build <folder>` must
    run the build even when NO system Gradle exists anywhere (v2.3.1
    fix: the pre-check used to abort with 'No build backend')."""
    from openport.cli import main
    import openport.core.builder as builder_mod

    project = tmp_path / "wrapper-only-project"
    project.mkdir()
    (project / "gradlew").write_text("#!/bin/sh\necho wrapper-ran\nexit 0\n",
                                      encoding="utf-8")
    (project / "gradlew").chmod(0o755)

    monkeypatch.setattr(builder_mod, "toolchain_status",
                        lambda: {"gradle": False, "studio_gradle": False,
                                 "buildozer": False, "gradlew": False,
                                 "java": False})
    rc = main(["--no-banner", "build", str(project)])
    out = capsys.readouterr().out
    assert rc != 2, "cmd_build bailed with the old No-build-backend failure"
    assert "No build backend" not in out
    assert "project gradlew" in out          # the honest wrapper notice
