"""Gradle scaffolding for generated projects (v2.5).

Every generated project already ships the Gradle wrapper.  This module adds
the "users just type build" layer:

  build.sh / build.bat  — self-healing one-command APK builds (JDK check,
                          SDK discovery/auto-download, local.properties,
                          licenses, platform 35, debug + release, dist/)
  keystore.properties   — relative storeFile path (machine-independent)
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent / "assets" / "build-scripts"


def deploy_build_scripts(project_dir: Path) -> None:
    """Drop build.sh / build.bat into a generated project (self-healing)."""
    project_dir = Path(project_dir)
    for name in ("build.sh", "build.bat"):
        src = _SCRIPTS / name
        if not src.exists():
            continue
        target = project_dir / name
        try:
            if not target.exists():
                shutil.copyfile(src, target)
            if name.endswith(".sh"):
                target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        except OSError:
            continue

    # make keystore.properties portable (relative storeFile)
    props = project_dir / "keystore" / "keystore.properties"
    if props.exists():
        try:
            lines = props.read_text(encoding="utf-8").splitlines()
        except OSError:
            return
        out = []
        for ln in lines:
            if ln.startswith("storeFile="):
                rest = ln.split("=", 1)[1]
                rest = rest.replace("\\", "/")
                if not rest.startswith("keystore/"):
                    rest = "keystore/" + rest.rsplit("/", 1)[-1]
                ln = "storeFile=" + rest
            out.append(ln)
        props.write_text("\n".join(out) + "\n", encoding="utf-8")


def run_local_build(project_dir: Path) -> int:
    """Run the project's own build.sh (self-healing). Returns exit code."""
    project_dir = Path(project_dir)
    sh = project_dir / "build.sh"
    if os.name != "nt" and sh.exists():
        return subprocess.call(["bash", str(sh)], cwd=project_dir)
    gradlew = project_dir / "gradlew"
    if gradlew.exists():
        return subprocess.call([str(gradlew), "--no-daemon",
                                 ":app:assembleDebug", ":app:assembleRelease"],
                                cwd=project_dir)
    return 127
