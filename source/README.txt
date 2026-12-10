================================================================
 OpenPort Studio v3.0 — Build Once. Play Anywhere.
================================================================

WHAT THIS IS
------------
A fully self-contained Windows tool that ports apps to Android.
Everything it needs is INSIDE this folder — Python, JDK 17, the
Android build tools, the signing key generation, the lot. Nothing
to install, nothing to pip, no network needed, no "missing
package" errors ever again (that was the bug that killed v2).

WHAT IT DOES
------------
  1. You give it a Windows .exe (or a http(s) URL).
  2. It dissects the exe: PyInstaller / pywebview / WebView2 /
     Electron shells, the web target URL, the window title, the icon.
  3. It generates a real Android app project, and AUTOMATICALLY
     builds a signed, installable APK with the bundled toolchain
     (aapt2 -> javac -> d8 -> zipalign -> apksigner). Seconds, offline.
  4. If a phone is plugged in with USB debugging, it installs it.

HOW TO USE
----------
  - Double-click OpenPort.bat and type/paste a path, or
  - Drag any .exe onto OpenPort.bat, or
  - Drag a whole folder of exes onto it (batch mode), or
  - From a terminal:
      OpenPort.bat C:\path\to\app.exe
      OpenPort.bat https://yourwebapp.example.com
      OpenPort.bat C:\apps\*.exe
      OpenPort.bat app.exe --out D:\Ports

WHAT HAPPENS TO MY APK
----------------------
  <exe folder>\OpenPort-Ports\<AppName>-android\app-release.apk
  Copy that file to any Android phone (min Android 7.0) and open it.
  The APK is signed and installs like any normal app.

WHAT CAN AND CANNOT BE PORTED (honest limits)
---------------------------------------------
  PORTED AUTOMATICALLY (perfect ports):
    - pywebview apps            (python + webview shell)
    - WebView2 / Edge shells    (pythonnet, pythonnet-webview2)
    - Electron / CEF apps       (when the web target is detectable)
    - any app that is really a web app in disguise
    - any web URL you paste directly

  NOT PORTABLE (this is physics, not a tool limitation):
    - native C/C++ machine-code apps (they draw their own UI and
      compile x86-64 instructions Android cannot run)
    - tkinter/customtkinter/PyQt desktop apps
    - pygame games
    For these OpenPort tells you exactly what it found, and if the
    app has a web version (URL), it will still build the Android
    shell for it right away.

FOLDERS
-------
  openport\    the tool (pure Python, standard library only)
  tools\python embedded Python 3.12      (runs the tool)
  tools\jdk    Temurin JDK 17            (javac + keytool)
  tools\android-sdk
     build-tools\35.0.0                 (aapt2, d8, zipalign, apksigner)
     platforms\android-35                (android.jar)
     platform-tools                      (adb, for installing)
  keystore\    generated on first build (openport-release.keystore)
  logs\        openport.log — full session log

SIGNING
-------
  APKs are signed with the locally generated key in
  keystore\openport-release.keystore (store/key password: openport).
  Re-sign with your own key before publishing to Play Store.

TROUBLESHOOTING
---------------
  - "SmartScreen prevented..." when unzipping: use "Extract anyway";
    the zip contains only the tools listed above.
  - If an antivirus quarantines aapt2.exe/d8.jar (build tools are
    sometimes falsely flagged), restore it — they are Google's own
    official Android build tools.
  - The console never closes on an error anymore: you always get a
    red box with the reason plus logs\openport.log.

Made by Saket Gangulakunti — OpenPort v3.0.
