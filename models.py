"""Data models shared across every OpenPort module.

These dataclasses are the contract between Analyzer -> Extractor -> Translator
-> Generator -> Builder.  Keeping them in one place means each stage can be
unit-tested and extended (e.g. for future Linux/macOS targets) without touching
the others.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path


class Severity(Enum):
    """Classification of a compatibility finding."""

    SUPPORTED = auto()   # works as-is on Android
    WARNING = auto()     # portable with translation / minor fixes
    BLOCKER = auto()     # cannot run on Android in v1


class PackagingKind(Enum):
    """How the input executable was packaged."""

    PYINSTALLER_ONEFILE = auto()
    PYINSTALLER_ONEDIR = auto()
    UNKNOWN = auto()


class UiFramework(Enum):
    """Detected GUI/toolkit family of the bundled Python application."""

    WEBVIEW = auto()      # pywebview (HTML/URL based) -> native WebView shell
    PYGAME = auto()       # pygame / pygame-ce 2D game -> buildozer + pygame-ce
    PYGLET = auto()       # pyglet / windowed GL game -> buildozer plan
    ARCADE = auto()       # arcade (pyglet-backed) game -> buildozer plan
    PYQT5 = auto()        # Qt 5 desktop widgets
    PYQT6 = auto()        # Qt 6 desktop widgets
    PYSIDE6 = auto()      # Qt 6 official bindings
    PYSIDE2 = auto()      # Qt 5 official bindings
    WX = auto()           # wxPython desktop widgets
    DEARPYGUI = auto()    # DearPyGui immediate-mode UI
    PYGOBJECT = auto()    # PyGObject / GTK
    PYSIMPLEGUI = auto()  # PySimpleGUI / FreeSimpleGUI (tkinter-backed)
    GUISZERO = auto()     # guizero (tkinter-backed)
    TKINTER = auto()      # stdlib Tk widgets
    CUSTOMTKINTER = auto()  # themed Tk widgets
    KIVY = auto()         # already Android-capable
    EEL = auto()          # eel — JS front-end + Python server
    NICEGUI = auto()      # NiceGUI — web-UI server
    STREAMLIT = auto()    # Streamlit — web-UI server
    DASH = auto()         # Dash (Flask) web-UI server
    GRADIO = auto()       # Gradio web-UI server
    REMI = auto()         # remi self-contained web UI
    FLET = auto()         # Flet (Flutter protocol) local server
    CONSOLE = auto()      # no GUI toolkit at all
    UNKNOWN = auto()


class PortStrategy(Enum):
    """Which Android generation strategy the generator should use."""

    WEBVIEW_SHELL = auto()   # pywebview apps -> native Android WebView activity
    CHAQUOPY = auto()        # Qt / console apps -> Gradle + Chaquopy Python runtime
    KIVY_BUILDOZER = auto() # Tk apps -> buildozer project with Kivy UI scaffold
    PYGAME_BUILDOZER = auto()  # pygame games -> buildozer + pygame-ce + touch shim
    NONE = auto()            # blocked — report only, no generation


@dataclass
class TocEntry:
    """One entry from the PyInstaller CArchive table of contents."""

    name: str
    position: int          # offset relative to archive start
    compressed_size: int
    uncompressed_size: int
    compressed: bool
    entry_type: str        # 's' script, 'm' module, 'b' binary, 'z' PYZ, 'x' data, 'o' option
    data: bytes = b""


@dataclass
class ModuleInfo:
    """A Python module discovered inside the bundle."""

    name: str                      # import path, e.g. "bottle"
    kind: str = "stdlib"           # stdlib | site | local | runtime
    size: int = 0
    source_of: str = "pyz"        # pyz | archive | inferred


@dataclass
class Finding:
    """A single compatibility observation about the analyzed application."""

    severity: Severity
    symbol: str                    # e.g. "webview", "winreg", "C:\\ path"
    detail: str                    # human explanation
    penalty: int = 0               # score points deducted (blockers force 0)
    suggestion: str = ""           # actionable fix shown in the report


@dataclass
class AppMetadata:
    """Everything we know about the identity of the input application."""

    exe_path: Path
    file_size: int = 0
    sha256: str = ""
    product_name: str = ""
    file_version: str = ""
    company: str = ""
    description: str = ""
    machine: str = ""              # e.g. "x86_64"
    subsystem: str = ""             # "console" | "gui"
    sections: list[tuple[str, int, int]] = field(default_factory=list)


@dataclass
class AnalysisResult:
    """Complete output of the analysis stage."""

    metadata: AppMetadata
    packaging: PackagingKind = PackagingKind.UNKNOWN
    python_version: str = ""       # e.g. "3.12"
    python_lib: str = ""           # e.g. "python312.dll"
    pyinstaller_version: str = ""  # e.g. "6.x" (or "2.1+")
    framework: UiFramework = UiFramework.UNKNOWN
    framework_symbol: str = ""     # e.g. "pygame" / "streamlit" — the import root that matched
    entry_point: str = ""          # e.g. "app.pyc"
    modules: list[ModuleInfo] = field(default_factory=list)
    imported_graph_roots: list[str] = field(default_factory=list)
    has_pyz: bool = False
    toc_entries: list[TocEntry] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    # Filled by the scoring stage:
    score: int = 0
    strategy: PortStrategy = PortStrategy.NONE
    success_rate: int = 0

    @property
    def blocked(self) -> bool:
        return any(f.severity is Severity.BLOCKER for f in self.findings)

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity is Severity.WARNING]

    @property
    def supported_items(self) -> list[Finding]:
        return [f for f in self.findings if f.severity is Severity.SUPPORTED]


@dataclass
class ConversionJob:
    """A persisted project describing one conversion from EXE to Android."""

    project_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    app_name: str = ""
    created_at: float = field(default_factory=time.time)
    source_exe: str = ""
    output_dir: str = ""
    status: str = "created"        # created | analyzing | converting | done | failed
    score: int = 0
    strategy: str = ""
    log: list[str] = field(default_factory=list)


@dataclass
class BuildResult:
    """Outcome of the builder stage.

    v1.1 (fix #7) adds build metadata used by validation reports:
    ``apk_size`` / ``build_type`` / ``min_sdk`` / ``target_sdk`` /
    ``package_name`` / ``version_name`` / ``version_code`` / ``signing_scheme``
    plus ``backend`` (which pluggable backend produced it) and ``validation``
    (per-check results from the APK validator).
    """

    success: bool
    apk_path: Path | None = None
    signed: bool = False
    keystore_path: Path | None = None
    command: str = ""
    stderr_tail: str = ""
    duration_s: float = 0.0
    # v1.1 metadata -----------------------------------------------------
    apk_size: int = 0
    build_type: str = "release"          # release | debug | release (aab)
    min_sdk: int = 0
    target_sdk: int = 0
    package_name: str = ""
    version_name: str = ""
    version_code: int = 0
    signing_scheme: str = ""              # e.g. "v1 (JAR), v2"
    backend: str = ""                    # gradle | buildozer | none
    validation: list = field(default_factory=list)      # [{"name","ok","detail"}]
    signing_credentials: dict | None = None             # redacted bundle info
    # v2.3 — the self-fixing build mode ---------------------------------
    autofixes: list[str] = field(default_factory=list)  # notes of applied fixes
    attempts: int = 1                    # how many attempts the build took

    @property
    def human_size(self) -> str:
        size = self.apk_size
        for unit in ("B", "KiB", "MiB", "GiB"):
            if size < 1024 or unit == "GiB":
                return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} GiB"
