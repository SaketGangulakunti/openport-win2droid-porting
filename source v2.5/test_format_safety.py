"""Format-string safety tests — the "Single '}' encountered in format
string" crash class must be impossible anywhere in OpenPort.

Regression background: a hostile product name (braces / percent / dollar /
XML symbols / Unicode) or a template mixing placeholders with CSS, Kotlin,
Gradle or JSON braces used to abort the whole pipeline.  These tests prove
the crash class is dead at every layer:

1. :mod:`safefmt` unit behaviour (never raises, escapes preserved);
2. report generation with hostile metadata (never raises, files written);
3. generator strategies with hostile app names (project still generated);
4. the extractor skipping locked entries instead of aborting;
5. the full CLI success criterion: ``python -m openport port example.exe``
   exits 0 with analysis, project and reports on disk.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from openport.core import generator, reports
from openport.core.models import (AnalysisResult, AppMetadata, Finding,
                                  ModuleInfo, PackagingKind, PortStrategy,
                                  Severity, UiFramework)
from openport.core.safefmt import safe_format, sanitize_filename

CONUNDRUM = Path("/home/z/my-project/upload/Conundrum.exe")

# The single most hostile product name we can think of: braces (the original
# crash), percent, dollar, XML symbols, quotes, backslashes, control char,
# emoji and combining marks.
EVIL_NAME = 'Brace{y}App } {0}% $data <b>&"\' \\ Ünïcode🎉'


def _hostile_result(name: str = EVIL_NAME, strategy: PortStrategy = PortStrategy.WEBVIEW_SHELL) -> AnalysisResult:
    return AnalysisResult(
        metadata=AppMetadata(
            exe_path=Path(f"C:/evil/{sanitize_filename(name, 'x')}.exe"),
            file_size=123,
            sha256="ab" * 32,
            product_name=name,
            file_version="1.0}0",
            company="ACME {Inc}",
            description="{description} 100%",
            machine="x86_64",
            subsystem="console",
        ),
        packaging=PackagingKind.PYINSTALLER_ONEFILE,
        python_version="3.12",
        python_lib="python312.dll",
        pyinstaller_version="6.x",
        framework=UiFramework.WEBVIEW,
        entry_point="app{1}.pyc",
        modules=[ModuleInfo(name="web{view}", kind="site", size=10),
                 ModuleInfo(name="bottle", kind="site", size=20)],
        imported_graph_roots=["webview", "bottle"],
        has_pyz=True,
        findings=[Finding(Severity.SUPPORTED, "webview", "pywebview {ok} 100% fine"),
                  Finding(Severity.WARNING, "ctypes", "ctypes {needs} care", 5,
                          "check {native} calls")],
        score=82,
        strategy=strategy,
        success_rate=80,
    )


# ============================================================== safefmt
class TestSafeFormat:
    def test_css_braces_do_not_crash(self):
        """The literal regression: CSS braces + one placeholder."""
        tpl = "body { color: red; }\n.title { name: {name}; }"
        out = safe_format(tpl, name="OpenPort")
        assert "Single '}'" not in out          # never raised, never echoed
        assert "color: red" in out
        assert "OpenPort" in out

    def test_kotlin_doubled_braces_still_render(self):
        """Well-formed {{ }} templates render EXACTLY like str.format."""
        tpl = "class A {{ fun x() {{ return {n} }} }}"
        assert safe_format(tpl, n=1) == tpl.format(n=1)

    def test_values_containing_braces_are_safe(self):
        out = safe_format("<app>{name}</app>", name="Weird}App{2}")
        assert "Weird}App{2}" in out

    def test_missing_keys_stay_literal(self):
        out = safe_format("keep {unknown} and {known}", known="v")
        assert "{unknown}" in out and "v" in out

    def test_positional_hex_format(self):
        assert safe_format("#{:02X}{:02X}{:02X}", 15, 23, 42) == "#0F172A"

    def test_stray_close_brace_only(self):
        out = safe_format("a } b {c}", c="z")
        assert out == "a } b z"

    def test_no_braces_fast_path(self):
        assert safe_format("plain text") == "plain text"

    def test_never_raises_fuzz(self):
        import itertools
        pieces = ["{", "}", "{{", "}}", "{x}", "{0}", "{!r}", "{:>5}", "a", "%", "$"]
        for combo in itertools.product(pieces, repeat=3):
            safe_format("".join(combo), x=1)     # must not raise for ANY combo
        for combo in itertools.product(pieces, repeat=2):
            safe_format("".join(combo), 7)       # positional path too


class TestSanitizeFilename:
    def test_braces_and_slashes_removed(self):
        assert "{" not in sanitize_filename(EVIL_NAME)
        assert "/" not in sanitize_filename(EVIL_NAME)
        assert "\\" not in sanitize_filename(EVIL_NAME)

    def test_windows_reserved_names(self):
        assert sanitize_filename("CON").startswith("_")

    def test_empty_falls_back(self):
        assert sanitize_filename("") == "report"
        assert sanitize_filename("   ") == "report"

    def test_length_cap(self):
        assert len(sanitize_filename("x" * 500)) <= 80

    def test_unicode_survives(self):
        assert "Ünïcode" in sanitize_filename(EVIL_NAME)


# ============================================================== reports
class TestHostileReports:
    def test_reports_never_crash_hostile_metadata(self, tmp_path):
        result = _hostile_result()
        paths = reports.write_reports(result, tmp_path)
        for key in ("html", "json", "md"):
            assert Path(paths[key]).is_file()
            assert Path(paths[key]).stat().st_size > 0

    def test_html_contains_escaped_name(self, tmp_path):
        result = _hostile_result()
        paths = reports.write_reports(result, tmp_path)
        text = Path(paths["html"]).read_text(encoding="utf-8")
        assert "Brace{y}App" in text               # present (escaped where HTML needs it)
        assert "&lt;b&gt;" in text or "<b>" not in text.split("<title>")[1][:200]

    def test_fallback_template_used_when_builder_dies(self, tmp_path, monkeypatch):
        monkeypatch.setattr(reports, "build_html", lambda r: (_ for _ in ()).throw(ValueError("Single '}' encountered in format string")))
        result = _hostile_result()
        paths = reports.write_reports(result, tmp_path)
        text = Path(paths["html"]).read_text(encoding="utf-8")
        assert "Simplified report" in text        # fallback, not a crash
        assert "82%" in text

    def test_json_round_trips(self, tmp_path):
        paths = reports.write_reports(_hostile_result(), tmp_path)
        import json as _json
        data = _json.loads(Path(paths["json"]).read_text(encoding="utf-8"))
        assert data["product"] == EVIL_NAME


# ============================================================== generator
class TestHostileGenerator:
    def test_webview_shell_with_braces_in_name(self, tmp_path):
        result = _hostile_result()
        root = generator.generate(result, tmp_path)
        assert (root / "app/build.gradle.kts").is_file()
        assert (root / "app/src/main/AndroidManifest.xml").is_file()
        # Kotlin/Gradle braces are intact — a buildable project, not soup
        gradle = (root / "app/build.gradle.kts").read_text(encoding="utf-8")
        assert "plugins {" in gradle and "android {" in gradle

    def test_chaquopy_with_braces_in_name(self, tmp_path):
        result = _hostile_result(strategy=PortStrategy.CHAQUOPY)
        result.framework = UiFramework.CONSOLE
        root = generator.generate(result, tmp_path)
        assert (root / "app/src/main/python/main.py").is_file()

    def test_kivy_with_braces_in_name(self, tmp_path):
        result = _hostile_result(strategy=PortStrategy.KIVY_BUILDOZER)
        result.framework = UiFramework.TKINTER
        root = generator.generate(result, tmp_path)
        assert (root / "buildozer.spec").is_file()
        assert (root / "main.py").is_file()


# ============================================================== extractor
class TestExtractorResilience:
    def test_locked_entry_skipped_not_fatal(self, tmp_path, monkeypatch):
        from openport.core.extractor import PyInstallerArchive
        from openport.core.models import TocEntry

        arch = PyInstallerArchive(b"", "fake")
        boom = TocEntry(name="locked{file}.dll", position=0, compressed_size=0,
                        uncompressed_size=0, compressed=False, entry_type="b", data=b"x")
        good = TocEntry(name="ok.bin", position=0, compressed_size=0,
                        uncompressed_size=0, compressed=False, entry_type="b", data=b"ok")
        arch.entries = [boom, good]

        def deny(self, entry, out_dir, written):
            if entry.name.startswith("locked"):
                raise PermissionError(13, "Permission denied: 'C:\\locked{file}.dll'")
            written.append(out_dir / entry.name)

        monkeypatch.setattr(PyInstallerArchive, "_extract_entry", deny)
        written = arch.extract_to(tmp_path)
        assert written == [tmp_path / "ok.bin"]      # the port continues


# ============================================================== pipeline e2e
class TestPipelineNeverDiesOnReports:
    def test_write_reports_oserror_degrades(self, tmp_path, monkeypatch):
        from openport.core import pipeline as pl

        def boom(result, out_dir):
            raise PermissionError(13, "access is denied: reports")

        monkeypatch.setattr(pl, "write_reports", boom)
        manifest = pl.convert(CONUNDRUM, tmp_path)   # report stage fails…
        assert not manifest.get("blocked")           # …but the port finished
        assert (tmp_path / "android").is_dir()


@pytest.mark.skipif(not CONUNDRUM.exists(), reason="fixture EXE not present")
class TestSuccessCriterion:
    """`python -m openport port example.exe` must exit 0."""

    def test_port_example_exe(self, tmp_path, monkeypatch):
        from openport.cli import main
        example = tmp_path / "example.exe"
        example.write_bytes(CONUNDRUM.read_bytes())
        monkeypatch.chdir(tmp_path)
        rc = main(["port", str(example), "--no-banner"])
        assert rc == 0
        out = tmp_path / "openport-output" / "example"
        assert (out / "android").is_dir()                    # project generated
        assert any((out / "reports").glob("*.html"))         # HTML report exists
        assert any((out / "reports").glob("*.json"))         # JSON report exists
