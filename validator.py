"""Structural validator for every project OpenPort generates.

Why
---
The user promise of v2.2: *"port the app and the generated folder compiles
without issues."*  The generator therefore needs a machine-checkable
contract.  :func:`validate_project` walks a generated project (Gradle /
Chaquopy / buildozer / pygame) and verifies every file the build will
actually touch: gradle wiring, manifest XML well-formedness, Kotlin
package path, resource references (``@string/…``, ``@mipmap/…``,
``@drawable/…``), Chaquopy python sources, buildozer spec keys, the
pygame touch shim — and scans for unreplaced ``{placeholder}`` tokens
left by a template bug.

Used by:
* ``openport check <project>`` — the CLI command;
* the v2.2 test battery — all ten sample ports must pass at 100%;
* ``scripts/make_samples.py`` — the end-to-end sample verification loop.
"""
from __future__ import annotations

import ast
import configparser
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from openport.core.logging_setup import get_logger

LOG = get_logger("validator")

_PLACEHOLDER_RE = re.compile(r"(?<!\{)\{[a-z_][a-z0-9_]*\}(?!\})")

_KOTLIN_PACKAGE_RE = re.compile(r"^package\s+([\w.]+)", re.MULTILINE)


@dataclass
class ProjectCheck:
    name: str
    ok: bool
    detail: str


@dataclass
class ProjectReport:
    project: str
    kind: str = "unknown"                 # gradle | chaquopy | buildozer | pygame | unity-webgl
    checks: list[ProjectCheck] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.checks) if self.checks else False

    @property
    def failed(self) -> list[ProjectCheck]:
        return [c for c in self.checks if not c.ok]


def _chk(checks: list, name: str, ok: bool, detail: str = "") -> None:
    checks.append(ProjectCheck(name=name, ok=bool(ok), detail=detail))


def _xml_ok(path: Path) -> tuple[bool, str]:
    try:
        ET.parse(path)
        return True, "well-formed XML"
    except (ET.ParseError, OSError) as exc:
        return False, str(exc)[:120]


def _no_placeholders(path: Path) -> tuple[bool, str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return False, str(exc)[:120]
    hits = sorted(set(_PLACEHOLDER_RE.findall(text)))
    if hits:
        return False, "unreplaced template tokens: " + ", ".join(hits[:6])
    return True, ""


def _py_parses(path: Path) -> tuple[bool, str]:
    try:
        ast.parse(path.read_text(encoding="utf-8"))
        return True, ""
    except (SyntaxError, OSError) as exc:
        return False, f"line {getattr(exc, 'lineno', '?')}: {exc}"[:160]


# ------------------------------------------------------------------ entry
def validate_project(project_dir: Path | str) -> ProjectReport:
    """Validate one generated project; never raises."""
    project = Path(project_dir)
    report = ProjectReport(project=str(project))
    if not project.is_dir():
        _chk(report.checks, "project exists", False, f"{project} is not a directory")
        return report

    if (project / "buildozer.spec").exists():
        report.kind = "pygame" if (project / "android_touch.py").exists() else "buildozer"
        _validate_buildozer(project, report)
        return report
    if (project / "app" / "src" / "main" / "assets" / "webgl").exists():
        report.kind = "unity-webgl"
        _validate_unity_webgl(project, report)
        return report
    if (project / "app" / "build.gradle.kts").exists():
        report.kind = "chaquopy" if "chaquopy" in (project / "app" / "build.gradle.kts").read_text(
            encoding="utf-8", errors="replace") else "gradle"
        _validate_gradle(project, report)
        return report
    _chk(report.checks, "recognized layout", False,
         "neither buildozer.spec nor app/build.gradle.kts found")
    return report


# ------------------------------------------------------------ gradle family
def _validate_gradle(project: Path, report: ProjectReport) -> None:
    checks = report.checks
    app = project / "app"

    # --- root wiring
    settings = project / "settings.gradle.kts"
    _chk(checks, "settings.gradle.kts", settings.exists())
    if settings.exists():
        ok, why = _no_placeholders(settings)
        _chk(checks, "settings tokens replaced", ok, why)
        text = settings.read_text(encoding="utf-8", errors="replace")
        _chk(checks, "rootProject.name set", 'rootProject.name' in text)
    _chk(checks, "root build.gradle.kts", (project / "build.gradle.kts").exists())
    _chk(checks, "gradle.properties", (project / "gradle.properties").exists())

    # --- app module
    gradle = app / "build.gradle.kts"
    _chk(checks, "app/build.gradle.kts", gradle.exists())
    if gradle.exists():
        text = gradle.read_text(encoding="utf-8", errors="replace")
        _chk(checks, "AGP plugin applied", 'com.android.application' in text)
        _chk(checks, "applicationId set", 'applicationId' in text)
        _chk(checks, "compileSdk pinned", 'compileSdk' in text)
        _chk(checks, "signing block present", 'signingConfig' in text)
        braces = text.count("{") - text.count("}")
        _chk(checks, "gradle braces balanced", braces == 0, f"delta {braces}")
        if report.kind == "chaquopy":
            _chk(checks, "chaquopy plugin applied", 'com.chaquo.python' in text)
            _chk(checks, "python version pinned", 'version = "3.' in text)
            _chk(checks, "python srcDir wired", 'setSrcDir' in text)

    # --- manifest
    manifest = app / "src" / "main" / "AndroidManifest.xml"
    _chk(checks, "AndroidManifest.xml", manifest.exists())
    if manifest.exists():
        ok, why = _xml_ok(manifest)
        _chk(checks, "manifest XML well-formed", ok, why)
        if ok:
            text = manifest.read_text(encoding="utf-8", errors="replace")
            _chk(checks, "launcher activity", "android.intent.category.LAUNCHER" in text)
            _chk(checks, "exported=true", 'android:exported="true"' in text)
            # every @string/@mipmap/@drawable/@xml referenced must resolve
            refs = sorted(set(re.findall(r"@(string|mipmap|drawable|xml)/(\w+)", text)))
            _check_resource_refs(project, refs, checks)

    # --- Kotlin source
    kt_files = sorted((app / "src" / "main" / "java").rglob("*.kt")) if \
        (app / "src" / "main" / "java").is_dir() else []
    _chk(checks, "MainActivity.kt present", bool(kt_files),
         "no .kt under app/src/main/java")
    if kt_files:
        kt = kt_files[0]
        text = kt.read_text(encoding="utf-8", errors="replace")
        pkg = _KOTLIN_PACKAGE_RE.search(text)
        _chk(checks, "package declaration", bool(pkg), "")
        if pkg:
            rel = app / "src" / "main" / "java" / Path(*pkg.group(1).split("."))
            _chk(checks, "kt path == package", rel == kt.resolve().parent,
                 f"{rel} vs {kt.resolve().parent}")
        braces = text.count("{") - text.count("}")
        _chk(checks, "kotlin braces balanced", braces == 0, f"delta {braces}")
        _chk(checks, "onCreate present", "onCreate" in text)

    # --- resources referenced from code/strings
    res = app / "src" / "main" / "res"
    for name in ("strings.xml", "colors.xml", "themes.xml"):
        path = res / "values" / name
        _chk(checks, f"res/values/{name}", path.exists())
        if path.exists():
            ok, why = _xml_ok(path)
            _chk(checks, f"{name} well-formed", ok, why)
    strings = res / "values" / "strings.xml"
    if strings.exists():
        ok, why = _no_placeholders(strings)
        _chk(checks, "strings tokens replaced", ok, why)
        text = strings.read_text(encoding="utf-8", errors="replace")
        _chk(checks, "app_name string", 'name="app_name"' in text)

    # --- launcher icons (5 densities + adaptive)
    for dpi in ("mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi"):
        _chk(checks, f"mipmap-{dpi}/ic_launcher",
             (res / f"mipmap-{dpi}" / "ic_launcher.png").exists())
    _chk(checks, "adaptive icon xml",
         (res / "mipmap-anydpi-v26" / "ic_launcher.xml").exists())
    _chk(checks, "splash drawable", (res / "drawable" / "splash.xml").exists())
    _chk(checks, "splash logo png", (res / "drawable" / "splash_logo.png").exists())

    # --- proguard (referenced by release buildType)
    _chk(checks, "proguard-rules.pro", (app / "proguard-rules.pro").exists())

    # --- chaquopy python sources
    if report.kind == "chaquopy":
        py = app / "src" / "main" / "python"
        for name in ("main.py", "openport_runtime.py"):
            path = py / name
            _chk(checks, f"python/{name}", path.exists())
            if path.exists():
                ok, why = _py_parses(path)
                _chk(checks, f"{name} parses", ok, why)

    # --- manifest json + docs
    op = project / "openport.json"
    _chk(checks, "openport.json", op.exists())
    if op.exists():
        try:
            json.loads(op.read_text(encoding="utf-8"))
            _chk(checks, "openport.json parses", True)
        except (json.JSONDecodeError, OSError) as exc:
            _chk(checks, "openport.json parses", False, str(exc)[:100])
    _chk(checks, "BUILD.md", (project / "BUILD.md").exists())
    md = project / "BUILD.md"
    if md.exists():
        ok, why = _no_placeholders(md)
        _chk(checks, "BUILD.md tokens replaced", ok, why)


def _check_resource_refs(project: Path, refs: list[tuple[str, str]],
                         checks: list) -> None:
    """Every @type/name the manifest references must exist in res/."""
    res = project / "app" / "src" / "main" / "res"
    for kind, name in refs:
        if kind == "string":
            text = (res / "values" / "strings.xml").read_text(
                encoding="utf-8", errors="replace") if (res / "values" / "strings.xml").exists() else ""
            ok = f'"{name}"' in text
            _chk(checks, f"@string/{name}", ok, "not defined in strings.xml" if not ok else "")
        elif kind == "mipmap":
            hit = any((res / f"mipmap-{dpi}" / f"{name}.png").exists()
                      for dpi in ("mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi"))
            _chk(checks, f"@mipmap/{name}", hit, "no PNG in any density")
        elif kind == "drawable":
            _chk(checks, f"@drawable/{name}",
                 (res / "drawable" / f"{name}.xml").exists()
                 or (res / "drawable" / f"{name}.png").exists())
        elif kind == "xml":
            _chk(checks, f"@xml/{name}", (res / "xml" / f"{name}.xml").exists())


# ------------------------------------------------------------ buildozer family
def _validate_buildozer(project: Path, report: ProjectReport) -> None:
    checks = report.checks
    spec = project / "buildozer.spec"

    _chk(checks, "buildozer.spec", spec.exists())
    parser = configparser.ConfigParser()
    try:
        with spec.open(encoding="utf-8") as fh:
            parser.read_file(fh)
        _chk(checks, "spec parses", True)
    except (configparser.Error, OSError, UnicodeDecodeError) as exc:
        _chk(checks, "spec parses", False, str(exc)[:120])
        return

    def need(section: str, key: str) -> None:
        value = parser.get(section, key, fallback="") if section in parser else ""
        _chk(checks, f"{section}.{key}", bool(value.strip()), repr(value)[:60])

    need("app", "title")
    need("app", "package.name")
    need("app", "requirements")
    need("app", "version")
    _chk(checks, "android archs set", "android.archs" in parser["app"])
    _chk(checks, "android api set", parser["app"].get("android.api", "").strip() != "")

    if report.kind == "pygame":
        reqs = parser["app"].get("requirements", "")
        _chk(checks, "pygame-ce requirement", "pygame-ce" in reqs, reqs[:60])
        _chk(checks, "sdl2 requirement", "sdl2" in reqs)
        _chk(checks, "fullscreen game", parser["app"].get("fullscreen", "").strip() == "1")

    # --- python sources parse
    for name in ("main.py",) + (("android_touch.py",) if report.kind == "pygame" else ()):
        path = project / name
        _chk(checks, name, path.exists())
        if path.exists():
            ok, why = _py_parses(path)
            _chk(checks, f"{name} parses", ok, why)

    if report.kind == "pygame":
        shim = project / "android_touch.py"
        if shim.exists():
            text = shim.read_text(encoding="utf-8", errors="replace")
            _chk(checks, "KEY_MAP present", "KEY_MAP" in text)
            _chk(checks, "touch->KEY bridge", "KEYDOWN" in text)
        _chk(checks, "assets dir", (project / "assets").is_dir())
        _chk(checks, "TOUCH_CONTROLS.md", (project / "TOUCH_CONTROLS.md").exists())

    # --- icon
    _chk(checks, "icons/icon.png", (project / "icons" / "icon.png").exists())

    # --- docs + manifest
    _chk(checks, "BUILD.md", (project / "BUILD.md").exists())
    for md_name in ("BUILD.md", "TOUCH_CONTROLS.md"):
        md = project / md_name
        if md.exists():
            ok, why = _no_placeholders(md)
            _chk(checks, f"{md_name} tokens replaced", ok, why)
    op = project / "openport.json"
    _chk(checks, "openport.json", op.exists())
    if op.exists():
        try:
            json.loads(op.read_text(encoding="utf-8"))
            _chk(checks, "openport.json parses", True)
        except (json.JSONDecodeError, OSError) as exc:
            _chk(checks, "openport.json parses", False, str(exc)[:100])


# ------------------------------------------------------------ unity webgl
def _validate_unity_webgl(project: Path, report: ProjectReport) -> None:
    checks = report.checks
    assets = project / "app" / "src" / "main" / "assets" / "webgl"
    _chk(checks, "webgl assets", assets.is_dir())
    _chk(checks, "index.html", (assets / "index.html").exists())
    html = assets / "index.html"
    _chk(checks, "touch-controls.js", (assets / "touch-controls.js").exists())
    if html.exists():
        text = html.read_text(encoding="utf-8", errors="replace")
        _chk(checks, "controller injected", "touch-controls.js" in text)
    js = assets / "touch-controls.js"
    if js.exists():
        text = js.read_text(encoding="utf-8", errors="replace")
        _chk(checks, "joystick implemented", "op-stick" in text)
        _chk(checks, "key dispatch implemented", "KeyboardEvent" in text)
        _chk(checks, "mouse dispatch implemented", "MouseEvent" in text)


__all__ = ["validate_project", "ProjectReport", "ProjectCheck"]
