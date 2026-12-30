"""BSEE investigation report index: link parsing, matching and outputs.

The hand-checked sample is real public report URLs from
``examples/bsee/hse_defence_layers/data/report_manifest.csv``; each expected date and
block was read by eye from the file name. Incidents and listings are synthetic.
No network is used.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from worldenergydata.hse import report_index as ri

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "examples/bsee/hse_defence_layers/data/report_manifest.csv"
B = "https://www.bsee.gov/sites/bsee.gov/files/"

# (url, incident date, area block, lease)
HAND_CHECKED = [
    (
        B + "2025-03/GC%20584%2025-Dec-2024%20signed%202010%20redacted.pdf",
        "2024-12-25",
        "GC 584",
        "",
    ),
    (B + "2025-07/VK%20989%20A%20Talos%2002-Dec-2024.pdf", "2024-12-02", "VK 989", ""),
    (B + "dc4-murphy-30apr2018.pdf", "2018-04-30", "DC 4", ""),
    (B + "reports/safety/hi-a582-chevron-16-mar-2015.pdf", "2015-03-16", "HI 582", ""),
    (
        B + "2024-07/18%20Jan%202024_GC%20478_Murphy_%20EV2010R.pdf",
        "2024-01-18",
        "GC 478",
        "",
    ),
    (B + "mc807b-shell-offshore-27-aug-2021.pdf", "2021-08-27", "MC 807", ""),
    (B + "2023-08/GB-216_Tranocean_21-APR-2023.pdf", "2023-04-21", "GB 216", ""),
    (B + "mc-724-13sep19.pdf", "2019-09-13", "MC 724", ""),
    (B + "anadarko-eb-602-23-jan-2022.pdf", "2022-01-23", "EB 602", ""),
    (B + "2023-12/VK%20900%20Cox%20%2022-JUL-23.pdf", "2023-07-22", "VK 900", ""),
    (B + "mc-503-llog-exploration-31-oct-2020.pdf", "2020-10-31", "MC 503", ""),
    (B + "st-28-energy-xxi-oct-11-2017.pdf", "2017-10-11", "ST 28", ""),
    (B + "2024-01/MC%20941-A%20Equinor%2019-June-2023.pdf", "2023-06-19", "MC 941", ""),
    (
        B + "2024-12/20-July-2024_SS%20224D_Talos%20EV2010R.pdf",
        "2024-07-20",
        "SS 224",
        "",
    ),
    (B + "2025-03/10-Nov-2024_GC432_Murphy%20EV2010R.pdf", "2024-11-10", "GC 432", ""),
    (B + "sm58-byron-energy-09112019.pdf", "2019-09-11", "SM 58", ""),
    (B + "gc-518-anadarko-nov-13-21.pdf", "2021-11-13", "GC 518", ""),
    (B + "santizied-2010-for-ei-333-dated-052419.pdf", "2019-05-24", "EI 333", ""),
    (B + "2026-10/OCSA0483%20CVOW%205-31-2024_0.pdf", "2024-05-31", "", "A00483"),
    (B + "g01083-energy-xxi-03-march-2019.pdf", "2019-03-03", "", "G01083"),
    (B + "31-may-ei-338arenacranesantitized.pdf", "", "EI 338", ""),  # no year stated
]


@pytest.mark.parametrize("url,date,block,lease", HAND_CHECKED)
def test_hand_checked_links(url, date, block, lease):
    row = ri.parse_link(url, "", source_id=ri.DISTRICT_SOURCE)
    assert (row.incident_date, row.area_block, row.lease) == (date, block, lease)
    assert row.report_kind == "district"
    assert row.date_basis == ("url" if date else "")


def test_manifest_agreement_floor():
    """File-name date and block agree with the hand-entered listing values for >= 96 %.

    On 2026-12-19, 410 of the 426 dated rows agree; the rest are disagreements between
    file name and listing (for example a block written 940 in one and 94 in the other).
    """
    rows = [r for r in csv.DictReader(MANIFEST.open(encoding="utf-8")) if r["occurred"]]
    agree = 0
    for r in rows:
        p = ri.parse_link(r["url"], "", source_id=ri.DISTRICT_SOURCE)
        agree += p.incident_date == r[
            "occurred"
        ] and p.area_block == ri.normalise_area_block(r["block"])
    assert len(rows) >= 400
    assert agree / len(rows) >= 0.96


def test_panel_slug_and_link_text():
    url = (
        "https://www.bsee.gov/panel-investigation/"
        "investigation-of-october-11-2017-flowline-jumper-failure-lease-ocs-g-24055"
    )
    row = ri.parse_link(url, "", source_id=ri.PANEL_SOURCE)
    assert (row.report_kind, row.incident_date, row.lease) == (
        "panel",
        "2017-10-11",
        "G24055",
    )
    assert row.incident_type == "riser_jumper"
    slug = (
        "https://www.bsee.gov/panel-investigation/"
        "investigation-of-fatality-from-falling-load-main-pass-block-30-well-no-a-14"
    )
    row = ri.parse_link(slug, "", source_id=ri.PANEL_SOURCE)
    assert (row.area_block, row.incident_date) == ("MP 30", "")
    assert row.incident_type == "fatality;lifting"
    # Date read from the visible text when the file name has none.
    row = ri.parse_link(
        B + "report.pdf", "WR 315 21-Feb-2022", source_id=ri.PANEL_SOURCE
    )
    assert (row.incident_date, row.date_basis, row.area_block) == (
        "2022-02-21",
        "link_text",
        "WR 315",
    )


@pytest.mark.parametrize(
    "text,expected",
    [
        ("MC 437", "MC 437"),
        ("HI A-334", "HI 334"),
        ("ST 23 CC", "ST 23"),
        ("Not Applicable", ""),
        ("BP 12", ""),
        ("Green Canyon Block 40", "GC 40"),
        ("", ""),
    ],
)
def test_normalise_area_block(text, expected):
    assert ri.normalise_area_block(text) == expected


def test_incident_key_matches_equipment_table():
    classify = pytest.importorskip("worldenergydata.safety_analysis.equipment.classify")
    rec = {
        "DATE_OCCURRED": "1/29/2020",
        "MILITARY_TIME": "15:00",
        "LEASE_NUMBER": "G33733",
        "AREA_BLOCK": "MC 437",
    }
    assert (
        ri.incident_key(rec)
        == classify.bsee_record_id(rec)
        == "2020-01-29|15:00|G33733|MC 437"
    )


# --- synthetic listing root and incident file ---------------------------------

INCIDENTS = [
    # date, time, lease, area block, type, kind
    (
        "1/29/2020",
        "15:00",
        "G33733",
        "MC 437",
        "- Incident >$25K - Mooring line",
        "DISTRICT",
    ),
    ("3/5/2021", "08:00", "G01111", "GC 10", "- Fire", "DISTRICT"),
    ("3/5/2021", "09:30", "G02222", "GC 10", "- Injury", "PANEL"),  # same day and block
    ("6/1/2022", "10:00", "G05555", "EI 200", "- Fatality", "PANEL"),
    ("7/2/2022", "11:00", "G06666", "SS 50", "- Pollution", "DISTRICT"),
    (
        "7/2/2022",
        "12:00",
        "G07777",
        "SS 50",
        "- Pollution",
        "DISTRICT",
    ),  # ambiguous pair
    ("8/8/2023", "06:00", "G08888", "WD 73", "- Injury", "DISTRICT"),
    ("9/9/2023", "06:00", "G09999", "VK 1", "- Injury", "DISTRICT"),  # no report
    (
        "9/9/2023",
        "07:00",
        "G09998",
        "VK 2",
        "- Injury",
        "",
    ),  # not investigated
]
LINKS = {
    ri.DISTRICT_SOURCE: [
        (B + "mc-437-29jan20.pdf", "MC 437 Acme Offshore"),  # date+area_block, high
        (B + "gc-10-05-mar-2021.pdf", ""),  # two cands, kind picks
        (B + "ss-50-02-jul-2022.pdf", ""),  # ambiguous
        (B + "g08888-08-aug-2023.pdf", ""),  # date+lease
        (B + "wr-1-01-jan-2019.pdf", ""),  # no incident
        (B + "about-us.pdf", "About us"),  # no date
    ],
    ri.PANEL_SOURCE: [
        (B + "panel/ei-200-02-jun-2022.pdf", "Panel report"),  # +1 day, low
    ],
}


@pytest.fixture
def sources_root(tmp_path):
    for source_id, links in LINKS.items():
        month = tmp_path / source_id / "2026-11"
        month.mkdir(parents=True)
        (month / "links.json").write_text(
            json.dumps([{"url": u, "text": t} for u, t in links]), encoding="utf-8"
        )
        latest = {
            "month": "2026-11",
            "files": [
                {
                    "url": f"https://www.bsee.gov/{source_id}",
                    "retrieved_utc": "2026-11-12T03:17:00Z",
                }
            ],
        }
        (tmp_path / source_id / "latest.json").write_text(
            json.dumps(latest), encoding="utf-8"
        )
    return tmp_path


@pytest.fixture
def incidents_file(tmp_path):
    path = tmp_path / "mv_acc_investigations.txt"
    header = "DATE_OCCURRED\tMILITARY_TIME\tLEASE_NUMBER\tAREA_BLOCK\tACCIDENT_TYPE\tPANEL_DISTRICT\tSTATUS"
    lines = [header] + ["\t".join((*r, "Complete")) for r in INCIDENTS]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _csv(path):
    return list(csv.DictReader(path.open(encoding="utf-8")))


def test_shared_key_does_not_give_both_incidents_a_report(
    sources_root, incidents_file, tmp_path
):
    with incidents_file.open("a", encoding="utf-8") as stream:
        stream.write("1/29/2020\t15:00\tG33733\tMC 437\tFire\tPANEL\tComplete\n")
    out = tmp_path / "out"
    summary = ri.run(sources_root, incidents_file, out)
    assert summary["by_year"][0] == {
        "year": 2020,
        "incidents": 2,
        "incidents_with_report": 1,
        "share": 0.5,
    }
    unmatched = _csv(out / "unmatched_incidents.csv")
    assert [r["incident_type"] for r in unmatched if r["incident_year"] == "2020"] == [
        "Fire"
    ]


def test_run_outputs(sources_root, incidents_file, tmp_path):
    out = tmp_path / "out"
    summary = ri.run(sources_root, incidents_file, out)

    index = _csv(out / "report_index.csv")
    assert len(index) == 7 and list(index[0]) == list(ri.INDEX_COLUMNS)
    assert {r["listing_retrieved_utc"] for r in index} == {"2026-11-12T03:17:00Z"}
    # Link text is not written: no operator name leaves the run.
    assert "Acme" not in (out / "report_index.csv").read_text(encoding="utf-8")

    matches = {
        m["report_url"].rsplit("/", 1)[1]: m for m in _csv(out / "report_matches.csv")
    }
    assert (
        matches["mc-437-29jan20.pdf"]["incident_key"]
        == "2020-01-29|15:00|G33733|MC 437"
    )
    assert (
        matches["mc-437-29jan20.pdf"]["match_basis"],
        matches["mc-437-29jan20.pdf"]["confidence"],
    ) == ("date+area_block", "high")
    assert matches["gc-10-05-mar-2021.pdf"]["incident_key"].endswith(
        "08:00|G01111|GC 10"
    )
    assert matches["gc-10-05-mar-2021.pdf"]["match_basis"] == "date+area_block+kind"
    assert matches["g08888-08-aug-2023.pdf"]["match_basis"] == "date+lease"
    assert (
        matches["ei-200-02-jun-2022.pdf"]["match_basis"],
        matches["ei-200-02-jun-2022.pdf"]["confidence"],
    ) == ("area_block+date_1d", "low")
    assert len(matches) == 4

    unmatched = {
        r["url"].rsplit("/", 1)[1]: r for r in _csv(out / "unmatched_reports.csv")
    }
    assert unmatched["ss-50-02-jul-2022.pdf"]["reason"] == "ambiguous"
    assert unmatched["ss-50-02-jul-2022.pdf"]["candidates"].count(";") == 1
    assert unmatched["wr-1-01-jan-2019.pdf"]["reason"] == "no_incident"
    assert unmatched["about-us.pdf"]["reason"] == "no_date"

    lonely = {r["incident_key"] for r in _csv(out / "unmatched_incidents.csv")}
    assert lonely == {
        "2021-03-05|09:30|G02222|GC 10",
        "2022-07-02|11:00|G06666|SS 50",
        "2022-07-02|12:00|G07777|SS 50",
        "2023-09-09|06:00|G09999|VK 1",
        "2023-09-09|07:00|G09998|VK 2",
    }
    assert summary["unmatched_investigated_incidents"] == 4
    assert summary["unmatched_incidents"] == len(lonely) == 5

    counts = json.loads((out / "report_counts.json").read_text(encoding="utf-8"))
    assert counts == summary
    assert counts["listings"][0]["retrieved_utc"] == "2026-11-12T03:17:00Z"
    by_year = {y["year"]: y for y in counts["by_year"]}
    assert by_year[2021] == {
        "year": 2021,
        "incidents": 2,
        "incidents_with_report": 1,
        "share": 0.5,
    }
    assert by_year[2023]["incidents_with_report"] == 1
    assert counts["reports_unmatched"] == {
        "ambiguous": 1,
        "no_incident": 1,
        "no_date": 1,
    }


def test_missing_listing_is_reported(sources_root, incidents_file, tmp_path):
    (sources_root / ri.PANEL_SOURCE / "latest.json").unlink()
    summary = ri.run(sources_root, incidents_file, tmp_path / "out")
    assert summary["reports_indexed"] == 6
    assert len(summary["missing_listings"]) == 1


def test_no_listing_at_all_is_an_error(tmp_path, incidents_file):
    assert (
        ri.main(
            [
                "--sources-root",
                str(tmp_path),
                "--incidents",
                str(incidents_file),
                "--out-dir",
                str(tmp_path / "o"),
            ]
        )
        == 2
    )


def test_incident_file_without_columns_is_refused(tmp_path):
    bad = tmp_path / "x.txt"
    bad.write_text("A,B\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="lacks column"):
        ri.read_incidents(bad)


def test_lease_resolves_a_same_day_block_ambiguity():
    incidents = [
        ri.Incident("k1", "2022-07-02", "SS 50", "G06666", "DISTRICT", "", ""),
        ri.Incident("k2", "2022-07-02", "SS 50", "G07777", "DISTRICT", "", ""),
    ]
    with_lease = ri.parse_link(
        B + "ss-50-g06666-02-jul-2022.pdf", "", source_id=ri.DISTRICT_SOURCE
    )
    without = ri.parse_link(
        B + "ss-50-02-jul-2022.pdf", "", source_id=ri.DISTRICT_SOURCE
    )
    result = ri.match([with_lease, without], incidents)
    assert [(m["incident_key"], m["match_basis"]) for m in result.matches] == [
        ("k1", "date+lease")
    ]
    assert [r["reason"] for r in result.unmatched_reports] == ["ambiguous"]
    assert result.unmatched_reports[0]["candidates"] == "k1;k2"


def test_report_url_lookup_joins_several():
    got = ri.report_url_lookup(
        [
            {"incident_key": "k", "report_url": "b"},
            {"incident_key": "k", "report_url": "a"},
        ]
    )
    assert got == {"k": "a ; b"}


# --- frozen inputs and staged outputs (#1048) ------------------------------------


def _seed_outputs(out):
    out.mkdir()
    for name in ri.OUTPUTS:
        (out / name).write_bytes(b"previous " + name.encode())


def _assert_previous(out):
    for name in ri.OUTPUTS:
        assert (out / name).read_bytes() == b"previous " + name.encode()


def test_incident_file_changed_mid_build_fails_and_keeps_outputs(
    sources_root, incidents_file, tmp_path, monkeypatch
):
    from worldenergydata.common.input_snapshot import InputIntegrityError

    out = tmp_path / "out"
    _seed_outputs(out)
    real_match = ri.match

    def mutate_then_match(index, incidents):
        incidents_file.write_text("changed\n", encoding="utf-8")
        return real_match(index, incidents)

    monkeypatch.setattr(ri, "match", mutate_then_match)
    with pytest.raises(InputIntegrityError) as caught:
        ri.run(sources_root, incidents_file, out)
    assert caught.value.reason == "changed"
    assert caught.value.identity == "incidents"
    _assert_previous(out)


def test_listing_month_changed_after_discovery_is_refused(
    sources_root, incidents_file, tmp_path, monkeypatch
):
    out = tmp_path / "out"
    _seed_outputs(out)
    real_discover = ri._discover

    def discover_then_move(root, source_ids):
        found = real_discover(root, source_ids)
        latest = sources_root / ri.PANEL_SOURCE / "latest.json"
        latest.write_text(
            json.dumps({"month": "2026-12", "files": []}), encoding="utf-8"
        )
        return found

    monkeypatch.setattr(ri, "_discover", discover_then_move)
    with pytest.raises(ValueError, match="changed during the build"):
        ri.run(sources_root, incidents_file, out)
    _assert_previous(out)


def test_published_hashes_are_of_the_bytes_parsed(
    sources_root, incidents_file, tmp_path
):
    import hashlib

    summary = ri.run(sources_root, incidents_file, tmp_path / "out")
    assert (
        summary["incident_file"]["sha256"]
        == hashlib.sha256(incidents_file.read_bytes()).hexdigest()
    )
    links = sources_root / ri.DISTRICT_SOURCE / "2026-11" / "links.json"
    by_source = {p["source_id"]: p for p in summary["listings"]}
    assert (
        by_source[ri.DISTRICT_SOURCE]["links_sha256"]
        == hashlib.sha256(links.read_bytes()).hexdigest()
    )


def test_unreadable_dates_stay_unmatched_outside_annual_counts(
    sources_root, incidents_file, tmp_path
):
    with incidents_file.open("a") as f:
        f.write("unknown\t10:30\tG10000\tMC 437\tFire\tPANEL\tComplete\n")
    out = tmp_path / "out"
    summary = ri.run(sources_root, incidents_file, out)
    unmatched = _csv(out / "unmatched_incidents.csv")
    assert any(
        row["incident_key"] == "|10:30|G10000|MC 437" and row["incident_year"] == ""
        for row in unmatched
    )
    dated = sum(row["incidents"] for row in summary["by_year"])
    assert summary["undated_incidents"] == 1
    assert dated + 1 == summary["incident_file"]["records"] == len(INCIDENTS) + 1
    assert len(unmatched) == summary["unmatched_incidents"] == 6
    assert summary["unmatched_investigated_incidents"] == 5
