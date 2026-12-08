# OpenPort Roadmap

## v1.0 — Android (shipped)
- Analyzer: PE headers, subsystem, sections, packer detection, PyInstaller cookie/TOC/PYZ
- Extractor: self-contained CArchive + PYZ parser (zlib, .pyc header rebuild, onefile/onedir)
- Bytecode: import graph + constants recovery (marshal / xdis / raw scan fallback chain)
- Translator: Windows path + API mapping rules, source rewrites (winreg guards, freeze_support)
- Generator: webview_shell / chaquopy / kivy_buildozer strategies; icons, splash, manifest,
  adaptive launcher icons, offline page, signing config, openport.json port manifest
- Builder: toolchain detection, keytool keystore creation, gradle/buildozer invocation,
  APK structure + signature validation
- Reports: HTML / JSON / Markdown compatibility reports
- GUI: PyQt6, dark & light themes, dashboard/projects/convert/logs/reports/settings
- CLI: full headless pipeline

## v1.1
- Decompilation integration for Python ≤ 3.8 bundles (uncompyle6/decompyle3)
- Tk widget-tree parsing for richer Kivy scaffolds
- Automatic requirements.txt inference → Chaquopy pip block

## v2.0 — Multi-target
- Linux (AppImage/deb) and macOS (.app) generators
- Windows ARM64 target
- Plugin system & script extensions
- Marketplace for porting profiles
- AI assistant (offline model) for migration suggestions
- Cloud device-lab smoke tests of generated APKs
