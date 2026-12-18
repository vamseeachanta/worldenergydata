"""CLI delivery requirements, isolated from report data and browser execution."""

import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def cli(monkeypatch, tmp_path):
    script = (
        Path(__file__).resolve().parents[3]
        / "scripts/reporting/assemble_lt_comprehensive.py"
    )
    spec = importlib.util.spec_from_file_location("lt_delivery_cli", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result = SimpleNamespace(
        economics_run=SimpleNamespace(results=[object()]), executive_summary=["Finding"]
    )
    monkeypatch.setattr(module, "assemble_comprehensive_report", lambda: result)
    monkeypatch.setattr(
        module, "write_manifest", lambda *args: tmp_path / "report.manifest.json"
    )
    monkeypatch.setattr(sys, "argv", [str(script), "--output-dir", str(tmp_path)])
    return module


def test_default_allows_markdown_and_html_without_pdf(cli, monkeypatch, capsys):
    monkeypatch.setattr(
        cli,
        "render_all",
        lambda *args: {"markdown": Path("report.md"), "html": Path("report.html")},
    )
    assert cli.main() == 0
    assert "Fields covered: 1" in capsys.readouterr().out


@pytest.mark.parametrize(
    "case",
    ["unreported", "missing", "directory", "empty", "text", "stale", "unreadable"],
)
def test_strict_rejects_unusable_pdf(cli, monkeypatch, tmp_path, capsys, case):
    sys.argv.append("--require-pdf")
    pdf = tmp_path / "comprehensive_2026.pdf"
    markdown = tmp_path / "report.md"
    markdown.write_text("Retained Markdown", encoding="utf-8")
    manifest_paths = []

    def manifest(result, paths, directory):
        manifest_paths.append(dict(paths))
        return directory / "report.manifest.json"

    monkeypatch.setattr(cli, "write_manifest", manifest)
    # A stale file must fail even when it is returned by the renderer.
    if case in {"unreported", "stale"}:
        pdf.write_bytes(b"%PDF-1.4\nold output")
        os.utime(pdf, (1, 1))

    def render(*args):
        if case == "directory":
            pdf.mkdir()
        elif case == "empty":
            pdf.write_bytes(b"")
        elif case == "text":
            pdf.write_bytes(b"PDF unavailable")
        elif case == "unreadable":
            pdf.write_bytes(b"%PDF-1.4\noutput")
        paths = {"markdown": markdown}
        if case != "unreported":
            paths["pdf"] = pdf
        return paths

    monkeypatch.setattr(cli, "render_all", render)
    if case == "unreadable":
        original_open = Path.open

        def open_file(path, *args, **kwargs):
            mode = args[0] if args else kwargs.get("mode", "r")
            if path == pdf and mode == "rb":
                raise PermissionError("PDF cannot be read")
            return original_open(path, *args, **kwargs)

        monkeypatch.setattr(Path, "open", open_file)
    assert cli.main() == 1
    captured = capsys.readouterr()
    assert "Required PDF delivery failed" in captured.err
    assert "Fields covered: 1" in captured.out
    assert manifest_paths == [{"markdown": markdown}]
    assert markdown.read_text(encoding="utf-8") == "Retained Markdown"
    if case in {"unreported", "stale"}:
        assert pdf.read_bytes() == b"%PDF-1.4\nold output"


def test_strict_accepts_new_pdf_and_preserves_manifest_output(
    cli, monkeypatch, tmp_path, capsys
):
    sys.argv.append("--require-pdf")

    def render(*args):
        pdf = tmp_path / "comprehensive_2026.pdf"
        pdf.write_bytes(b"%PDF-1.4\noutput")
        return {"pdf": pdf}

    monkeypatch.setattr(cli, "render_all", render)
    assert cli.main() == 0
    captured = capsys.readouterr()
    assert "Wrote manifest:" in captured.out
    assert "Wrote pdf:" in captured.out
    assert not captured.err


@pytest.mark.parametrize(
    "lag_ms, expected",
    [(10, 0), (1000, 1)],
    ids=["file clock tick behind", "written a second earlier"],
)
def test_strict_allows_only_the_file_clock_lag(
    cli, monkeypatch, tmp_path, lag_ms, expected
):
    """A new file may be stamped one clock tick before the run started."""
    sys.argv.append("--require-pdf")
    started_ns = 1_800_000_000_000_000_000
    monkeypatch.setattr(cli, "time", SimpleNamespace(time_ns=lambda: started_ns))

    def render(*args):
        pdf = tmp_path / "comprehensive_2026.pdf"
        pdf.write_bytes(b"%PDF-1.4\noutput")
        stamp = started_ns - lag_ms * 1_000_000
        os.utime(pdf, ns=(stamp, stamp))
        return {"pdf": pdf}

    monkeypatch.setattr(cli, "render_all", render)
    assert cli.main() == expected


def test_help_describes_optional_and_required_pdf(cli, capsys):
    sys.argv.append("--help")
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 0
    output = capsys.readouterr().out
    assert "--require-pdf" in output
    assert "optional" in output.lower()
