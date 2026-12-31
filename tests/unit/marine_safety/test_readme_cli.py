"""Every ``marine-safety`` example in the module README parses against the Click CLI.

The README of ``worldenergydata.marine_safety`` documented options the CLI does not
have (``--start-year`` on the importers, ``export excel``, ``db seed --sample-size``),
found by the README check of #2445. These tests parse each example with Click's own
argument parser, without running the command, so a renamed or removed command or
option fails here. A path that does not exist on the test host is accepted: the
examples name files the reader downloads.
"""

from __future__ import annotations

import re
import shlex
import sqlite3
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

import worldenergydata.marine_safety as marine_safety
from worldenergydata.marine_safety.cli import cli

README = Path(marine_safety.__file__).with_name("README.md")
PROGRAM = "marine-safety"


def readme_examples(text: str) -> list[str]:
    """Return each ``marine-safety`` command line inside a fenced bash block."""
    lines: list[str] = []
    for block in re.findall(r"```bash\n(.*?)```", text, re.S):
        for line in block.splitlines():
            line = line.strip()
            if line == PROGRAM or line.startswith(PROGRAM + " "):
                lines.append(line)
    return lines


def parse_example(line: str) -> None:
    """Resolve the command path and parse its options; raise ``click.UsageError``."""
    args = shlex.split(line, comments=True)[1:]
    command: click.Command = cli
    path = [PROGRAM]
    while isinstance(command, click.Group) and args and not args[0].startswith("-"):
        sub = command.get_command(click.Context(command), args[0])
        if sub is None:
            raise click.UsageError(f"no command {' '.join(path)} {args[0]}")
        path.append(args.pop(0))
        command = sub
    # A missing download must not stop Click before it validates later options.
    with pytest.MonkeyPatch.context() as patch:
        for param in command.params:
            if isinstance(param.type, click.Path):
                patch.setattr(param.type, "exists", False)
        try:
            command.make_context(" ".join(path), args)
        except click.exceptions.Exit:
            pass


TEXT = README.read_text(encoding="utf-8")
EXAMPLES = readme_examples(TEXT)


def test_readme_has_examples() -> None:
    assert len(EXAMPLES) >= 20


@pytest.mark.parametrize("line", EXAMPLES)
def test_readme_example_parses(line: str) -> None:
    parse_example(line)


@pytest.mark.parametrize(
    "line",
    [
        "marine-safety import ntsb --start-year 2018 data.csv",
        "marine-safety export excel --output report.xlsx",
        "marine-safety db seed --sample-size 500",
        "marine-safety import nothing",
    ],
)
def test_parser_refuses_wrong_examples(line: str) -> None:
    """The check fails on the kinds of error the old README held."""
    with pytest.raises(click.UsageError):
        parse_example(line)


def test_missing_example_files_do_not_hide_other_errors() -> None:
    with pytest.raises(click.MissingParameter) as missing:
        parse_example("marine-safety import maib --vessels-file missing.csv")
    assert missing.value.param.name == "occurrences_file"
    with pytest.raises(click.BadParameter) as invalid:
        parse_example(
            "marine-safety import maib --occurrences-file missing.csv --preview nan"
        )
    assert invalid.value.param.name == "preview"


def test_readme_preview_runs(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    previews = [line for line in EXAMPLES if "--preview" in line]
    assert all(shlex.split(line)[2] in {"ntsb", "imo", "atsb"} for line in previews)
    line = next(
        line for line in previews if line.startswith("marine-safety import ntsb ")
    )
    Path("ntsb_export.csv").write_text("NTSB_ID,EVENT_DATE\nMAR001,2023-01-01\n")
    result = CliRunner().invoke(cli, shlex.split(line)[1:])
    assert result.exit_code == 0, result.output
    assert "MAR001" in result.output


def test_emsa_is_information_only(tmp_path) -> None:
    export = tmp_path / "emcip.csv"
    export.touch()
    result = CliRunner().invoke(cli, ["import", "emsa", str(export)])
    assert "Access Required" in result.output
    assert "`import emsa` is informational" in TEXT
    assert "| `import emsa` |" not in TEXT
    assert "Importer's own rule" not in TEXT


def test_seed_example_preserves_existing_incidents_on_bad_input(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    db = ["--db-url", "sqlite:///test.db"]
    assert runner.invoke(cli, ["db", "init", *db]).exit_code == 0
    Path("seed_csv").mkdir()
    csv = Path("seed_csv/maib.csv")
    csv.write_text("incident_id,date,fatalities\nA,2023-01-01,0\n")
    line = next(line for line in EXAMPLES if line.startswith("marine-safety db seed"))
    args = shlex.split(line)[1:] + db
    assert runner.invoke(cli, args, input="y\n").exit_code == 0
    csv.write_text("incident_id,date,fatalities\nB,2023-01-02,unknown\n")
    result = runner.invoke(cli, args, input="y\n")
    assert result.exit_code == 1 and "unknown" in result.output
    with sqlite3.connect("test.db") as conn:
        rows = conn.execute("SELECT source_incident_id FROM incidents").fetchall()
    assert rows == [("A",)]
    assert "--clear-existing" not in args
    assert "`--clear-existing`" in TEXT


def test_readme_identifies_query_samples_and_labels() -> None:
    from worldenergydata.marine_safety import _cross_database_data
    from worldenergydata.marine_safety.api import IncidentsQuery

    assert Path(_cross_database_data.__file__).name in TEXT
    fixture = (
        Path(__file__).parents[2] / "fixtures/marine_safety/maib_occurrences_sample.csv"
    )
    for config in ({}, {"maib": {"occurrences_file": fixture}}):
        frame = IncidentsQuery(importer_config=config, allow_synthetic=True).query()
        assert f'`"{frame.attrs["data_kind"]}"`' in TEXT
    assert "refuse_synthetic" in TEXT


def test_readme_storage_and_manager(tmp_path, monkeypatch) -> None:
    from worldenergydata.marine_safety.config import StorageConfig
    from worldenergydata.marine_safety.database.db_manager import DatabaseManager

    for field in ("BASE_PATH", "DOCUMENTS_PATH"):
        monkeypatch.setenv(f"MARINE_SAFETY_STORAGE_{field}", str(tmp_path / field))
    storage = StorageConfig()
    assert storage.base_path == tmp_path / "BASE_PATH"
    assert storage.documents_path == tmp_path / "DOCUMENTS_PATH"
    assert storage.base_path.is_dir() and storage.documents_path.is_dir()
    assert "`StorageConfig` creates" in TEXT
    assert f"`{DatabaseManager.__name__}`" in TEXT
    assert "`DBManager`" not in TEXT


def test_atsb_example_omits_ignored_pdf_option() -> None:
    for line in EXAMPLES:
        if line.startswith("marine-safety scrape atsb"):
            assert "--include-pdfs" not in shlex.split(line)
