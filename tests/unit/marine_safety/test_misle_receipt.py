"""Offline MISLE receipt validation and importer readback (#153)."""

from __future__ import annotations

import importlib.util
import json
import os
import socket
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "marine_safety" / "validate_misle_receipt.py"

CSV_TEXT = (
    "CASE_NUMBER,INCIDENT_DATE,INCIDENT_TYPE,FATALITIES,INJURIES,VESSEL_NAME\n"
    "MC1001,2015-03-04,collision,0,1,ALPHA\n"
    "MC1002,2016-07-19,grounding,1,0,BRAVO\n"
    "MC1001,2015-03-04,collision,0,1,ALPHA\n"
    ",2016-01-01,fire,0,0,\n"
    "MC1003,not-a-date,fire,0,0,CHARLIE\n"
)


@pytest.fixture(scope="module")
def receipt():
    spec = importlib.util.spec_from_file_location("validate_misle_receipt", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network use in an offline test")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture
def csv_file(tmp_path):
    path = tmp_path / "misle.csv"
    path.write_text(CSV_TEXT, encoding="utf-8")
    return path


def _run(receipt, csv_file, tmp_path, **kwargs):
    return receipt.validate_receipt(
        csv_file,
        "synthetic test extract",
        tmp_path / "out" / "misle.db",
        tmp_path / "out" / "summary.json",
        **kwargs,
    )


def test_readback_counts_ids_and_dates(receipt, csv_file, tmp_path):
    before = csv_file.read_bytes()
    summary = _run(receipt, csv_file, tmp_path)

    assert summary["status"] == "pass", summary["problems"]
    assert summary["input_rows"] == 5
    assert summary["accepted_ids"] == ["MC1001", "MC1002"]
    assert summary["stored_records"] == 2
    assert summary["importer"]["imported"] == 2
    assert summary["importer"]["duplicates"] == 1  # MC1001 repeated in the file
    assert summary["importer"]["skipped"] == 2  # blank case number, bad date
    assert summary["first_incident_date"] == "2015-03-04"
    assert summary["last_incident_date"] == "2016-07-19"
    assert summary["coverage"] == "unknown"
    assert csv_file.read_bytes() == before
    import hashlib

    assert summary["input_sha256"] == hashlib.sha256(before).hexdigest()
    on_disk = json.loads((tmp_path / "out" / "summary.json").read_text())
    assert on_disk == json.loads(json.dumps(summary))
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(tmp_path / "out" / "misle.db")) as db:
        stored = db.execute(
            "SELECT source_incident_id, incident_date FROM incidents ORDER BY 1"
        ).fetchall()
    assert stored == [("MC1001", "2015-03-04"), ("MC1002", "2016-07-19")]


def test_expected_count_sets_coverage(receipt, csv_file, tmp_path):
    assert _run(receipt, csv_file, tmp_path, expected_rows=5)["coverage"] == "complete"


def test_short_file_against_expected_count_fails(receipt, csv_file, tmp_path):
    summary = _run(receipt, csv_file, tmp_path, expected_rows=9)
    assert summary["status"] == "fail"
    assert summary["coverage"] == "incomplete"


@pytest.mark.parametrize("which", ["database", "summary"])
def test_existing_destination_is_refused_unchanged(receipt, csv_file, tmp_path, which):
    out = tmp_path / "out"
    out.mkdir()
    target = out / ("misle.db" if which == "database" else "summary.json")
    target.write_bytes(b"keep me")
    with pytest.raises(receipt.ReceiptError, match="overwrite"):
        _run(receipt, csv_file, tmp_path)
    assert target.read_bytes() == b"keep me"


@pytest.mark.parametrize(
    "name, payload",
    [
        ("misle.accdb", b"\x00\x01Standard ACE DB"),
        ("misle.xlsx", b"PK\x03\x04rest"),
        ("misle.csv", b"PK\x03\x04zip named csv"),
        ("misle.csv", b""),
    ],
)
def test_unsupported_input_creates_no_output(receipt, tmp_path, name, payload):
    path = tmp_path / name
    path.write_bytes(payload)
    with pytest.raises(receipt.ReceiptError):
        _run(receipt, path, tmp_path)
    assert not (tmp_path / "out").exists()


def test_cli_exit_codes(receipt, csv_file, tmp_path):
    out = tmp_path / "cli"
    args = ["--input", str(csv_file), "--source", "synthetic"]
    ok = receipt.main(
        args + ["--database", str(out / "a.db"), "--summary", str(out / "a.json")]
    )
    short = receipt.main(
        args
        + ["--database", str(out / "b.db"), "--summary", str(out / "b.json")]
        + ["--expected-rows", "6"]
    )
    refused = receipt.main(
        args + ["--database", str(out / "a.db"), "--summary", str(out / "c.json")]
    )
    assert (ok, short, refused) == (0, 1, 2)
    assert json.loads((out / "b.json").read_text())["status"] == "fail"


# --- Review round 2 (Codex, 22 Dec 2026) -----------------------------------

HEADER = CSV_TEXT.splitlines()[0]
ROW1 = CSV_TEXT.splitlines()[1]


def _keep_me(path):
    import sqlite3

    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE keep_me(x)")
        db.execute("INSERT INTO keep_me VALUES (42)")
    db.close()


def _kept(path):
    import sqlite3

    with sqlite3.connect(path) as db:
        rows = db.execute("SELECT x FROM keep_me").fetchall()
    db.close()
    return rows == [(42,)]


@pytest.mark.parametrize("when", ["after_check", "after_staging"])
def test_competing_database_survives(receipt, tmp_path, monkeypatch, when):
    """Point 1: another process creates the database while the run is going."""
    one_row = tmp_path / "one.csv"
    one_row.write_text(f"{HEADER}\n{ROW1}\n", encoding="utf-8")
    database = tmp_path / "out" / "misle.db"
    summary = tmp_path / "out" / "summary.json"

    if when == "after_check":
        original = receipt.check_destinations

        def wrapped(*args):
            original(*args)
            database.parent.mkdir(parents=True, exist_ok=True)
            _keep_me(database)

        monkeypatch.setattr(receipt, "check_destinations", wrapped)
    else:
        # Round 3: nothing is reserved at the destination any more; the
        # competitor appears after the private files are staged.
        original = receipt.stage_destinations

        def wrapped(*args):
            staged = original(*args)
            _keep_me(database)
            return staged

        monkeypatch.setattr(receipt, "stage_destinations", wrapped)

    with pytest.raises(receipt.ReceiptError):
        receipt.validate_receipt(one_row, "synthetic", database, summary, 1)
    assert _kept(database)
    assert not summary.exists()
    assert list(database.parent.glob("*.tmp")) == []


def test_tsv_with_comma_in_a_value_stores_the_incident(receipt, tmp_path):
    """Point 2: a comma in a TSV value must not switch the delimiter."""
    tsv = tmp_path / "misle.tsv"
    tsv.write_text(
        "CASE_NUMBER\tINCIDENT_DATE\tVESSEL_NAME\nMC1001\t2015-03-04\tALPHA, INC\n",
        encoding="utf-8",
    )
    summary = _run(receipt, tsv, tmp_path, expected_rows=1)
    assert summary["status"] == "pass", summary["problems"]
    assert summary["delimiter"] == "tab"
    assert summary["accepted_ids"] == ["MC1001"]
    assert summary["importer"]["imported"] == 1
    assert summary["importer"]["skipped"] == 0


def test_importer_reads_tsv_with_comma_in_a_value(tmp_path):
    from worldenergydata.marine_safety.importers.misle_importer import MISLEImporter

    tsv = tmp_path / "misle.tsv"
    tsv.write_text(
        "CASE_NUMBER\tINCIDENT_DATE\tVESSEL_NAME\nMC1001\t2015-03-04\tALPHA, INC\n",
        encoding="utf-8",
    )
    rows = list(MISLEImporter(tsv, session=None).read_source())
    assert rows == [
        {
            "CASE_NUMBER": "MC1001",
            "INCIDENT_DATE": "2015-03-04",
            "VESSEL_NAME": "ALPHA, INC",
        }
    ]


@pytest.mark.parametrize(
    "text",
    ["NOT MISLE\nabc\n", "ID,WHEN\nMC1,2015-01-01\n", "CASE_NUMBER,NAME\nMC1,X\n"],
)
def test_unrecognised_header_creates_no_output(receipt, tmp_path, text):
    path = tmp_path / "misle.csv"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(receipt.ReceiptError, match="header"):
        _run(receipt, path, tmp_path, expected_rows=1)
    assert not (tmp_path / "out").exists()


def test_mapping_error_fails(receipt, tmp_path, monkeypatch):
    """Point 3: an importer error is a failed receipt, not a pass."""
    from worldenergydata.marine_safety.importers.misle_importer import MISLEImporter

    one_row = tmp_path / "one.csv"
    one_row.write_text(f"{HEADER}\n{ROW1}\n", encoding="utf-8")
    monkeypatch.setattr(MISLEImporter, "map_to_model", lambda self, rec: None)
    summary = _run(receipt, one_row, tmp_path, expected_rows=1)
    assert summary["importer"]["errors"] == 1
    assert summary["status"] == "fail"
    assert any("errors" in p for p in summary["problems"])


def test_altered_insert_fails_readback(receipt, tmp_path):
    """Point 3: the file must hold the ID/date pairs the importer accepted."""
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    def tamper(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("INSERT INTO INCIDENTS"):
            swap = {"MC1001": "WRONG", "2015-03-04": "2000-01-01"}
            if isinstance(parameters, dict):
                parameters = {k: swap.get(v, v) for k, v in parameters.items()}
            elif parameters and isinstance(parameters[0], (list, tuple, dict)):
                parameters = [
                    (
                        {k: swap.get(v, v) for k, v in p.items()}
                        if isinstance(p, dict)
                        else type(p)(
                            swap.get(v, v) if isinstance(v, str) else v for v in p
                        )
                    )
                    for p in parameters
                ]
            else:
                parameters = type(parameters)(
                    swap.get(v, v) if isinstance(v, str) else v for v in parameters
                )
        return statement, parameters

    one_row = tmp_path / "one.csv"
    one_row.write_text(f"{HEADER}\n{ROW1}\n", encoding="utf-8")
    event.listen(Engine, "before_cursor_execute", tamper, retval=True)
    try:
        summary = _run(receipt, one_row, tmp_path, expected_rows=1)
    finally:
        event.remove(Engine, "before_cursor_execute", tamper)
    assert summary["accepted_ids"] == ["WRONG"]  # the hook did alter the file
    assert summary["status"] == "fail"
    assert any("readback differs" in p for p in summary["problems"])


def _vessels(db_path):
    import sqlite3

    with sqlite3.connect(db_path) as db:
        rows = db.execute("SELECT vessel_name FROM vessels ORDER BY 1").fetchall()
    db.close()
    return [r[0] for r in rows]


def test_rejected_duplicate_creates_no_vessel(receipt, tmp_path):
    """Point 4: a repeated case number is rejected before its vessel is made."""
    twice = tmp_path / "twice.csv"
    twice.write_text(f"{HEADER}\n{ROW1}\n{ROW1}\n", encoding="utf-8")
    summary = _run(receipt, twice, tmp_path, expected_rows=2)
    assert summary["status"] == "pass", summary["problems"]
    assert summary["importer"]["imported"] == 1
    assert summary["importer"]["duplicates"] == 1
    assert summary["duplicate_ids"] == ["MC1001"]
    assert _vessels(tmp_path / "out" / "misle.db") == ["ALPHA"]


def test_full_fixture_has_one_vessel_per_accepted_incident(receipt, csv_file, tmp_path):
    summary = _run(receipt, csv_file, tmp_path, expected_rows=5)
    assert summary["status"] == "pass", summary["problems"]
    # 2 accepted + 1 duplicate + 2 skipped = 5 rows; CHARLIE's row is skipped
    # at parse (bad date), before any vessel is created.
    assert _vessels(tmp_path / "out" / "misle.db") == ["ALPHA", "BRAVO"]


# --- Review round 3 (Codex, 22 Dec 2026) -----------------------------------


def _one_row(tmp_path):
    path = tmp_path / "one.csv"
    path.write_text(f"{HEADER}\n{ROW1}\n", encoding="utf-8")
    return path


def test_outputs_are_byte_exact(receipt, tmp_path):
    """Point 1: an output must hold exactly the bytes written (no CRLF on Windows)."""
    tmp_path.joinpath("out").mkdir()
    staged = receipt.PrivateFile(tmp_path / "out" / "bytes.bin")
    try:
        staged.write_bytes(b"A\nB\r\nC\n")
        staged.publish()
    finally:
        staged.discard()
    assert (tmp_path / "out" / "bytes.bin").read_bytes() == b"A\nB\r\nC\n"
    assert list((tmp_path / "out").iterdir()) == [tmp_path / "out" / "bytes.bin"]


def test_summary_file_is_byte_exact(receipt, tmp_path):
    summary = _run(receipt, _one_row(tmp_path), tmp_path, expected_rows=1)
    payload = (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode("utf-8")
    assert (tmp_path / "out" / "summary.json").read_bytes() == payload


@pytest.mark.parametrize("which", ["database", "summary"])
def test_competitor_created_just_before_publish_survives(
    receipt, tmp_path, monkeypatch, which
):
    """Point 2: another writer commits a file at the destination at the last moment."""
    database = tmp_path / "out" / "misle.db"
    summary = tmp_path / "out" / "summary.json"
    target = database if which == "database" else summary
    original = receipt.PrivateFile.publish

    def interleave(staged):
        if staged.dest == target:
            if which == "database":
                _keep_me(database)
                assert _kept(database)
            else:
                summary.write_bytes(b"keep me")
        original(staged)

    monkeypatch.setattr(receipt.PrivateFile, "publish", interleave)
    with pytest.raises(receipt.ReceiptError, match="another process"):
        receipt.validate_receipt(_one_row(tmp_path), "synthetic", database, summary, 1)
    if which == "database":
        assert _kept(database)
        assert not summary.exists()
    else:
        assert summary.read_bytes() == b"keep me"
        # The database was published, complete, before the summary was refused.
        import sqlite3
        from contextlib import closing

        with closing(sqlite3.connect(database)) as db:
            assert db.execute(
                "SELECT source_incident_id FROM incidents"
            ).fetchall() == [("MC1001",)]
    # No private staging file is left behind.
    assert sorted(p.name for p in database.parent.iterdir()) == sorted(
        {database.name} | ({summary.name} if which == "summary" else set())
    )


def test_cli_refusal_at_publish_exits_2(receipt, tmp_path, monkeypatch):
    database = tmp_path / "out" / "misle.db"
    original = receipt.PrivateFile.publish

    def interleave(staged):
        if staged.dest == database:
            _keep_me(database)
        original(staged)

    monkeypatch.setattr(receipt.PrivateFile, "publish", interleave)
    code = receipt.main(
        ["--input", str(_one_row(tmp_path)), "--source", "synthetic"]
        + ["--database", str(database), "--summary", str(tmp_path / "out" / "s.json")]
    )
    assert code == 2
    assert _kept(database)
    assert not (tmp_path / "out" / "s.json").exists()


def test_nothing_appears_at_destinations_until_complete(receipt, tmp_path, monkeypatch):
    """Point 2: no empty, writable file is exposed at a destination mid-run."""
    database = tmp_path / "out" / "misle.db"
    summary = tmp_path / "out" / "summary.json"
    from worldenergydata.marine_safety.importers.misle_importer import MISLEImporter

    seen = []
    original = MISLEImporter.import_data

    def spy(self, *args, **kwargs):
        seen.append((database.exists(), summary.exists()))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(MISLEImporter, "import_data", spy)
    receipt.validate_receipt(_one_row(tmp_path), "synthetic", database, summary, 1)
    assert seen == [(False, False)]


@pytest.mark.parametrize(
    "text",
    [
        "CASE_NUMBER,INCIDENT_DATE,CASE_NUMBER\nMC1001,2015-03-04,\n",
        "CASE_NUMBER,INCIDENT_DATE,case_number \nMC1001,2015-03-04,MC1001\n",
        "CASE_NUMBER,INCIDENT_DATE,VESSEL_NAME,VESSEL_NAME\nMC1001,2015-03-04,A,B\n",
    ],
)
def test_duplicate_heading_is_refused(receipt, tmp_path, text):
    """Point 3: a repeated mapped heading would let DictReader drop a value."""
    path = tmp_path / "misle.csv"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(receipt.ReceiptError, match="more than once"):
        _run(receipt, path, tmp_path, expected_rows=1)
    assert not (tmp_path / "out").exists()


def test_conflicting_date_aliases_fail(receipt, tmp_path):
    """Point 3: INCIDENT_DATE and DATE disagree; neither may silently win."""
    path = tmp_path / "misle.csv"
    path.write_text(
        "CASE_NUMBER,INCIDENT_DATE,DATE\nMC1001,2015-03-04,2018-03-03\n",
        encoding="utf-8",
    )
    summary = _run(receipt, path, tmp_path, expected_rows=1)
    assert summary["status"] == "fail"
    assert any("conflicting" in p for p in summary["problems"])
    assert summary["accepted_ids"] == []


def test_agreeing_aliases_pass(receipt, tmp_path):
    path = tmp_path / "misle.csv"
    path.write_text(
        "CASE_NUMBER,INCIDENT_DATE,DATE\nMC1001,2015-03-04,2015-03-04\n",
        encoding="utf-8",
    )
    summary = _run(receipt, path, tmp_path, expected_rows=1)
    assert summary["status"] == "pass", summary["problems"]
    assert summary["first_incident_date"] == "2015-03-04"


def test_unexpected_parse_failure_fails(receipt, tmp_path, monkeypatch):
    """Point 4: a cleaner crash is not a deliberate skip."""
    from worldenergydata.marine_safety.processors.data_cleaner import DataCleaner

    def crash(self, data):
        raise RuntimeError("cleaner failed")

    monkeypatch.setattr(DataCleaner, "process", crash)
    summary = _run(receipt, _one_row(tmp_path), tmp_path, expected_rows=1)
    assert summary["status"] == "fail"
    assert summary["importer"]["skipped"] == 0
    assert any("cleaner failed" in p for p in summary["problems"])


# --- Review round 4 (Codex, 22 Dec 2026) -----------------------------------


def _crlf(tmp_path, lines):
    path = tmp_path / "in.csv"
    path.write_bytes("\r\n".join(lines).encode("utf-8") + b"\r\n")
    return path


@pytest.mark.parametrize(
    "lines",
    [
        [
            'CASE_NUMBER,INCIDENT_DATE,"extra',
            'note",CASE_NUMBER',
            "MC1001,2015-03-04,x,",
        ],
        [
            'CASE_NUMBER,INCIDENT_DATE,"extra',
            'note",INCIDENT_DATE',
            "MC1001,2015-03-04,x,2018-03-03",
        ],
    ],
)
def test_repeated_heading_after_quoted_newline_is_refused(receipt, tmp_path, lines):
    """Point 4.1: the header is the full first record, not the first line."""
    from worldenergydata.marine_safety.importers.misle_importer import MISLEImporter

    path = _crlf(tmp_path, lines)
    with pytest.raises(receipt.ReceiptError, match="more than once"):
        _run(receipt, path, tmp_path, expected_rows=1)
    assert not (tmp_path / "out").exists()
    with pytest.raises(ValueError, match="more than once"):
        list(MISLEImporter(path, session=None).read_source())


@pytest.mark.parametrize(
    "lines, match",
    [
        (
            ["VESSEL_NAME,CASE_NUMBER,INCIDENT_DATE", "ALPHA, INC,MC1001,2015-03-04"],
            "4 fields",
        ),
        (["CASE_NUMBER,INCIDENT_DATE,VESSEL_NAME", "MC1001,2015-03-04"], "2 fields"),
        (
            [
                "CASE_NUMBER,INCIDENT_DATE,VESSEL_NAME",
                'MC1001,2015-03-04,"ALPHA',
                "MC1002,2016-07-19,BRAVO",
            ],
            "malformed CSV",
        ),
        (
            ["CASE_NUMBER,INCIDENT_DATE,VESSEL_NAME", 'MC1001,2015-03-04,"ALPHA"X'],
            "malformed",
        ),
    ],
)
def test_malformed_csv_is_refused(receipt, tmp_path, lines, match):
    """Point 4.2: a surplus, short or unclosed record is refused, not skipped."""
    from worldenergydata.marine_safety.importers.misle_importer import MISLEImporter

    path = _crlf(tmp_path, lines)
    with pytest.raises(receipt.ReceiptError, match=match):
        _run(receipt, path, tmp_path)
    assert not (tmp_path / "out").exists()
    with pytest.raises(ValueError, match=match):
        list(MISLEImporter(path, session=None).read_source())


def test_quoted_multiline_value_and_blank_line_still_pass(receipt, tmp_path):
    path = _crlf(
        tmp_path,
        [
            "CASE_NUMBER,INCIDENT_DATE,VESSEL_NAME",
            'MC1001,2015-03-04,"ALPHA',
            'INC"',
            "",
            "MC1002,2016-07-19,BRAVO",
            ",2016-01-01,",
        ],
    )
    summary = _run(receipt, path, tmp_path, expected_rows=3)
    assert summary["status"] == "pass", summary["problems"]
    assert summary["accepted_ids"] == ["MC1001", "MC1002"]
    assert summary["importer"]["skipped"] == 1
    assert _vessels(tmp_path / "out" / "misle.db") == ["ALPHA\r\nINC", "BRAVO"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_outputs_keep_owner_only_mode_under_umask_077(receipt, tmp_path):
    """Point 4.3: publishing must not widen the private files to 0644."""
    old = os.umask(0o077)
    try:
        _run(receipt, _one_row(tmp_path), tmp_path, expected_rows=1)
    finally:
        os.umask(old)
    for name in ("misle.db", "summary.json"):
        mode = (tmp_path / "out" / name).stat().st_mode & 0o777
        assert mode == 0o600, (name, oct(mode))


# --- Review round 5 (Codex, 22 Dec 2026) -----------------------------------


@pytest.mark.parametrize(
    "row",
    ['MC1001,2015-03-04"', 'MC1001",2015-03-04', 'MC"1001,2015-03-04'],
)
def test_bare_quote_in_unquoted_field_is_refused(receipt, tmp_path, row):
    """Point 5.1: RFC 4180 2.5 - a quote inside an unquoted field is malformed."""
    from worldenergydata.marine_safety.importers.misle_importer import MISLEImporter

    path = _crlf(tmp_path, ["CASE_NUMBER,INCIDENT_DATE", row])
    with pytest.raises(receipt.ReceiptError, match="bare quote"):
        _run(receipt, path, tmp_path, expected_rows=1)
    assert not (tmp_path / "out").exists()
    with pytest.raises(ValueError, match="bare quote"):
        list(MISLEImporter(path, session=None).read_source())


def test_valid_quoting_still_passes(receipt, tmp_path):
    """Point 5.1 controls: quoted date, doubled quotes, quoted CRLF."""
    path = _crlf(
        tmp_path,
        [
            "CASE_NUMBER,INCIDENT_DATE,VESSEL_NAME",
            'MC1001,"2015-03-04","THE ""ALPHA"""',
            'MC1002,2016-07-19,"BRAVO',
            'INC"',
        ],
    )
    summary = _run(receipt, path, tmp_path, expected_rows=2)
    assert summary["status"] == "pass", summary["problems"]
    assert summary["accepted_ids"] == ["MC1001", "MC1002"]
    assert summary["first_incident_date"] == "2015-03-04"
    assert _vessels(tmp_path / "out" / "misle.db") == ["BRAVO\r\nINC", 'THE "ALPHA"']


@pytest.mark.parametrize(
    "replacement",
    [b"x,y\r\nfoo,bar\r\n", b"CASE_NUMBER\tINCIDENT_DATE\r\nMC1002\t2016-07-19\r\n"],
)
def test_input_replaced_after_checks_fails_and_certifies_original(
    receipt, tmp_path, monkeypatch, replacement
):
    """Point 5.2: checks, hash and import all use one snapshot of the input."""
    import hashlib
    import sqlite3

    path = _crlf(tmp_path, ["CASE_NUMBER,INCIDENT_DATE", "MC1001,2015-03-04"])
    original_bytes = path.read_bytes()
    original = receipt.stage_destinations

    def swap(*args):
        path.write_bytes(replacement)
        return original(*args)

    monkeypatch.setattr(receipt, "stage_destinations", swap)
    summary = _run(receipt, path, tmp_path, expected_rows=1)
    assert summary["status"] == "fail"
    assert "input changed during validation" in summary["problems"]
    assert summary["input_sha256"] == hashlib.sha256(original_bytes).hexdigest()
    assert summary["delimiter"] == "comma"
    # What was stored is the snapshot that was checked, not the replacement.
    with sqlite3.connect(tmp_path / "out" / "misle.db") as db:
        ids = db.execute("SELECT source_incident_id FROM incidents").fetchall()
    db.close()
    assert ids == [("MC1001",)]
    assert summary["accepted_ids"] == ["MC1001"]


def test_windows_run_warns_outputs_inherit_folder_access(
    receipt, tmp_path, monkeypatch, capsys
):
    """Point 5.3: owner-only is a POSIX guarantee; Windows users are told so."""
    monkeypatch.setattr(receipt, "WINDOWS", True)
    path = _one_row(tmp_path)
    code = receipt.main(
        [
            "--input",
            str(path),
            "--source",
            "test",
            "--database",
            str(tmp_path / "out" / "misle.db"),
            "--summary",
            str(tmp_path / "out" / "summary.json"),
            "--expected-rows",
            "1",
        ]
    )
    assert code == 0
    assert "private output directory" in capsys.readouterr().err
    monkeypatch.setattr(receipt, "WINDOWS", False)
    capsys.readouterr()
    receipt.main(
        [
            "--input",
            str(path),
            "--source",
            "test",
            "--database",
            str(tmp_path / "out2" / "misle.db"),
            "--summary",
            str(tmp_path / "out2" / "summary.json"),
        ]
    )
    assert "private output directory" not in capsys.readouterr().err


# --- Review round 5 (Codex Acma, 23 Dec 2026) ------------------------------

AMBIGUOUS_HEAD = b"CASE_NUMBER\tINCIDENT_DATE\tRELATED,CASE_NUMBER,DATE\r\n"
AMBIGUOUS_ROWS = [
    b"MC1001\t2015-03-04\tprior,MC0099,2012-01-02\r\n",
    b"MC1001\t2015-03-04\tnone,,\r\n",
]


def _cli(receipt, path, out, *extra):
    return receipt.main(
        [
            "--input",
            str(path),
            "--source",
            "test",
            "--database",
            str(out / "out.db"),
            "--summary",
            str(out / "out.json"),
            "--expected-rows",
            "1",
            *extra,
        ]
    )


@pytest.mark.parametrize("row", AMBIGUOUS_ROWS)
def test_ambiguous_delimiter_is_refused_by_cli(receipt, tmp_path, row):
    """Point 6.1: comma and tab both give a case number and a date."""
    path = tmp_path / "in.tsv"
    path.write_bytes(AMBIGUOUS_HEAD + row)
    out = tmp_path / "out"
    assert _cli(receipt, path, out) == 2
    assert not out.exists() or list(out.iterdir()) == []


@pytest.mark.parametrize("row", AMBIGUOUS_ROWS)
def test_named_delimiter_certifies_the_tab_reading(receipt, tmp_path, row):
    import sqlite3

    path = tmp_path / "in.tsv"
    path.write_bytes(AMBIGUOUS_HEAD + row)
    out = tmp_path / "out"
    assert _cli(receipt, path, out, "--delimiter", "tab") == 0
    summary = json.loads((out / "out.json").read_text())
    assert summary["delimiter"] == "tab"
    assert summary["accepted_ids"] == ["MC1001"]
    assert summary["first_incident_date"] == "2015-03-04"
    with sqlite3.connect(out / "out.db") as db:
        stored = db.execute("SELECT source_incident_id FROM incidents").fetchall()
    db.close()
    assert stored == [("MC1001",)]


@pytest.mark.parametrize("row", AMBIGUOUS_ROWS)
def test_shared_reader_refuses_ambiguous_header(tmp_path, row):
    from worldenergydata.marine_safety.importers.misle_importer import MISLEImporter

    path = tmp_path / "in.tsv"
    path.write_bytes(AMBIGUOUS_HEAD + row)
    with pytest.raises(ValueError, match="ambiguous"):
        MISLEImporter.read_header(path)
    with pytest.raises(ValueError, match="ambiguous"):
        list(MISLEImporter(path, session=None).read_source())
    rows = list(MISLEImporter(path, session=None, delimiter="\t").read_source())
    assert [(r["CASE_NUMBER"], r["INCIDENT_DATE"]) for r in rows] == [
        ("MC1001", "2015-03-04")
    ]


@pytest.mark.parametrize(
    "payload",
    [
        # NUL at offset 32 + 4096 + 7 = 4135, past the old 4 KiB check.
        b"NOTE,CASE_NUMBER,INCIDENT_DATE\r\n"
        + b"a" * 4096
        + b",MC1001\x00X,2015-03-04\r\n",
        # NUL at offset 32 + 10 + 7 = 49 (refused before too).
        b"NOTE,CASE_NUMBER,INCIDENT_DATE\r\n"
        + b"a" * 10
        + b",MC1001\x00X,2015-03-04\r\n",
        # Invalid UTF-8 at offset 50 + 4200 = 4250.
        b"CASE_NUMBER,INCIDENT_DATE,NOTE\r\nMC1001,2015-03-04,"
        + b"A" * 4200
        + b"\xff\r\n",
    ],
    ids=["nul-4135", "nul-49", "utf8-4250"],
)
def test_binary_or_non_utf8_anywhere_is_refused(receipt, tmp_path, payload):
    """Point 6.2 and the r5 UTF-8 note: every block is checked, exit 2."""
    path = tmp_path / "in.csv"
    path.write_bytes(payload)
    out = tmp_path / "out"
    assert _cli(receipt, path, out) == 2
    assert not out.exists() or list(out.iterdir()) == []


def test_multibyte_character_across_snapshot_blocks_passes(receipt, tmp_path):
    """A two-byte character split across the 1 MiB copy blocks is valid UTF-8."""
    # Blank lines (skipped by the reader) pad the file so the 2-byte e-acute
    # starts at byte 2**20 - 1: 32 + 2 * 524262 + 1 + 18 = 1048575.
    head = b"CASE_NUMBER,INCIDENT_DATE,NOTE\r\n" + b"\r\n" * 524262 + b"\n"
    row = b"MC1001,2015-03-04,"
    assert len(head) + len(row) == (1 << 20) - 1
    path = tmp_path / "in.csv"
    path.write_bytes(head + row + "\u00e9".encode() + b"\r\n")
    out = tmp_path / "out"
    assert _cli(receipt, path, out) == 0


# --- Review round 7 (Codex, 23 Dec 2026) -----------------------------------


def _counts(db_path):
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(db_path)) as db:
        return db.execute(
            "SELECT count(*), count(DISTINCT trim(source_incident_id)), "
            "(SELECT count(*) FROM vessels) FROM incidents"
        ).fetchone()


@pytest.mark.parametrize("first", [" MC1001 ", "MC1001"])
def test_padded_case_id_is_one_case(receipt, tmp_path, first):
    """Point 7.1: one ID rule; padding is stripped before matching and storage."""
    path = tmp_path / "in.csv"
    path.write_text(
        "CASENUMBER,CASE_NUMBER,INCIDENT_DATE,VESSEL_NAME\n"
        f"{first},MC1001,2015-03-04,ALPHA\n"
        "MC1001,MC1001,2015-03-04,ALPHA\n",
        encoding="utf-8",
    )
    summary = _run(receipt, path, tmp_path, expected_rows=2)
    assert summary["status"] == "pass", summary["problems"]
    assert summary["accepted_ids"] == ["MC1001"]
    assert summary["duplicate_ids"] == ["MC1001"]
    stats = summary["importer"]
    assert (stats["imported"], stats["duplicates"]) == (1, 1)
    # 1 incident, 1 distinct trimmed ID, 1 vessel (r6 gave 2, 1, 2).
    assert _counts(tmp_path / "out" / "misle.db") == (1, 1, 1)


@pytest.mark.skipif(os.name == "nt", reason="Windows: see the open-file test below")
@pytest.mark.parametrize("which", ["database", "summary"])
def test_substituted_staging_file_is_refused_untouched(
    receipt, tmp_path, monkeypatch, which
):
    """Point 7.2: a staging file replaced by name is not written, published or
    deleted; writes go to the descriptor created with the file."""
    import sqlite3
    from contextlib import closing

    out = tmp_path / "out"
    monkeypatch.setattr(receipt, "BOUND_PUBLISH", False)  # named staging mode
    stage = receipt.stage_destinations
    substitutes = []

    def interleave(*args):
        db, summary = stage(*args)
        staged = db if which == "database" else summary
        substitutes.append(staged.path)
        staged.path.rename(tmp_path / "moved.tmp")
        if which == "database":
            _keep_me(staged.path)
        else:
            staged.path.write_bytes(b"keep me")
        return db, summary

    monkeypatch.setattr(receipt, "stage_destinations", interleave)
    src = tmp_path / "in.csv"
    src.write_bytes(b"CASE_NUMBER,INCIDENT_DATE\r\nMC1001,2015-03-04\r\n")
    assert _cli(receipt, src, out) == 2
    (sub,) = substitutes
    if which == "database":
        assert _kept(sub)
        assert not (out / "out.db").exists()
    else:
        assert sub.read_bytes() == b"keep me"
        with closing(sqlite3.connect(out / "out.db")) as db:
            assert db.execute(
                "SELECT source_incident_id FROM incidents"
            ).fetchall() == [("MC1001",)]
    assert not (out / "out.json").exists()
    # The moved original was written through its descriptor, never the substitute.
    assert (tmp_path / "moved.tmp").stat().st_size > 0


# --- Review round 7 (Codex Acma, 23 Dec 2026) ------------------------------

ONE_ROW = b"CASE_NUMBER,INCIDENT_DATE\r\nMC1001,2015-03-04\r\n"


@pytest.mark.parametrize("suffix", ["-journal", "-wal", "-shm"])
@pytest.mark.parametrize("spelling", ["plain", "dotdot"])
def test_summary_at_sqlite_companion_is_refused(receipt, tmp_path, suffix, spelling):
    """Point 8.1: SQLite may delete its own journal or WAL on the first read."""
    src = tmp_path / "in.csv"
    src.write_bytes(ONE_ROW)
    out = tmp_path / "out"
    out.joinpath("sub").mkdir(parents=True)
    summary = out / f"out.db{suffix}"
    if spelling == "dotdot":
        summary = out / "sub" / ".." / f"out.db{suffix}"
    code = receipt.main(
        ["--input", str(src), "--source", "test", "--database", str(out / "out.db")]
        + ["--summary", str(summary)]
    )
    assert code == 2
    assert sorted(p.name for p in out.iterdir()) == ["sub"]


@pytest.mark.parametrize("suffix", ["-journal", "-wal", "-shm"])
def test_existing_sqlite_companion_is_refused_untouched(receipt, tmp_path, suffix):
    src = tmp_path / "in.csv"
    src.write_bytes(ONE_ROW)
    out = tmp_path / "out"
    out.mkdir()
    companion = out / f"out.db{suffix}"
    companion.write_bytes(b"keep me")
    assert _cli(receipt, src, out) == 2
    assert companion.read_bytes() == b"keep me"
    assert sorted(p.name for p in out.iterdir()) == [companion.name]


def test_sqlite_companion_appearing_mid_run_blocks_the_database(
    receipt, tmp_path, monkeypatch
):
    src = tmp_path / "in.csv"
    src.write_bytes(ONE_ROW)
    out = tmp_path / "out"
    stage = receipt.stage_destinations

    def late(*args):
        staged = stage(*args)
        (out / "out.db-wal").write_bytes(b"keep me")
        return staged

    monkeypatch.setattr(receipt, "stage_destinations", late)
    assert _cli(receipt, src, out) == 2
    assert (out / "out.db-wal").read_bytes() == b"keep me"
    assert not (out / "out.db").exists()
    assert not (out / "out.json").exists()


def test_reviewer_journal_case_is_refused_before_output(receipt, tmp_path):
    """The r7 reproducer: ``--summary out.db-journal`` used to pass, then vanish."""
    src = tmp_path / "in.csv"
    src.write_bytes(ONE_ROW)
    summary = tmp_path / "out.db-journal"
    assert _cli(receipt, src, tmp_path, "--summary", str(summary)) == 2
    assert not summary.exists()
    assert not (tmp_path / "out.db").exists()


def _collide(receipt, monkeypatch, database):
    stage = receipt.stage_destinations

    def collide(*args):
        db, summary = stage(*args)
        database.write_bytes(b"other database")
        return db, summary

    monkeypatch.setattr(receipt, "stage_destinations", collide)


def test_failed_named_publish_keeps_staging_and_unlinks_nothing(
    receipt, tmp_path, monkeypatch, capsys
):
    """Point 8.2: after a refused publish nothing is removed by name, so a
    same-account process swapping the staging name cannot lose its file."""

    monkeypatch.setattr(receipt, "BOUND_PUBLISH", False)
    src = tmp_path / "in.csv"
    src.write_bytes(ONE_ROW)
    _collide(receipt, monkeypatch, tmp_path / "out.db")
    unlinked = []
    real_unlink = Path.unlink

    def spy(self, *args, **kwargs):
        unlinked.append(self)
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", spy)
    assert _cli(receipt, src, tmp_path) == 2
    assert (tmp_path / "out.db").read_bytes() == b"other database"
    assert [p for p in unlinked if p.parent.name.endswith(".tmp")] == []
    (staged,) = tmp_path.glob(".out.db.*.tmp/out.db")
    assert staged.stat().st_size > 0  # the complete image, kept for inspection
    assert str(staged.parent) in capsys.readouterr().err


@pytest.mark.skipif(not hasattr(os, "O_TMPFILE"), reason="Linux O_TMPFILE")
def test_bound_publish_has_no_staging_name(receipt, tmp_path, monkeypatch):
    """Point 8.2: on Linux the descriptor itself is linked; there is no name
    to swap before publish or to remove afterwards, on success or refusal."""
    if not receipt.BOUND_PUBLISH:
        pytest.skip("no /proc/self/fd")
    src = tmp_path / "in.csv"
    src.write_bytes(ONE_ROW)
    names = []
    real = receipt.PrivateFile.publish

    def spy(self):
        assert self.path is None and self.folder is None
        names.append(sorted(p.name for p in self.dest.parent.iterdir()))
        real(self)

    monkeypatch.setattr(receipt.PrivateFile, "publish", spy)
    out = tmp_path / "out"
    assert _cli(receipt, src, out) == 0
    assert names == [[], ["out.db"]]
    assert sorted(p.name for p in out.iterdir()) == ["out.db", "out.json"]
    assert oct(os.stat(out / "out.db").st_mode & 0o777) == oct(0o600 & ~_umask())

    refused = tmp_path / "refused"
    refused.mkdir()
    _collide(receipt, monkeypatch, refused / "out.db")
    assert _cli(receipt, src, refused) == 2
    assert (refused / "out.db").read_bytes() == b"other database"
    assert sorted(p.name for p in refused.iterdir()) == ["out.db"]


def _umask():
    mask = os.umask(0)
    os.umask(mask)
    return mask


@pytest.mark.skipif(os.name != "nt", reason="Windows sharing rules")
def test_windows_open_staging_file_cannot_be_renamed(receipt, tmp_path, monkeypatch):
    """While the descriptor is open, Windows refuses to move the staging file
    (no delete sharing, WinError 32); the remaining window is after close."""
    monkeypatch.setattr(receipt, "BOUND_PUBLISH", False)
    staged = receipt.PrivateFile(tmp_path / "out.db")
    try:
        with pytest.raises(PermissionError):
            staged.path.rename(tmp_path / "moved")
    finally:
        staged.discard()
