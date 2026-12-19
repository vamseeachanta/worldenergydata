"""lease_history on original BOEM bytes (#1927).

The fixtures under tests/fixtures/bsee/boem_raw are byte spans cut from the
public BOEM archives retrieved 14 Nov 2026 (see provenance.json there). The
expected values below were read by hand from those fixture records.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import socket
import zipfile
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from worldenergydata.bsee.boem_lease_history import (
    MEMBER_COLUMNS,
    BoemLeaseSource,
    current_owners,
    lease_history,
    normalize_lease_number,
    parse_date,
    parse_percent,
    read_member,
)
from worldenergydata.bsee.boem_lease_history_mcp import (
    MCP_INPUT_SCHEMA,
    McpInputError,
    mcp_tool,
)

ROOT = Path(__file__).resolve().parents[4]
FIXTURES = ROOT / "tests/fixtures/bsee/boem_raw"
LAYOUT = ROOT / "data/modules/bsee/boem_lease_history_layout.json"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("lease history tests must remain offline")

    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket, "create_connection", denied)


@pytest.fixture(scope="module")
def source() -> BoemLeaseSource:
    return BoemLeaseSource(FIXTURES)


def _owners(history: pd.DataFrame, lease: str) -> list[tuple]:
    rows = history[(history.lease_number == lease) & (history.event == "owner")]
    return [
        (r.assignee, r.company_number, r.share_pct, r.effective_date, r.approval_date)
        for r in rows.itertuples()
    ]


def test_member_columns_match_layout_descriptor():
    headers = {
        m["name"]: m["header"] for m in json.loads(LAYOUT.read_text())["members"]
    }
    for member, columns in MEMBER_COLUMNS.items():
        expected = ",".join(f'"{c}"' for c in columns) + "\r\n"
        assert headers[member] == expected, member


def test_mc_252_returns_every_lease_held_on_the_block(source):
    history = lease_history("MC", 252, source=source)
    assert sorted(history.lease_number.unique()) == [
        "G08487",
        "G18207",
        "G32306",
        "G35491",
    ]
    assert set(history.area_code) == {"MC"}
    assert set(history.block_number) == {252}


def test_mc_252_owners_over_time(source):
    history = lease_history("MC", 252, source=source)
    june_1986 = date(1986, 6, 1)
    assert _owners(history, "G08487") == [
        ("Amoco Production Company", "00114", 33.33334, june_1986, june_1986),
        ("Conoco Inc.", "00001", 33.33333, june_1986, june_1986),
        ("Exxon Corporation", "00276", 33.33333, june_1986, june_1986),
    ]
    july_1997 = date(1997, 7, 1)
    assert _owners(history, "G18207") == [
        ("Texaco Exploration and Production Inc.", "00771", 50.0, july_1997, july_1997),
        ("Chevron U.S.A. Inc.", "00078", 50.0, july_1997, july_1997),
    ]
    june_2008 = date(2008, 6, 1)
    assert _owners(history, "G32306") == [
        ("BP Exploration & Production Inc.", "02481", 100.0, june_2008, june_2008)
    ]
    # "SEE LEASE FILE" with no companies member: number kept, name unknown,
    # 1/1/1900 approval placeholder returned as missing.
    g35491 = _owners(history, "G35491")
    assert [(o[1], o[3], o[4]) for o in g35491] == [
        ("03238", date(2014, 2, 21), None),
        ("02058", date(2014, 2, 21), None),
    ]
    assert all(o[0] is None and pd.isna(o[2]) for o in g35491)


def _one(history: pd.DataFrame, lease: str, event: str):
    rows = history[(history.lease_number == lease) & (history.event == event)]
    assert len(rows) == 1, (lease, event)
    return rows.iloc[0]


def test_mc_252_sale_status_and_field(source):
    history = lease_history("MC", 252, source=source)
    issued = _one(history, "G32306", "lease_effective")
    assert issued.sale_number == "206"
    assert issued.sale_date == date(2008, 3, 19)
    assert issued.end_date == date(2018, 5, 31)
    assert _one(history, "G35491", "terminated").event_date == date(2024, 3, 18)
    assert _one(history, "G08487", "expired").event_date == date(1996, 5, 31)
    g35491 = history[history.lease_number == "G35491"]
    assert set(g35491.field_name_code) == {"MC252"}
    assert set(g35491.field_nickname) == {"Neidermeyer"}
    # No DeepQual record exists for G08487.
    assert history[history.lease_number == "G08487"].field_name_code.isna().all()


def test_wr_53_returns_g28148_with_current_owners(source):
    history = lease_history("WR", 53, source=source)
    assert set(history.lease_number) == {"G28148"}
    assert _owners(history, "G28148")[0] == (
        "Hunt Oil Company",
        "00064",
        100.0,
        date(2006, 5, 1),
        date(2006, 5, 1),
    )
    current = current_owners(history)
    assert len(current) == 7
    by_aliquot = current.groupby("aliquot").share_pct.sum().round(3).to_dict()
    assert by_aliquot == {"A": 100.0, "B": 100.0}
    shenhai = current[current.assignee == "ShenHai, LLC"]
    assert sorted(shenhai.share_pct) == [49.0, 86.592]
    assert set(current.effective_date) == {date(2021, 8, 1)}
    assert set(current.approval_date) == {date(2021, 10, 5)}
    status = history[history.event == "status"].iloc[0]
    assert status.status == "UNIT" and status.event_date is None
    assert history.iloc[-1].event == "status"  # undated rows sort last


def test_lease_number_query_and_normalisation(source):
    for spelling in ("G28148", "OCS-G 28148", "28148", "g28148"):
        assert normalize_lease_number(spelling) == "G28148"
    by_lease = lease_history("OCS-G28148", source=source)
    by_block = lease_history("WR", "53", source=source)
    pd.testing.assert_frame_equal(by_lease, by_block)


def test_segregation_and_operator_designation(source):
    history = lease_history("G37022", source=source)
    assert list(history.event) == ["operator_designation", "segregation"]
    operator, segregation = history.itertuples()
    assert operator.event_date == date(2019, 10, 24)
    assert operator.assignee == "Murphy Exploration & Production Company - USA"
    assert segregation.event_date == date(2021, 9, 22)
    assert "segregated lease" in segregation.detail
    # The source remark names no other lease number.
    assert segregation.related_leases is None


def test_every_row_names_its_raw_record(source):
    history = pd.concat(
        [
            lease_history("MC", 252, source=source),
            lease_history("WR", 53, source=source),
            lease_history("G37022", source=source),
        ]
    )
    assert history.source_file.notna().all()
    for row in history.itertuples():
        records = source.rows(row.source_file)
        record = records[row.source_record - 1]
        assert record.ordinal == row.source_record
        assert record.values["LEASE_NUMBER"].strip() == row.lease_number
        assert len(row.source_sha256) == 64


def test_history_is_in_date_order(source):
    history = lease_history("MC", 252, source=source)
    dated = history.event_date.dropna().tolist()
    assert dated == sorted(dated)


def test_unknown_block_and_lease(source):
    with pytest.raises(LookupError):
        lease_history("MC", 9999, source=source)
    with pytest.raises(LookupError):
        lease_history("G99999", source=source)


def test_reads_archives_as_well_as_extracted_members(tmp_path):
    for archive in ("LeaseOwnerRawData", "SerialRegRawData", "LABRawData"):
        with zipfile.ZipFile(tmp_path / f"{archive}.zip", "w") as bundle:
            if archive == "SerialRegRawData":
                bundle.writestr("SerialRegRawData/", "")
            for path in sorted((FIXTURES / archive).glob("*.txt")):
                prefix = "SerialRegRawData/" if archive == "SerialRegRawData" else ""
                bundle.writestr(prefix + path.name, path.read_bytes())
    shutil.copytree(FIXTURES / "DeepQualRawData", tmp_path / "DeepQualRawData")
    zipped = lease_history("MC", 252, source=tmp_path)
    extracted = lease_history("MC", 252, source=FIXTURES)
    pd.testing.assert_frame_equal(zipped, extracted)


def _write(path: Path, member: str, rows: list[str]) -> None:
    header = ",".join(f'"{c}"' for c in MEMBER_COLUMNS[member])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(("\r\n".join([header, *rows]) + "\r\n").encode("cp1252"))


def test_owner_remarks_groups_and_company_names(tmp_path):
    """Synthetic members exercise joins the committed fixtures cannot."""
    shutil.copytree(FIXTURES, tmp_path, dirs_exist_ok=True)
    serial = tmp_path / "SerialRegRawData"
    _write(
        serial / "mv_serreg_companies.txt",
        "SerialRegRawData/mv_serreg_companies.txt",
        [
            '"03238",4/30/2012,"Old Name LLC"',
            '"03238",1/1/2013,"Murphy Exploration & Production Company - USA"',
            '"00078",4/21/1977,"Chevron U.S.A. Inc."',
            '"00540",12/21/1978,"Company 540"',
            '"00510",10/25/1978,"Company 510"',
        ],
    )
    _write(
        serial / "mv_serreg_lease_owner_remarks.txt",
        "SerialRegRawData/mv_serreg_lease_owner_remarks.txt",
        ['"1",3/1/2015,"03238",4/1/2015,"G35491",4/30/2012,"62.5","All of Block 252",'],
    )
    history = lease_history("G35491", source=tmp_path)
    remark_owner = history[
        history.source_file == "SerialRegRawData/mv_serreg_lease_owner_remarks.txt"
    ].iloc[0]
    assert remark_owner.assignee == "Murphy Exploration & Production Company - USA"
    assert remark_owner.share_pct == 62.5
    assert remark_owner.joined_records == "SerialRegRawData/mv_serreg_companies.txt:2"
    see_file = history[
        history.source_file == "SerialRegRawData/mv_serreg_lease_owners.txt"
    ]
    assert see_file.iloc[0].assignee == "Murphy Exploration & Production Company - USA"

    # G02941 group 95378 joins three company shares (original fixture bytes).
    group_rows = lease_history("G02941", source=tmp_path)
    assert sorted(group_rows.share_pct) == [33.33333, 33.33333, 33.33334]
    assert set(group_rows.effective_date) == {date(1984, 1, 1)}
    assert set(group_rows.approval_date) == {date(1984, 7, 12)}
    assert set(group_rows.source_file) == {
        "SerialRegRawData/mv_serreg_lease_owner_groups.txt"
    }
    assert "Chevron U.S.A. Inc." in set(group_rows.assignee)
    assert all(
        "mv_serreg_lease_owner_assigns.txt:" in ref for ref in group_rows.joined_records
    )


def test_segregation_remark_naming_new_lease(tmp_path):
    shutil.copytree(FIXTURES, tmp_path, dirs_exist_ok=True)
    _write(
        tmp_path / "SerialRegRawData/mv_serreg_remarks.txt",
        "SerialRegRawData/mv_serreg_remarks.txt",
        [
            '"G11111","1",2/3/2004,"Segregated into OCS-G 22222 and G33333 by assignment."'
        ],
    )
    row = lease_history("G11111", source=tmp_path).iloc[0]
    assert row.event == "segregation"
    assert row.related_leases == "G22222, G33333"


def test_read_member_rejects_changed_layouts():
    member = "SerialRegRawData/mv_serreg_remarks.txt"
    good = (
        b'"LEASE_NUMBER","RMK_ORDR","REMARK_DATE","REMARK"\r\n"G1","1",1/2/2000,"x"\r\n'
    )
    assert [r.values["REMARK"] for r in read_member(member, good)] == ["x"]
    with pytest.raises(ValueError, match="header changed"):
        list(read_member(member, good.replace(b"RMK_ORDR", b"ORDER")))
    with pytest.raises(ValueError, match="fields"):
        list(read_member(member, good.replace(b',"x"', b"")))
    with pytest.raises(UnicodeDecodeError):
        list(read_member(member, good.replace(b"x", b"\x81")))


def test_parsers():
    assert parse_date("5/20/2016 9:48:22 AM") == date(2016, 5, 20)
    assert parse_date("1/1/1900") is None
    assert parse_date("") is None
    with pytest.raises(ValueError):
        parse_date("2016-05-20")
    assert parse_percent("  33.33334 %") == 33.33334
    assert parse_percent("20") == 20.0
    assert parse_percent("") is None
    with pytest.raises(ValueError):
        parse_percent("120")


# -- MCP tool bsee_lease_history (#2379) -------------------------------------
MCP_FIXTURE = ROOT / "tests/fixtures/mcp/bsee_lease_history.json"
MCP_FIXTURE_INPUT = {"area": "WR", "block": 53}
SNAPSHOT_SCRIPT = ROOT / "scripts/mcp/build_bsee_lease_history_snapshot.py"


def _function_rows(history: pd.DataFrame) -> list[dict]:
    """lease_history rows as JSON values, independent of the tool's converter."""
    rows = json.loads(history.to_json(orient="records", date_format="iso"))
    for row in rows:
        for column in (
            "event_date",
            "effective_date",
            "approval_date",
            "end_date",
            "sale_date",
        ):
            if row[column]:
                row[column] = row[column][:10]
    return rows


def test_mcp_tool_returns_lease_history_rows_for_one_lease(source):
    result = mcp_tool({"lease": "OCS-G 28148"}, source=source)
    assert result["query"] == {"lease": "G28148"}
    assert result["rows"] == _function_rows(lease_history("G28148", source=source))
    assert result["row_count"] == len(result["rows"]) > 0
    assert result["leases"] == ["G28148"]


def test_mcp_tool_returns_lease_history_rows_for_one_block(source):
    result = mcp_tool({"area": "mc", "block": 252}, source=source)
    assert result["query"] == {"area": "MC", "block": 252}
    assert result["rows"] == _function_rows(lease_history("MC", 252, source=source))
    assert result["leases"] == ["G08487", "G18207", "G32306", "G35491"]
    assert result["rows"][-1]["event_date"] is None  # current-status rows last


def test_mcp_tool_source_and_version(source):
    result = mcp_tool({"area": "WR", "block": 53}, source=source)
    assert result["version"] == {
        "tool": "1.0.0",
        "function": "worldenergydata.bsee.boem_lease_history.lease_history",
        "function_version": "1.0.0",
    }
    block = result["source"]
    assert block["licence"] == "US Government work, public domain"
    provenance = json.loads((FIXTURES / "provenance.json").read_text())["members"]
    assert [f["member"] for f in block["files"]] == [
        m for m in MEMBER_COLUMNS if m in provenance
    ]
    for entry in block["files"]:
        info = provenance[entry["member"]]
        assert entry["archive_url"] == info["source_url"]
        assert entry["retrieved_utc"] == info["retrieved_utc"]
        assert entry["sha256"] == info["fixture_sha256"]
        assert entry["upstream_member_sha256"] == info["member_sha256"]
    assert block["missing_members"] == source.missing_members()


def test_mcp_tool_without_retrieval_metadata_says_so(tmp_path):
    for member in ("LABRawData/mv_lease_area_block.txt",):
        (tmp_path / member).parent.mkdir(parents=True)
        shutil.copy(FIXTURES / member, tmp_path / member)
    result = mcp_tool({"area": "WR", "block": 53}, source=tmp_path)
    (entry,) = result["source"]["files"]
    assert entry["retrieved_utc"] is None and entry["retrieval_date"] is None
    assert "No retrieval date is recorded" in entry["retrieval_note"]
    assert str(tmp_path) not in json.dumps(result)


def test_mcp_tool_refuses_unknown_block_and_lease(source):
    with pytest.raises(McpInputError, match="no lease found on MC 9999") as error:
        mcp_tool({"area": "MC", "block": 9999}, source=source)
    assert error.value.field == "block"
    with pytest.raises(McpInputError, match="no record of lease G99999") as error:
        mcp_tool({"lease": "G99999"}, source=source)
    assert error.value.field == "lease"


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"area": "MC", "block": 0}, "block"),
        ({"area": "MC", "block": 100000}, "block"),
        ({"area": "MC", "block": -1}, "block"),
        ({"area": "MC", "block": "252"}, "block"),
        ({"area": "MC", "block": 252.0}, "block"),
        ({"area": "MC", "block": True}, "block"),
        ({"area": "MC"}, "block"),
        ({"block": 252}, "area"),
        ({"area": "MCX", "block": 252}, "area"),
        ({"area": "M1", "block": 252}, "area"),
        ({"lease": "not a lease"}, "lease"),
        ({"lease": ""}, "lease"),
        ({"lease": 28148}, "lease"),
        ({"lease": "G28148", "area": "WR", "block": 53}, "lease"),
        ({}, "lease"),
        ({"lease": "G28148", "as_of": "2021-13-01"}, "as_of"),
        ({"lease": "G28148", "as_of": "1899-12-31"}, "as_of"),
        ({"lease": "G28148", "as_of": "2100-01-01"}, "as_of"),
        ({"lease": "G28148", "as_of": "20210101"}, "as_of"),
        ({"lease": "G28148", "units": "m"}, "units"),
        ([], "payload"),
    ],
)
def test_mcp_tool_refuses_bad_input_naming_the_field(source, payload, field):
    with pytest.raises(McpInputError) as error:
        mcp_tool(payload, source=source)
    assert error.value.field == field
    assert str(error.value).startswith(f"{field}: ")


def test_mcp_input_schema_documents_every_field():
    for name, spec in MCP_INPUT_SCHEMA["properties"].items():
        assert spec["description"], name
    block = MCP_INPUT_SCHEMA["properties"]["block"]
    assert (block["type"], block["minimum"], block["maximum"]) == ("integer", 1, 99999)
    assert MCP_INPUT_SCHEMA["additionalProperties"] is False


def test_mcp_tool_as_of_keeps_history_up_to_that_date(source):
    full = mcp_tool({"lease": "G28148"}, source=source)["rows"]
    result = mcp_tool({"lease": "G28148", "as_of": "2015-01-01"}, source=source)
    assert result["rows"] == [
        r for r in full if r["event_date"] and r["event_date"] <= "2015-01-01"
    ]
    assert 0 < result["row_count"] < len(full)


def test_mcp_tool_is_deterministic():
    first = mcp_tool(MCP_FIXTURE_INPUT, source=BoemLeaseSource(FIXTURES))
    second = mcp_tool(dict(MCP_FIXTURE_INPUT), source=FIXTURES)
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def _fixture_case() -> dict:
    return {
        "tool": "bsee_lease_history",
        "input": MCP_FIXTURE_INPUT,
        "expected_output": mcp_tool(MCP_FIXTURE_INPUT, source=FIXTURES),
    }


def test_mcp_fixture_matches_tool():
    """The website parity case. Regenerate from the function, never by hand:
    uv run python -c "import json; from worldenergydata.bsee.boem_lease_history_mcp
    import mcp_tool; i={'area': 'WR', 'block': 53}; print(json.dumps({'tool':
    'bsee_lease_history', 'input': i, 'expected_output': mcp_tool(i,
    source='tests/fixtures/bsee/boem_raw')}, indent=2))" \\
        > tests/fixtures/mcp/bsee_lease_history.json
    """
    assert json.loads(MCP_FIXTURE.read_text()) == _fixture_case()


def _load_snapshot_script():
    spec = importlib.util.spec_from_file_location("build_snapshot", SNAPSHOT_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_snapshot_script_writes_csv_and_sidecar(tmp_path, capsys):
    out = tmp_path / "snapshot"
    script = _load_snapshot_script()
    assert script.main(["--source", str(FIXTURES), "--output", str(out)]) == 0
    sidecar = json.loads((out / "bsee_lease_history.json").read_text())
    assert sidecar["source"]["licence"] == "US Government work, public domain"
    for name, info in sidecar["outputs"].items():
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == info["sha256"]
    assert sidecar["source"] == mcp_tool(MCP_FIXTURE_INPUT, source=FIXTURES)["source"]
    blocks = pd.read_csv(out / "bsee_lease_history_blocks.csv", dtype=str)
    assert {"WR", "MC"} <= set(blocks.area_code)

    # Same rows from the snapshot as from the raw files.
    for payload in (
        {"area": "MC", "block": 252},
        {"lease": "G28148"},
        {"lease": "G37022"},
        {"lease": "G28148", "as_of": "2015-01-01"},
    ):
        from_snapshot = mcp_tool(payload, source=out)
        assert set(from_snapshot["source"].pop("snapshot")) == set(sidecar["outputs"])
        assert from_snapshot == mcp_tool(payload, source=FIXTURES), payload
    with pytest.raises(McpInputError) as error:
        mcp_tool({"area": "MC", "block": 9999}, source=out)
    assert error.value.field == "block"

    # Deterministic: a second build gives identical bytes.
    again = tmp_path / "again"
    script.main(["--source", str(FIXTURES), "--output", str(again)])
    for name in sidecar["outputs"]:
        assert (again / name).read_bytes() == (out / name).read_bytes()


@pytest.mark.parametrize(
    "spelling",
    [
        "G28148",
        "g28148",
        "28148",
        "G 28148",
        "OCS-G 28148",
        "OCS-G28148",
        "OCS G28148",
        "OCSG28148",
        "G-28148",
        "OCS-G-28148",
    ],
)
def test_mcp_lease_pattern_accepts_only_what_normalize_accepts(spelling):
    import re

    from worldenergydata.bsee.boem_lease_history import normalize_lease_number

    schema_ok = bool(
        re.match(MCP_INPUT_SCHEMA["properties"]["lease"]["pattern"], spelling)
    )
    try:
        normalize_lease_number(spelling)
        normalize_ok = True
    except ValueError:
        normalize_ok = False
    assert schema_ok == normalize_ok, spelling
