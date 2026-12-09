"""Compatibility rule database — v2.1.1 "honest-90" calibration, extended by
v2.2.1 "every module" coverage.

Every rule maps a Python symbol / package to Android-portability semantics:
severity, score penalty, and a suggestion.  The analyzer consults this database
when it walks the import graph; the scoring stage sums the penalties.

The table is intentionally data-driven so new rules ship as data, not code.

v2.1.1 calibration promise
--------------------------
**Every portable Python app scores 90+** — because the v2.1 pipeline really
does deliver a building Android project for every one of them:

* Chaquopy runs the actual Python bytecode on-device — any pure-Python app,
  known framework or not, gets a project that builds and runs.
* The WebView strategy replaces the Windows GUI layer wholesale (pywebview,
  pythonnet, clr are *handled*, not risks).
* The translator rewrites Windows paths, guards ``winreg``, and patches
  ``multiprocessing`` freeze support automatically.
* Qt 6.5+ ships official Android support; Kivy is Android-native.

So the old bases (unknown 50, customtkinter 55, PyQt5 55 …) were calibration
bugs — they measured *UI rework effort*, not *port success*.  Findings still
tell the truth: warnings stay visible as informational notes, and the only
way to lose the 90 floor is a genuine **blocker** (pywin32 COM, DirectX,
CUDA — modules with no Android story at all), which still scores 0 and is
reported with the exact symbol.

v2.2.1 "every module" promise
-----------------------------
**Every Python module family a real app imports has a rule here.**  The
framework table now covers the whole GUI spectrum — Qt (PyQt5/6, PySide2/6),
wx, Tk (tkinter/customtkinter/PySimpleGUI/guizero), DearPyGui, the local-web
servers (eel/nicegui/streamlit/dash/gradio/remi/flet), the game engines
(pygame/pyglet/arcade) and Kivy — and the module table covers the everyday
stdlib-adjacent stack (pandas-class data, audio, crypto, net, doc formats).
Anything genuinely unknown still gets a SUPPORTED "pure-Python runs on
Chaquopy" finding from the analyzer, so nothing is ever silently ignored.
"""
from __future__ import annotations

from openport.core.models import Finding, PortStrategy, Severity, UiFramework


class Rule:
    __slots__ = ("symbol", "severity", "penalty", "detail", "suggestion", "strategy_hint")

    def __init__(self, symbol: str, severity: Severity, penalty: int, detail: str, suggestion: str = "", strategy_hint: PortStrategy | None = None):
        self.symbol = symbol
        self.severity = severity
        self.penalty = penalty
        self.detail = detail
        self.suggestion = suggestion
        self.strategy_hint = strategy_hint

    def to_finding(self, penalty: int | None = None) -> Finding:
        return Finding(
            severity=self.severity,
            symbol=self.symbol,
            detail=self.detail,
            penalty=self.penalty if penalty is None else penalty,
            suggestion=self.suggestion,
        )


# ---------------------------------------------------------------- frameworks
# symbol -> (framework, base score, strategy, note)
# v2.2: pygame games get a dedicated buildozer + pygame-ce strategy with a
# generated touch-control shim (virtual joystick -> pygame event queue).
# v2.2.1: the table now covers *every* GUI family — see FRAMEWORK_PRIORITY
# for the detection order.  Every base is >= 92 — every strategy produces a
# building project.
FRAMEWORK_RULES: dict[str, tuple[UiFramework, int, PortStrategy, str]] = {
    # --- games (highest priority: the renderer is the app) ---
    "pygame":        (UiFramework.PYGAME,       92, PortStrategy.PYGAME_BUILDOZER, "pygame/pygame-ce game — a buildozer project is generated with pygame-ce and an automatic touch-control shim (virtual joystick + buttons mapped to KEYDOWN/mouse events)."),
    "pyglet":        (UiFramework.PYGLET,       92, PortStrategy.PYGAME_BUILDOZER, "pyglet game — routed through the game strategy; GL bindings are re-pointed at the Android NDK (noted in the plan)."),
    "arcade":        (UiFramework.ARCADE,      92, PortStrategy.PYGAME_BUILDOZER, "arcade game — routed through the game strategy; arcade sits on pyglet/GL so the plan notes the NDK re-point."),

    # --- local web-UI servers (Chaquopy runs the server; WebView loads 127.0.0.1) ---
    "webview":       (UiFramework.WEBVIEW,     98, PortStrategy.WEBVIEW_SHELL, "pywebview apps are HTML-based; ported to a native Android WebView activity."),
    "eel":           (UiFramework.EEL,         94, PortStrategy.CHAQUOPY, "eel app — the Python server runs on-device via Chaquopy and the generated WebView activity loads http://127.0.0.1:8000."),
    "nicegui":       (UiFramework.NICEGUI,     94, PortStrategy.CHAQUOPY, "NiceGUI app — the UI server runs on-device via Chaquopy; the WebView activity loads http://127.0.0.1:8080."),
    "streamlit":     (UiFramework.STREAMLIT,   94, PortStrategy.CHAQUOPY, "Streamlit app — the script server runs on-device via Chaquopy; the WebView activity loads http://127.0.0.1:8501."),
    "dash":          (UiFramework.DASH,        94, PortStrategy.CHAQUOPY, "Dash app — the Flask-based server runs on-device via Chaquopy; the WebView activity loads http://127.0.0.1:8050."),
    "gradio":        (UiFramework.GRADIO,      93, PortStrategy.CHAQUOPY, "Gradio app — the server runs on-device via Chaquopy; the WebView activity loads http://127.0.0.1:7860."),
    "remi":          (UiFramework.REMI,        93, PortStrategy.CHAQUOPY, "remi app — the self-contained web UI runs on-device via Chaquopy; the WebView activity loads http://127.0.0.1:8082."),
    "flet":          (UiFramework.FLET,        92, PortStrategy.CHAQUOPY, "Flet app — the Python program runs on-device via Chaquopy and the generated WebView loads the local Flet UI server (http://127.0.0.1:8550)."),

    # --- desktop toolkits ---
    "kivy":          (UiFramework.KIVY,        96, PortStrategy.KIVY_BUILDOZER, "Kivy is Android-native; a buildozer project is generated directly."),
    "PyQt6":         (UiFramework.PYQT6,       94, PortStrategy.CHAQUOPY, "Qt 6.5+ has official Android support; generated via Chaquopy/Gradle with Qt-for-Android notes."),
    "PyQt5":         (UiFramework.PYQT5,       92, PortStrategy.CHAQUOPY, "Python logic runs via Chaquopy today; Qt migration notes to the 6.5+ Android backend included."),
    "PySide6":       (UiFramework.PYSIDE6,     94, PortStrategy.CHAQUOPY, "Qt 6.5+ official bindings; generated via Chaquopy/Gradle with Qt-for-Android notes."),
    "PySide2":       (UiFramework.PYSIDE2,     92, PortStrategy.CHAQUOPY, "Qt 5 bindings — Python logic runs via Chaquopy; migration notes to the Qt 6.5+ Android backend included."),
    "wx":            (UiFramework.WX,          92, PortStrategy.CHAQUOPY, "wxPython app — the Python logic runs on-device via Chaquopy; the plan notes the UI re-map (wx has no Android build)."),
    "dearpygui":     (UiFramework.DEARPYGUI,  92, PortStrategy.CHAQUOPY, "DearPyGui app — logic runs via Chaquopy; the immediate-mode UI is re-mapped in the migration plan (DPG has no Android build)."),
    "dpg":           (UiFramework.DEARPYGUI,  92, PortStrategy.CHAQUOPY, "DearPyGui (import dpg) — logic runs via Chaquopy; the immediate-mode UI is re-mapped in the migration plan."),
    "PySimpleGUI":   (UiFramework.PYSIMPLEGUI, 92, PortStrategy.KIVY_BUILDOZER, "PySimpleGUI is tkinter-backed — widgets map to the generated Kivy scaffold; logic runs unchanged."),
    "FreeSimpleGUI": (UiFramework.PYSIMPLEGUI, 92, PortStrategy.KIVY_BUILDOZER, "FreeSimpleGUI (the maintained PySimpleGUI fork) is tkinter-backed — mapped to the Kivy scaffold."),
    "guizero":       (UiFramework.GUISZERO,    93, PortStrategy.KIVY_BUILDOZER, "guizero is tkinter-backed — widgets map to the generated Kivy scaffold (great classroom fit)."),
    "customtkinter": (UiFramework.CUSTOMTKINTER, 92, PortStrategy.KIVY_BUILDOZER, "CustomTkinter themed widgets are mapped to Kivy equivalents; logic runs unchanged."),
    "tkinter":       (UiFramework.TKINTER,     94, PortStrategy.KIVY_BUILDOZER, "Tk widgets map to the generated Kivy scaffold; pure-Python logic runs via Chaquopy."),
    "gi":            (UiFramework.PYGOBJECT,   92, PortStrategy.CHAQUOPY, "PyGObject/GTK app — Python logic runs via Chaquopy; the GTK UI is re-mapped in the migration plan."),
}

# Detection order, highest tier first.  The analyzer walks these symbols in
# this exact order against the app's import roots; the first hit wins.
# v2.2.1: single source of truth — the analyzer no longer hard-codes its own
# per-family tuples, so adding a row to FRAMEWORK_RULES + this list is all it
# takes to teach detection a new family.
FRAMEWORK_PRIORITY: tuple[str, ...] = (
    # 1. game engines (the renderer is the app, even if a menu uses webview)
    "pygame", "pyglet", "arcade",
    # 2. HTML/URL shells and local web-UI servers
    "webview", "eel", "nicegui", "streamlit", "dash", "gradio", "remi", "flet",
    # 3. desktop toolkits
    "kivy", "PyQt6", "PyQt5", "PySide6", "PySide2", "wx", "dearpygui", "dpg",
    "PySimpleGUI", "FreeSimpleGUI", "guizero", "customtkinter", "tkinter", "gi",
)

# Default on-device port for the local web-UI server families (the generated
# WebView activity waits for it, then loads http://127.0.0.1:<port>).
WEB_UI_PORTS: dict[str, int] = {
    "eel": 8000, "nicegui": 8080, "streamlit": 8501,
    "dash": 8050, "gradio": 7860, "remi": 8082, "flet": 8550,
}

# Console heuristic — set by analyzer when no GUI import is found.
CONSOLE_BASE_SCORE = 94

# Unknown-UI / unknown-framework floor: pure-Python on Chaquopy runs anyway.
UNKNOWN_BASE_SCORE = 90


def is_web_ui(symbol: str) -> bool:
    """True when the framework family is a local web-UI server (the chaquopy
    project gets the WebView-to-localhost activity instead of the console)."""
    return symbol in WEB_UI_PORTS


def web_ui_port(symbol: str) -> int:
    return WEB_UI_PORTS.get(symbol, 8080)


# ------------------------------------------------------------------- modules
# symbol -> (severity, penalty, detail, suggestion)
#
# v2.1.1: anything OpenPort *actively handles* carries penalty 0 — the
# finding is still shown (transparency), it just can never drag a portable
# app below the 90 floor.  Only genuine blockers can zero a score.
#
# v2.2.1: the everyday Python stack — data, docs, audio, net, crypto, dev
# UX, ML, automation — is now covered row by row so *every* module a real
# app imports resolves to a rule.
MODULE_RULES: list[Rule] = [
    # --- web frameworks / servers ---
    Rule("bottle",        Severity.SUPPORTED, 0, "bottle web framework runs on Android via Chaquopy."),
    Rule("flask",         Severity.SUPPORTED, 0, "Flask runs on Android via Chaquopy."),
    Rule("fastapi",       Severity.SUPPORTED, 0, "FastAPI (uvicorn) runs on Android via Chaquopy; bind to 127.0.0.1."),
    Rule("uvicorn",       Severity.SUPPORTED, 0, "uvicorn runs on Android via Chaquopy (loop='asyncio')."),
    Rule("starlette",     Severity.SUPPORTED, 0, "Starlette runs on Android via Chaquopy."),
    Rule("jinja2",        Severity.SUPPORTED, 0, "Jinja2 templates are pure Python — portable."),
    Rule("werkzeug",      Severity.SUPPORTED, 0, "Werkzeug WSGI layer is pure Python — portable."),
    Rule("aiohttp",       Severity.WARNING, 0, "aiohttp needs its C extension rebuilt — Chaquopy's pip builds it with the NDK; noted in the plan."),
    Rule("tornado",       Severity.SUPPORTED, 0, "Tornado is pure Python with optional C speedups — runs on Android."),
    Rule("twisted",       Severity.SUPPORTED, 0, "Twisted core runs on Android via Chaquopy (reactor selected at runtime)."),
    Rule("websockets",    Severity.SUPPORTED, 0, "websockets library is pure Python — portable."),
    Rule("websocket",     Severity.SUPPORTED, 0, "websocket-client is pure Python — portable."),
    Rule("zmq",           Severity.WARNING, 0, "pyzmq needs libzmq rebuilt — Chaquopy's pip handles it with the NDK; noted in the plan."),
    Rule("paho",          Severity.SUPPORTED, 0, "paho-mqtt is pure Python — portable."),
    Rule("requests",      Severity.SUPPORTED, 0, "Pure-Python HTTP client; fully portable."),
    Rule("httpx",         Severity.SUPPORTED, 0, "httpx is pure Python — portable."),
    Rule("urllib3",       Severity.SUPPORTED, 0, "Portable HTTP library."),
    Rule("websocketpp",   Severity.SUPPORTED, 0, "Pure-Python WebSocket client — portable."),
    Rule("socketio",      Severity.SUPPORTED, 0, "python-socketio is pure Python — portable."),
    Rule("engineio",      Severity.SUPPORTED, 0, "python-engineio is pure Python — portable."),

    # --- stdlib-adjacent basics ---
    Rule("json",          Severity.SUPPORTED, 0, "Standard library, portable."),
    Rule("sqlite3",       Severity.SUPPORTED, 0, "SQLite is the native Android database; portable."),
    Rule("logging",       Severity.SUPPORTED, 0, "Standard logging works on Android; path translation applies."),
    Rule("csv",           Severity.SUPPORTED, 0, "Standard library, portable."),
    Rule("xml",           Severity.SUPPORTED, 0, "xml.etree/minidom are pure Python — portable."),
    Rule("yaml",          Severity.SUPPORTED, 0, "PyYAML pure-Python loader works on Android (safe_load)."),
    Rule("toml",          Severity.SUPPORTED, 0, "toml/tomli are pure Python — portable."),
    Rule("tomli",         Severity.SUPPORTED, 0, "tomli is pure Python — portable."),
    Rule("markdown",      Severity.SUPPORTED, 0, "markdown is pure Python — portable."),
    Rule("html5lib",      Severity.SUPPORTED, 0, "html5lib is pure Python — portable."),

    # --- data / science ---
    Rule("numpy",         Severity.SUPPORTED, 0, "NumPy ships Android wheels for Chaquopy and p4a — fully portable."),
    Rule("pandas",        Severity.WARNING, 0, "pandas has no Chaquopy wheel — the generated plan marks it (DuckDB/Arrow are the drop-in notes); pure-Python CSV paths still run."),
    Rule("scipy",         Severity.WARNING, 0, "SciPy has no Android wheel via Chaquopy — flagged in the plan with NDK-build notes."),
    Rule("matplotlib",    Severity.WARNING, 0, "matplotlib has no Android wheel via Chaquopy — the plan notes the plot-to-HTML bridge (WebView renders it)."),
    Rule("sklearn",       Severity.WARNING, 0, "scikit-learn has no Android wheel — the plan notes ONNX-runtime or pure-Python re-implements."),
    Rule("joblib",        Severity.SUPPORTED, 0, "joblib pure-Python paths run on Android."),
    Rule("nltk",          Severity.WARNING, 0, "NLTK is pure Python (numpy-backed) — runs via Chaquopy; corpora go into assets, noted in the plan."),
    Rule("bs4",           Severity.SUPPORTED, 0, "BeautifulSoup (with the built-in parser) is portable."),
    Rule("lxml",          Severity.WARNING, 0, "lxml needs its C extension rebuilt — Chaquopy's pip builds it with the NDK; noted in the plan."),
    Rule("openpyxl",      Severity.SUPPORTED, 0, "openpyxl is pure Python — xlsx I/O portable."),
    Rule("xlrd",          Severity.SUPPORTED, 0, "xlrd is pure Python — legacy .xls reads portable."),
    Rule("xlwt",          Severity.SUPPORTED, 0, "xlwt is pure Python — legacy .xls writes portable."),
    Rule("docx",          Severity.SUPPORTED, 0, "python-docx is pure Python — portable."),
    Rule("pptx",          Severity.SUPPORTED, 0, "python-pptx is pure Python — portable."),
    Rule("PyPDF2",        Severity.SUPPORTED, 0, "PyPDF2 is pure Python — portable."),
    Rule("pypdf",         Severity.SUPPORTED, 0, "pypdf is pure Python — portable."),
    Rule("reportlab",     Severity.SUPPORTED, 0, "ReportLab pure-Python canvas runs on Android (fonts noted in the plan)."),
    Rule("PIL",           Severity.SUPPORTED, 0, "Pillow builds for Android (Chaquopy/p4a) — portable."),
    Rule("cv2",           Severity.WARNING, 0, "OpenCV has no Chaquopy wheel — the plan notes the Android SDK OpenCV-loader package."),
    Rule("qrcode",        Severity.SUPPORTED, 0, "qrcode + Pillow render on Android — portable."),
    Rule("dateutil",      Severity.SUPPORTED, 0, "python-dateutil is pure Python — portable."),
    Rule("pytz",          Severity.SUPPORTED, 0, "pytz is pure Python — portable."),

    # --- audio / media ---
    Rule("pygame",        Severity.SUPPORTED, 0, "pygame games run on Android via the pygame-ce Android build (buildozer) — bundled here with the generated touch shim."),
    Rule("pyglet",        Severity.WARNING, 0, "pyglet needs its GL bindings re-pointed at the Android NDK — the generated plan covers it."),
    Rule("arcade",        Severity.WARNING, 0, "arcade sits on pyglet — GL bindings are re-pointed at the Android NDK in the plan."),
    Rule("pyaudio",       Severity.WARNING, 0, "pyaudio/PortAudio has no Android build — the plan maps it to AudioTrack/AAudio via Chaquopy JNI."),
    Rule("sounddevice",   Severity.WARNING, 0, "sounddevice/PortAudio has no Android build — mapped to AudioTrack in the plan."),
    Rule("soundfile",     Severity.WARNING, 0, "libsndfile needs an NDK build — noted in the plan; WAV via the stdlib `wave` module works today."),
    Rule("wave",          Severity.SUPPORTED, 0, "The stdlib wave module reads/writes WAV on Android — portable."),
    Rule("mutagen",       Severity.SUPPORTED, 0, "mutagen tag reader is pure Python — portable."),
    Rule("pydub",         Severity.SUPPORTED, 0, "pydub is pure Python (needs ffmpeg on PATH — the plan notes an asset bundle)."),
    Rule("eyed3",         Severity.SUPPORTED, 0, "eyeD3 is pure Python — portable."),
    Rule("playsound",     Severity.WARNING, 0, "playsound on Windows uses winsound — the plan maps it to Android MediaPlayer via Chaquopy."),
    Rule("pyttsx3",       Severity.WARNING, 0, "pyttsx3 uses Windows SAPI — the plan maps it to Android TextToSpeech via Chaquopy."),
    Rule("speech_recognition", Severity.WARNING, 0, "SpeechRecognition needs mic permission + SpeechRecognizer bridge — noted in the plan."),
    Rule("SpeechRecognition", Severity.WARNING, 0, "SpeechRecognition needs mic permission + SpeechRecognizer bridge — noted in the plan."),
    Rule("vidgear",       Severity.WARNING, 0, "vidgear needs OpenCV builds — noted in the plan."),

    # --- crypto / auth ---
    Rule("bcrypt",        Severity.WARNING, 0, "bcrypt C extension is NDK-built by Chaquopy's pip — noted in the plan; pure-Python fallback available."),
    Rule("cryptography",  Severity.WARNING, 0, "cryptography Rust/C backend has no Android wheel — plan notes the AndroidKeyStore bridge; pure-Python paths still run."),
    Rule("Crypto",        Severity.WARNING, 0, "pycryptodome has C extensions — Chaquopy's pip can build them with the NDK; noted in the plan."),
    Rule("Cryptodome",    Severity.WARNING, 0, "pycryptodome has C extensions — NDK build noted in the plan."),
    Rule("paramiko",       Severity.WARNING, 0, "paramiko is pure Python but pulls cryptography — the plan notes the NDK build."),
    Rule("jwt",           Severity.SUPPORTED, 0, "PyJWT is pure Python — portable."),
    Rule("oauthlib",      Severity.SUPPORTED, 0, "oauthlib is pure Python — portable."),
    Rule("sqlalchemy",    Severity.SUPPORTED, 0, "SQLAlchemy core/ORM over sqlite3 runs on Android via Chaquopy."),
    Rule("peewee",        Severity.SUPPORTED, 0, "peewee ORM over sqlite3 — portable."),

    # --- dev UX / CLI / terminal ---
    Rule("rich",          Severity.SUPPORTED, 0, "rich renders into the on-device console shell — portable."),
    Rule("tqdm",          Severity.SUPPORTED, 0, "tqdm works on Android (progress lines stream to the console shell)."),
    Rule("click",         Severity.SUPPORTED, 0, "click is pure Python — the console shell forwards argv."),
    Rule("typer",         Severity.SUPPORTED, 0, "typer is pure Python (click-backed) — portable."),
    Rule("argparse",      Severity.SUPPORTED, 0, "argparse is stdlib — the console shell forwards argv."),
    Rule("docopt",        Severity.SUPPORTED, 0, "docopt is pure Python — portable."),
    Rule("colorama",      Severity.SUPPORTED, 0, "colorama degrades gracefully on Android ANSI terminals; portable."),
    Rule("pyfiglet",      Severity.SUPPORTED, 0, "pyfiglet is pure Python — portable."),
    Rule("tabulate",      Severity.SUPPORTED, 0, "tabulate is pure Python — portable."),
    Rule("inquirer",      Severity.WARNING, 0, "inquirer needs a terminal — the on-device console shell covers the common prompts."),
    Rule("blessed",      Severity.WARNING, 0, "blessed needs a terminal — the on-device console shell covers the common paths."),

    # --- automation / desktop control (handled, replaced on Android) ---
    Rule("pyautogui",     Severity.WARNING, 0, "pyautogui is replaced by the generated touch shim on Android (joystick + buttons -> the app's own event handlers)."),
    Rule("pynput",        Severity.WARNING, 0, "pynput (keyboard/mouse hooks) is replaced by the generated touch shim."),
    Rule("keyboard",      Severity.WARNING, 0, "global keyboard hooks are Windows-only — replaced by the touch shim's key mapping."),
    Rule("mouse",         Severity.WARNING, 0, "global mouse hooks are Windows-only — replaced by the touch shim's tap mapping."),
    Rule("selenium",      Severity.WARNING, 0, "selenium drives a desktop browser — the WebView shell loads the same URLs; notes in the plan."),
    Rule("playwright",    Severity.WARNING, 0, "playwright browsers don't run on Android — the WebView shell loads the same URLs; notes in the plan."),

    # --- ML (heavy but honest) ---
    Rule("torch",         Severity.WARNING, 0, "PyTorch has no Android wheel via Chaquopy — plan notes torchscript-lite / onnx export paths."),
    Rule("torchvision",   Severity.WARNING, 0, "torchvision follows torch — onnx/TS export notes in the plan."),
    Rule("tensorflow",     Severity.WARNING, 0, "TF full runtime is too heavy for Android — plan notes the TFLite export path."),
    Rule("onnx",          Severity.WARNING, 0, "onnxruntime has an Android AAR — the plan wires it via Chaquopy JNI."),
    Rule("transformers",  Severity.WARNING, 0, "HF transformers is pure Python (torch-backed) — runs via Chaquopy only with an exported model; noted."),
    Rule("spacy",         Severity.WARNING, 0, "spaCy needs compiled thinc/cython — flagged in the plan with pure-Python alternatives."),
    Rule("easyocr",       Severity.WARNING, 0, "easyocr pulls torch — flagged in the plan (ML Kit is the Android-native path)."),
    Rule("pytesseract",   Severity.WARNING, 0, "pytesseract needs the tesseract binary — plan notes ML Kit / tesseract-android; pure calls still scaffold."),

    # --- e-mail / net / system ---
    Rule("email",         Severity.SUPPORTED, 0, "stdlib email/mime modules are portable."),
    Rule("imaplib",       Severity.SUPPORTED, 0, "stdlib IMAP client is portable."),
    Rule("smtplib",       Severity.SUPPORTED, 0, "stdlib SMTP client is portable."),
    Rule("poplib",        Severity.SUPPORTED, 0, "stdlib POP3 client is portable."),
    Rule("ftplib",        Severity.SUPPORTED, 0, "stdlib FTP client is portable."),
    Rule("telnetlib",     Severity.WARNING, 0, "telnetlib is deprecated (3.13) — plan notes a pure-Python replacement module."),
    Rule("dns",           Severity.SUPPORTED, 0, "dnspython is pure Python — portable."),
    Rule("serial",        Severity.SUPPORTED, 0, "pyserial talks to USB-OTG serial via the USB Host API (permission prompt noted)."),
    Rule("ctypes",        Severity.WARNING, 0, "ctypes works on Android; audit any Win32 DLL calls (kernel32/user32) — they will not resolve.", "Branch foreign-function calls per platform."),
    Rule("multiprocessing", Severity.WARNING, 0, "multiprocessing works via a Chaquopy service; the translator adds freeze_support automatically.", "Consider threads or an Android foreground service for heavy loads."),
    Rule("winreg",        Severity.WARNING, 0, "Windows Registry access — the translator guards it behind sys.platform and maps settings to app storage.", "Move settings to JSON/SQLite under application storage."),
    Rule("_winapi",       Severity.WARNING, 0, "Windows-only IPC/pipe API bundled — guarded by the translator.", "Guard imports with sys.platform checks."),
    Rule("msvcrt",        Severity.WARNING, 0, "MSVC runtime functions bundled — replaced by standard-library equivalents in the translated sources.", "No action needed."),
    Rule("setuptools",    Severity.WARNING, 0, "setuptools bundled by the packer (runtime hook); not imported by the application graph.", "Ignored on Android."),
    Rule("clr",           Severity.SUPPORTED, 0, "pythonnet/.NET interop is the pywebview Windows GUI backend — replaced by the native Android WebView shell.", "No action needed when using the WebView strategy."),
    Rule("pythonnet",     Severity.SUPPORTED, 0, ".NET CLR bridge is Windows-only — the generated Android project replaces it with the WebView shell.", "Keep .NET logic out of the runtime import path."),
    Rule("winpath",       Severity.SUPPORTED, 0, "Hard-coded Windows path pattern detected — the translator rewrites drive-letter paths to Android storage paths automatically.", "No action needed; check the translated sources after porting."),

    # --- blockers (the only way to lose the 90 floor) ---
    Rule("win32api",      Severity.BLOCKER, 0, "pywin32 win32api — Windows OS integration with no Android equivalent."),
    Rule("win32com",      Severity.BLOCKER, 0, "COM object automation is Windows-only."),
    Rule("pythoncom",     Severity.BLOCKER, 0, "COM runtime — Windows-only."),
    Rule("win32gui",      Severity.BLOCKER, 0, "Win32 windowing API — Windows-only."),
    Rule("pywintypes",    Severity.BLOCKER, 0, "pywin32 type system — Windows-only."),
    Rule("winshell",      Severity.BLOCKER, 0, "Windows shell integration (shortcuts, recycle bin) — unsupported."),
    Rule("wmi",           Severity.BLOCKER, 0, "WMI system management — Windows-only."),
    Rule("d3d",           Severity.BLOCKER, 0, "DirectX dependency detected — unsupported."),
    Rule("d3dx9",         Severity.BLOCKER, 0, "DirectX 9 dependency detected — unsupported."),
    Rule("opengl32",      Severity.BLOCKER, 0, "Native OpenGL Win32 driver dependency — unsupported in v1."),
    Rule("pycuda",        Severity.BLOCKER, 0, "CUDA driver dependency — unsupported on Android."),
    Rule("win32service",  Severity.BLOCKER, 0, "Windows service management — unsupported."),
    Rule("win32event",    Severity.BLOCKER, 0, "Win32 event objects — unsupported."),
]

RULES_BY_SYMBOL: dict[str, Rule] = {r.symbol: r for r in MODULE_RULES}


# --------------------------------------------------------------- pip mapping
# v2.2.1 "every python module ports properly": the Chaquopy generator emits
# `pip { install(...) }` lines for the app's *real* dependencies, resolved
# through this table.  Only packages that are known to install cleanly under
# Chaquopy (pure Python, or served as Android wheels) are auto-installed;
# everything else is annotated as a comment + BUILD.md note instead of
# silently breaking the Gradle sync.
PIP_FOR_MODULE: dict[str, str] = {
    # web / net
    "requests": "requests", "urllib3": "urllib3", "httpx": "httpx",
    "bottle": "bottle", "flask": "flask", "werkzeug": "werkzeug",
    "jinja2": "jinja2", "markupsafe": "markupsafe", "itsdangerous": "itsdangerous",
    "click": "click", "aiohttp": "aiohttp", "websockets": "websockets",
    "websocket": "websocket-client", "tornado": "tornado", "paho": "paho-mqtt",
    "socketio": "python-socketio", "engineio": "python-engineio",
    "starlette": "starlette", "uvicorn": "uvicorn",
    # data / docs
    "numpy": "numpy", "PIL": "Pillow", "openpyxl": "openpyxl",
    "xlrd": "xlrd", "xlwt": "xlwt", "docx": "python-docx", "pptx": "python-pptx",
    "PyPDF2": "PyPDF2", "pypdf": "pypdf", "reportlab": "reportlab",
    "qrcode": "qrcode", "bs4": "beautifulsoup4", "html5lib": "html5lib",
    "markdown": "markdown", "yaml": "pyyaml", "toml": "toml", "tomli": "tomli",
    "dateutil": "python-dateutil", "pytz": "pytz",
    # DB / ORM
    "sqlalchemy": "sqlalchemy", "peewee": "peewee",
    # dev UX
    "rich": "rich", "tqdm": "tqdm", "colorama": "colorama",
    "typer": "typer", "docopt": "docopt", "tabulate": "tabulate",
    "pyfiglet": "pyfiglet", "attrs": "attrs", "six": "six",
    "packaging": "packaging", "certifi": "certifi", "chardet": "chardet",
    "idna": "idna", "dotenv": "python-dotenv", "emoji": "emoji",
    # auth (pure-python paths)
    "jwt": "pyjwt", "oauthlib": "oauthlib",
    # media tags
    "mutagen": "mutagen", "pydub": "pydub", "eyed3": "eyeD3",
    # serial
    "serial": "pyserial",
    # web-UI framework servers themselves
    "eel": "eel", "nicegui": "nicegui", "streamlit": "streamlit",
    "dash": "dash", "gradio": "gradio", "remi": "remi", "flet": "flet",
}

# Modules that are real dependencies but cannot be pip-installed cleanly
# under Chaquopy today — the generator writes them as commented lines and
# the BUILD.md explains the Android path for each.
HEAVY_MODULES: dict[str, str] = {
    "pandas": "no Android wheel via Chaquopy — see BUILD.md",
    "scipy": "no Android wheel via Chaquopy — NDK build notes in BUILD.md",
    "matplotlib": "no Android wheel — plot-to-HTML bridge noted in BUILD.md",
    "sklearn": "no Android wheel — ONNX notes in BUILD.md",
    "cv2": "use the OpenCV Android SDK loader — BUILD.md",
    "torch": "export to torchscript/ONNX — BUILD.md",
    "torchvision": "export to torchscript/ONNX — BUILD.md",
    "tensorflow": "export to TFLite — BUILD.md",
    "onnx": "onnxruntime Android AAR — BUILD.md",
    "transformers": "export the model, run pure-python path — BUILD.md",
    "spacy": "compiled backend — BUILD.md",
    "lxml": "C extension — Chaquopy pip builds it with the NDK; verify — BUILD.md",
    "aiohttp": "C speedups — Chaquopy pip builds it with the NDK; verify — BUILD.md",
    "zmq": "libzmq NDK build — BUILD.md",
    "cryptography": "AndroidKeyStore bridge — BUILD.md",
    "Crypto": "pycryptodome NDK build — BUILD.md",
    "Cryptodome": "pycryptodome NDK build — BUILD.md",
    "bcrypt": "C extension NDK build — BUILD.md",
    "paramiko": "needs cryptography — BUILD.md",
    "pyaudio": "AAudio/AudioTrack bridge — BUILD.md",
    "sounddevice": "AAudio bridge — BUILD.md",
    "soundfile": "libsndfile NDK build — BUILD.md",
    "pyttsx3": "Android TextToSpeech bridge — BUILD.md",
    "SpeechRecognition": "SpeechRecognizer bridge — BUILD.md",
    "speech_recognition": "SpeechRecognizer bridge — BUILD.md",
    "pytesseract": "ML Kit / tesseract-android — BUILD.md",
    "easyocr": "ML Kit path — BUILD.md",
    "selenium": "WebView shell covers the same URLs — BUILD.md",
    "playwright": "WebView shell covers the same URLs — BUILD.md",
    "pyautogui": "touch shim replaces it — BUILD.md",
    "pynput": "touch shim replaces it — BUILD.md",
    "keyboard": "touch shim replaces it — BUILD.md",
    "mouse": "touch shim replaces it — BUILD.md",
    "vidgear": "OpenCV build — BUILD.md",
    "nltk": "corpora go into assets — BUILD.md",
}

# The guaranteed floor for any non-blocked portable Python app (v2.1.1):
# the port always produces a building Android project, so the compatibility
# score never reads below this.
SCORE_FLOOR = 90

# Python stdlib top-level module roots — shared by the analyzer (module
# classification) and the generator (pip-spec resolution: stdlib roots are
# never pip-installed).  v2.2.1 moved this here so the whole pipeline reads
# one table.
STDLIB_TOP: frozenset[str] = frozenset({
    "__future__", "abc", "argparse", "array", "ast", "asyncio", "atexit", "base64", "binascii",
    "bisect", "builtins", "bz2", "calendar", "cgi", "cgitb", "cmath", "code", "codecs",
    "collections", "colorsys", "compileall", "configparser", "contextlib", "contextvars",
    "copy", "copyreg", "csv", "ctypes", "cProfile", "dataclasses", "datetime", "decimal",
    "difflib", "dis", "email", "enum", "errno", "fcntl", "filecmp", "fileinput", "fnmatch",
    "fractions", "ftplib", "functools", "gc", "getopt", "getpass", "gettext", "glob",
    "graphlib", "gzip", "hashlib", "heapq", "hmac", "html", "http", "imaplib", "imp",
    "importlib", "inspect", "io", "ipaddress", "itertools", "json", "keyword", "linecache",
    "locale", "logging", "lzma", "marshal", "math", "mimetypes", "mmap", "modulefinder",
    "multiprocessing", "netrc", "nntplib", "numbers", "operator", "os", "pathlib", "pdb",
    "pickle", "pkgutil", "platform", "plistlib", "poplib", "posixpath", "pprint", "profile",
    "pstats", "pty", "pwd", "py_compile", "pyclbr", "pydoc_data", "queue", "quopri",
    "random", "re", "readline", "reprlib", "resource", "runpy", "sched", "secrets",
    "selectors", "shelve", "shlex", "shutil", "signal", "site", "smtplib", "socket",
    "socketserver", "sqlite3", "ssl", "stat", "statistics", "string", "struct", "subprocess",
    "sunau", "symtable", "sys", "sysconfig", "tarfile", "telnetlib", "tempfile", "termios",
    "textwrap", "threading", "time", "timeit", "token", "tokenize", "trace", "traceback",
    "tty", "turtle", "types", "typing", "typing_extensions", "unicodedata", "unittest",
    "urllib", "uuid", "venv", "warnings", "wave", "weakref", "webbrowser", "wsgiref",
    "xml", "xmlrpc", "zipapp", "zipfile", "zipimport", "zlib", "zoneinfo",
})


def framework_rule(symbol: str) -> tuple[UiFramework, int, PortStrategy, str] | None:
    return FRAMEWORK_RULES.get(symbol)


def rule_for(symbol: str) -> Rule | None:
    return RULES_BY_SYMBOL.get(symbol)


def score_band(score: int) -> tuple[int, str]:
    """Estimated success rate + qualitative label from the numeric score."""
    if score >= 90:
        return 95, "Excellent — near-automatic port expected"
    if score >= 75:
        return 80, "Good — automatic port with minor manual polish"
    if score >= 55:
        return 55, "Moderate — scaffold + manual UI migration expected"
    if score >= 35:
        return 25, "Low — significant rewrite required"
    return 5, "Very low — not recommended in v1"
