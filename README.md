PyWin2Droid
Python Windows apps → Android APKs. Fully automatic. Zero installs.

PyWin2Droid is a self-contained Windows toolkit (GUI + CLI) that takes a Windows .exe built from Python and turns it into an installable Android .apk. Everything needed to build — Python, Java, the Android SDK build tools, accepted licenses — ships inside the kit. You never install anything, and you never need the internet.

Formerly OpenPort Studio. The tool now does one thing and does it right: if it is a Python app, it ports.

What it does
Input
Output
Any Windows .exe made from Python (PyInstaller, py2exe, cx_Freeze, plain CPython)	A signed, installable Android .apk

One command, one click, no excuses:

text
PyWin2Droid.exe port sovamc.exe --out SovaMC.apk
What's inside the kit
Nothing to download, nothing to configure. Unzip and go.

Component
Version
Purpose
PyWin2Droid (GUI + CLI)	—	The porter itself
Embedded Python	3.12	Runs the build scripts and the analysis engine
Temurin JDK	17	Java tooling for the Android build lane
Android build-tools	35.0.0	aapt2, javac, d8, zipalign, apksigner
Android platform	35 (android.jar)	Compile target for every APK
Android platform-tools	latest	adb, for installing straight to a device
Android SDK licenses	pre-accepted	No license prompts, ever

The kit is delivered as numbered 50 MB parts plus JOIN-PARTS.bat. Double-click the .bat, it stitches the parts back together and verifies the SHA-256 checksum before unpacking.

Every Python app ports
Pick your app. That's the strategy — there is no "not portable" answer for Python.

Your app is...
How it ports
PyQt6 / PyQt5 / PySide2 / PySide6 with a web target (e.g. an app whose window loads a site)	Ported as the app's web version: an Android WebView shell APK pointing at the detected URL. A detected web target always wins.
PyQt6 native (e.g. SovaMC-style Minecraft launchers)	Native APK with the embedded Python runtime and the full PyQt6 runtime on device.
tkinter / CustomTkinter	Native APK with embedded Python + Tk runtime.
pygame / pyglet / Kivy / wxPython / PySimpleGUI	Native APK with embedded Python runtime.
Console / script tools	APK with embedded Python and a terminal front-end.
pywebview / CEF / Electron-style Python wrappers	Ported as webview_local or webview_url shells.

The rule the engine follows
Scan the binary. If a real web target is found (noise like python.org, qt.io, microsoft.com is filtered out), the app is ported as its web shell — even if native UI markers were also found.
Otherwise, the app is ported natively: the Python payload is extracted from the exe and shipped inside the APK with an on-device Python runtime.
Only non-Python architectures (.NET, pure Electron, Flutter) are out of scope — this kit is a pywin2droid porter, Python Windows to Android, and nothing else.
Java-scanning apps: we ship the Java
Some Python apps scan the machine for a Java runtime before they will start — Minecraft launchers are the classic case (SovaMC scans for Java, then for a .minecraft folder).

PyWin2Droid handles both on Android:

Embedded Java runtime. If the analysis detects a Java scan (javaw, JAVA_HOME, "looking for Java", jre/jdk probing), the APK is built with an embedded OpenJDK runtime. The app's scan succeeds on device — no user setup, no error, no crash.
.minecraft remapped to Android storage. Windows-style path probing (%APPDATA%\.minecraft, C:\Users\...\AppData) is translated to Android equivalents under /storage/emulated/0/ (and the app's private files dir when storage permissions are not granted). The launcher finds a home for its game folder on the phone.
Same story for any other home-folder convention: Steam-lib-like, Documents, ProgramData — scanned paths map to their Android counterparts automatically.

Quick start
GUI
Unzip the kit (run JOIN-PARTS.bat first if you received split parts).
Double-click PyWin2Droid.exe.
Pick your .exe, pick an output folder, click Port.
Install the produced .apk on your phone.
CLI
text
PyWin2Droid.exe port <app.exe> [--out <name.apk>]
PyWin2Droid.exe analyze <app.exe>
PyWin2Droid.exe doctor        (verifies every bundled tool)
doctor checks that the embedded Python, JDK, aapt2, d8, zipalign, apksigner and adb all run, and that licenses are accepted — before you ever start a port. A port never fails for a missing tool, because the tools are all in the box.

The pipeline (what happens automatically)
Scan — identify the packer, extract markers, toolkits, and noise-filtered URLs from the binary.
Decide — web target found → WebView shell; otherwise native Python port with runtime selection.
Extract — pull the Python payload (PYZ / sources / resources) out of the exe.
Assemble — build the Android project: manifest, icon, launch activity, embedded runtimes (Python, and Java if the app scans for it), payload, and mapped data paths.
Build — aapt2 → javac → d8 → zipalign → apksigner, all from the bundled tools, fully offline.
Verify — the APK is signed and checked; you get a build report next to the file.
No steps are left to you. No errors left to fix. Porting should automatically make the APK — and it does.

System requirements
PC side: Windows 10/11 64-bit, ~2 GB free disk during a build, no internet.
Phone side: any Android 8.0+ device. Enable "install unknown apps" for your file manager (or use the kit's bundled adb install).

FAQ
Does it port .NET or Electron apps?
No. The tool is now purely a pywin2droid porter: Python Windows apps to Android. Every Python app ports; other stacks are out of scope.

Is any Android SDK install needed?
No. build-tools, platform, adb and licenses are inside the kit.

Where does the ported app keep its files?
Windows home/AppData conventions are remapped to Android storage (/storage/emulated/0/... plus private app storage). Minecraft launchers get a .minecraft location on device automatically.

What if my app needs Java?
The build detects Java scans and embeds an OpenJDK runtime in the APK. The scan passes on device.

Is the build online at any point?
No. The whole lane — analysis, payload, compile, sign — runs from the bundled tools.

Kit layout
text
PyWin2Droid/
  PyWin2Droid.exe          GUI + CLI launcher
  JOIN-PARTS.bat            re-joins split delivery parts (if used)
  runtime/
    python/                 embedded Python 3.12 (build side)
    jdk/                   Temurin JDK 17 (build side + embedded app runtime)
    android/
      build-tools/35.0.0/  aapt2, d8, zipalign, apksigner
      platform-35/         android.jar
      platform-tools/      adb
      licenses/             pre-accepted
  tools/                   analysis + build scripts
  README.md                this file
PyWin2Droid — Python Windows in, Android out.
