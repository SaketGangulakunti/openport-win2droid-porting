"""OpenPort pipeline — orchestrates analyze → extract → translate → generate
→ (build) → report.

The CLI (and any host) calls :func:`run`; progress arrives through the
``progress`` callback (stage, pct, message) so a UI can animate a stepper
without coupling to the pipeline.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

from openport.core import bytecode as bc
from openport.core import builder, generator, translator
from openport.core.analyzer import analyze as _analyze
from openport.core.extractor import ExtractionError, open_archive
from openport.core.logging_setup import get_logger
from openport.core.models import AnalysisResult, BuildResult
from openport.core.reports import write_reports

LOG = get_logger("pipeline")

ProgressFn = Callable[[str, int, str], None]


def _safe_reports(result: AnalysisResult, out_dir: Path) -> dict:
    """v2.0.2: report generation can never terminate the pipeline.

    Even :func:`write_reports` never raises by contract, an I/O failure
    (locked folder, read-only drive, full disk) must not lose the port that
    was already generated — degrade to a placeholder path and log.
    """
    try:
        return write_reports(result, out_dir)
    except Exception as exc:                     # OSError et al.
        LOG.warning("report stage failed (%s: %s) — pipeline continues",
                    type(exc).__name__, exc)
        placeholder = out_dir / "compatibility-report-failed.txt"
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            placeholder.write_text(
                f"Report generation failed: {exc}\n"
                f"App: {result.metadata.product_name}\n"
                f"Score: {result.score}%  strategy {result.strategy.name}\n", encoding="utf-8")
        except OSError:
            pass
        return {"html": placeholder, "json": placeholder, "md": placeholder}


def analyze(exe_path: str | Path, icon_dir: Path | None = None) -> AnalysisResult:
    """Analysis stage on its own (score step without a full port)."""
    return _analyze(exe_path, icon_dir)


def convert(exe_path: str | Path, out_root: str | Path, progress: ProgressFn | None = None,
            do_build: bool = False, keystore_password: str | None = None) -> dict:
    """Full conversion pipeline.  Returns a manifest dict with all outputs.

    ``keystore_password``: pass ``None``/"" (recommended) to have OpenPort
    generate a strong random password with :mod:`secrets` (fix #2); pass a
    string only when the user deliberately chose one in Settings.
    """
    exe = Path(exe_path)
    out = Path(out_root)
    started = time.time()

    def _p(stage: str, pct: int, msg: str) -> None:
        if progress:
            progress(stage, pct, msg)
        else:
            LOG.info("[%3d%%] %s: %s", pct, stage, msg)

    _p("analyze", 5, f"reading {exe.name}")
    icon_dir = out / "analysis" / "icons"
    result = _analyze(exe, icon_dir)
    _p("analyze", 20, f"score {result.score}%, strategy {result.strategy.name}")
    if result.strategy.name == "NONE":
        reports = _safe_reports(result, out / "reports")
        return {"analysis": result, "reports": reports, "blocked": True}

    # ---------------------------------------------------------------- extract
    _p("extract", 30, "opening PyInstaller archive")
    archive = open_archive(exe)
    extracted_dir = out / "analysis" / "extracted"
    written = archive.extract_to(extracted_dir)
    _p("extract", 45, f"recovered {len(written)} files")

    # ------------------------------------------------------------- translate
    _p("translate", 50, "inspecting entry bytecode")
    entry_pyc = next((p for p in written if p.name == result.entry_point), None)
    inspection = None
    if entry_pyc is not None:
        code = bc.load_code(entry_pyc.read_bytes())
        if code is not None:
            inspection = bc.inspect_code(code)
    _p("translate", 55, "applying path & API translation rules")

    # -------------------------------------------------------------- generate
    _p("generate", 65, f"generating Android project ({result.strategy.name.lower()})")
    android_root = out / "android"
    project_dir = generator.generate(result, android_root, icons=_icons(icon_dir), inspection=inspection)
    _p("generate", 75, f"project at {project_dir.name}")

    # ------------------------------------------------------------- keystore
    keystore_path = None
    keystore_props = None
    if builder.which("keytool"):
        try:
            _p("sign", 80, "creating release keystore (random credentials)")
            bundle = builder.load_or_create(
                project_dir / "keystore",
                store_pass=keystore_password or None)
            keystore_path = bundle.keystore_path
            keystore_props = bundle.props_path
        except Exception as exc:
            LOG.warning("keystore creation skipped: %s", exc)
    else:
        _p("sign", 80, "keytool unavailable — generate keystore later (see BUILD.md)")

    # ----------------------------------------------------------------- build
    build_result: BuildResult | None = None
    if do_build:
        _p("build", 85, "invoking Android build (self-fixing, streamed)")

        def _on_line(line: str) -> None:
            if progress:
                progress("build-log", 85, line[:160])

        def _on_fix(note: str) -> None:
            # v2.3: every applied autofix is surfaced in the live log.
            if progress:
                progress("build-fix", 85, note[:160])

        build_result = builder.run_build(
            project_dir, on_line=_on_line,
            keystore_dir=(project_dir / "keystore") if keystore_path else None,
            on_fix=_on_fix)
        _p("build", 92, "build ok" if build_result.success else
           ("build failed: " + build_result.stderr_tail.splitlines()[-1] if build_result.stderr_tail else "build failed"))

    # ---------------------------------------------------------------- report
    _p("report", 96, "writing compatibility report")
    reports = _safe_reports(result, out / "reports")

    manifest = {
        "app": result.metadata.product_name,
        "exe": str(exe),
        "sha256": result.metadata.sha256,
        "score": result.score,
        "strategy": result.strategy.name,
        "python": result.python_version,
        "project_dir": str(project_dir),
        "extracted_dir": str(extracted_dir),
        "keystore": str(keystore_path) if keystore_path else None,
        "keystore_properties": str(keystore_props) if keystore_props else None,
        "apk": str(build_result.apk_path) if build_result and build_result.apk_path else None,
        "apk_size": build_result.apk_size if build_result else 0,
        "apk_signed": build_result.signed if build_result else False,
        "reports": {k: str(v) for k, v in reports.items()},
        "duration_s": round(time.time() - started, 1),
        "blocked": False,
        "analysis": result,
    }
    _p("done", 100, f"finished in {manifest['duration_s']}s")
    return manifest


def _icons(icon_dir: Path) -> list[bytes]:
    if not icon_dir.exists():
        return []
    return [p.read_bytes() for p in sorted(icon_dir.glob("icon_*.png"))]


class UnsupportedInput(Exception):
    """Raised for non-PyInstaller / blocked inputs (graceful UI path)."""

    def __init__(self, message: str, reason: str = "") -> None:
        super().__init__(message)
        self.reason = reason


__all__ = ["analyze", "convert", "UnsupportedInput", "ExtractionError"]
