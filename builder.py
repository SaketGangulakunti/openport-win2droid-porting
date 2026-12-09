"""Backwards-compatible façade over the refactored build system (v1.1).

The old import path ``from openport.core import builder`` (used by the
pipeline, CLI and tests) keeps working, while all implementation lives in
:mod:`openport.core.build`:

* fix #1/#4 — correct signature detection + full validation (``apk.py``)
* fix #2    — secure keystore credentials (``keystore.py``)
* fix #3    — build-tools version discovery (``toolchain.py``)
* fix #5    — Popen streaming (``stream.py``)
* fix #6    — Gradle fallback chain (``backends.py``)
* fix #7    — BuildResult metadata (``models.py``)
* fix #8    — pluggable backends (``backends.py`` / ``manager.py``)
* v2.3     — the self-fixing build mode (``autofix.py``): diagnose →
  fix → retry; ``run_build`` here defaults to the auto-fix engine, so
  every build fixes its own environment issues and keeps going.
"""
from __future__ import annotations

from pathlib import Path

from openport.core.build import manager as _manager
from openport.core.build import backends as _backends
from openport.core.build.keystore import DEFAULT_ALIAS, generate_password, load_or_create
from openport.core.build.toolchain import (Toolchain, discover, project_gradlew,
                                            toolchain, toolchain_status, which)

# v1.0-compatible surface -----------------------------------------------------
run_build = _manager.run_build
run_build_autofix = _manager.run_build_autofix
sign_apk = _manager.sign_apk
BuildManager = _manager.BuildManager
registered_backends = _backends.registered
BACKENDS = _backends.REGISTRY


def create_keystore(out_dir: Path, alias: str = DEFAULT_ALIAS,
                    store_pass: str | None = None, key_pass: str | None = None,
                    validity_days: int = 10000) -> Path:
    """v1.0-compatible signature, but passwords default to *randomly
    generated* values (fix #2) and the bundle records credentials safely."""
    bundle = load_or_create(out_dir, alias=alias, store_pass=store_pass,
                            key_pass=key_pass, validity_days=validity_days)
    return bundle.keystore_path


__all__ = [
    "which", "toolchain", "toolchain_status", "Toolchain", "discover",
    "project_gradlew", "create_keystore", "load_or_create",
    "generate_password", "run_build", "run_build_autofix", "sign_apk",
    "BuildManager", "registered_backends", "BACKENDS",
]
