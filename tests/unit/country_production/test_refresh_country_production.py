"""Offline tests for the Brazil, Canada and Mexico production refresh."""

import csv
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "country_production"))

import refresh_country_production as rcp  # noqa: E402

ANP_HEADER = (
    "[Ano],[Mês/Ano],[Estado],[Bacia],[Campo],[Poço],[Ambiente],[Instalação],"
    "[Produção de Óleo (m³)],[Produção de Condensado (m³)],"
    "[Produção de Gás Associado (Mm³)],[Produção de Gás Não Associado (Mm³)],"
    "[Produção de Água (m³)],[Injeção de Gás (Mm³)]"
)


def anp_csv(*lines: str) -> bytes:
    return ("\ufeff" + "\n".join([ANP_HEADER, *lines]) + "\n").encode("utf-8")


def test_anp_row_is_normalised_to_si_and_oilfield_units():
    rows = rcp.parse_anp(
        anp_csv(
            "2026,09/2026,Bahia,Camamu,MANATI,7-MNT-1-BAS,MAR,P1,"
            '"1.000,50","10,00","2,500","3.127,441","220,65",'
        )
    )
    row = rows[0]
    assert row["month"] == "2026-09"
    assert row["oil_m3"] == 1000.5
    assert row["gas_associated_m3"] == 2500.0  # Mm³ is thousand m³
    assert row["gas_non_associated_m3"] == pytest.approx(3_127_441.0)
    assert row["oil_bbl"] == pytest.approx(1000.5 * 6.289811, abs=1e-3)
    assert row["gas_mcf"] == pytest.approx((2500 + 3_127_441) * 0.0353147, abs=1e-2)


def test_changed_anp_header_is_refused():
    with pytest.raises(rcp.LoadError, match="header changed"):
        rcp.parse_anp(anp_csv("x").replace(b"[Campo]", b"[Field]"))


def _national_rows(liquids_m3, gas_thousand_m3):
    """One offshore and one onshore well that together make the given totals."""
    line = '2026,09/2026,RJ,Santos,F{0},W{0},{1},P,"{2}","0","{3}","0","0",'
    fmt = lambda v: f"{v:.3f}".replace(".", ",")  # noqa: E731
    return rcp.parse_anp(
        anp_csv(
            line.format(1, "MAR", fmt(liquids_m3 / 2), fmt(gas_thousand_m3 / 2)),
            line.format(2, "TERRA", fmt(liquids_m3 / 2), fmt(gas_thousand_m3 / 2)),
        )
    )


PUBLISHED = {
    "month": "2026-09",
    "oil_bbl_per_day": 4_711_000,
    "gas_m3_per_day": 223_980_000,
    "producing_wells": 2,
    "source": "https://example.org",
    "published": "2026-11-03",
}


def test_national_total_matching_the_bulletin_passes():
    liquids = 4_711_000 * 30 / 6.289811
    gas = 223_980_000 * 30 / 1000
    check = rcp.anp_check(_national_rows(liquids, gas), PUBLISHED)
    assert check["status"] == "pass"
    assert check["items"]["oil_bbl_per_day"]["computed"] == pytest.approx(
        4_711_000, rel=1e-6
    )


def test_national_total_one_percent_low_fails():
    liquids = 0.99 * 4_711_000 * 30 / 6.289811
    gas = 223_980_000 * 30 / 1000
    assert rcp.anp_check(_national_rows(liquids, gas), PUBLISHED)["status"] == "fail"


def test_well_count_is_reported_but_does_not_decide_the_check():
    liquids = 4_711_000 * 30 / 6.289811
    gas = 223_980_000 * 30 / 1000
    check = rcp.anp_check(
        _national_rows(liquids, gas), {**PUBLISHED, "producing_wells": 9}
    )
    assert check["status"] == "pass"
    assert check["items"]["producing_wells"]["checked"] is False


def test_check_is_not_run_without_onshore_rows():
    rows = [row for row in _national_rows(1.0, 1.0) if row["environment"] == "MAR"]
    assert rcp.anp_check(rows, PUBLISHED)["status"] == "not_run"


def test_newest_offshore_year_and_its_onshore_quarters_are_selected():
    base = (
        "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/"
        "arquivos-fase-de-desenvolvimento-e-producao/"
        "arquivos-producao-de-petroleo-e-gas-natural-nacional/"
    )
    hrefs = [
        "pm/producao-mar-2025.csv",
        "pm/producao-mar-2026.csv",
        "pm/producao_por_poco_2024.csv",
        "pt/2025/producao_por_poco_terra_2025_4_trim.csv",
        "pt/2026/producao_por_poco_terra_2026_2_trim.csv",
        "pt/2026/producao_por_poco_terra_2026_1_trim.csv",
    ]
    html = "".join(f'<a href="{base}{h}">{h}</a>' for h in hrefs)
    assert rcp.anp_files(html) == [
        base + "pm/producao-mar-2026.csv",
        base + "pt/2026/producao_por_poco_terra_2026_1_trim.csv",
        base + "pt/2026/producao_por_poco_terra_2026_2_trim.csv",
    ]


@pytest.mark.parametrize(
    "payload,expect",
    [
        (b"<!DOCTYPE html><html>maintenance</html>", "csv"),
        (b"\xef\xbb\xbf<html><body>blocked</body></html>", "csv"),
        (b"a,b\n1,2\n", "zip"),
    ],
)
def test_web_page_or_wrong_format_is_refused(payload, expect):
    with pytest.raises(rcp.LoadError):
        rcp.check_payload(payload, expect, "https://example.org/file")


def statcan_zip(rows):
    header = [
        "REF_DATE",
        "GEO",
        "DGUID",
        "Supply and disposition",
        "Units of measure",
        "UOM",
        "UOM_ID",
        "SCALAR_FACTOR",
        "SCALAR_ID",
        "VECTOR",
        "COORDINATE",
        "VALUE",
        "STATUS",
        "SYMBOL",
        "TERMINATED",
        "DECIMALS",
    ]
    text = io.StringIO()
    writer = csv.writer(text)
    writer.writerow(header)
    for month, geo, series, uom, value, status in rows:
        writer.writerow(
            [
                month,
                geo,
                "",
                series,
                uom,
                uom,
                "",
                "units",
                "0",
                "",
                "",
                value,
                status,
                "",
                "",
                "0",
            ]
        )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("25100063.csv", "\ufeff" + text.getvalue())
    return buffer.getvalue()


STATCAN_ROWS = [
    ("2024-12", "Canada", "Crude oil production", "Cubic metres", "24205419", ""),
    ("2024-12", "Canada", "Crude oil production", "Barrels", "152247244", ""),
    (
        "2024-12",
        "Canada",
        "Equivalent products production",
        "Cubic metres",
        "2871092",
        "",
    ),
    ("2024-12", "Alberta", "Crude oil production", "Cubic metres", "20000000", ""),
    ("2024-12", "Ontario", "Crude oil production", "Cubic metres", "", "x"),
    ("2024-12", "Canada", "Imports", "Cubic metres", "5", ""),
]
CER = (
    b"Date,Unit,Region,Type,Value\n"
    b"12/1/2024,Barrels per day,Canada,Total,5484640.088\n"
    b"12/1/2024,Cubic meres per day,Canada,Total,871998.1\n"
)


def test_statcan_keeps_production_rows_in_cubic_metres_and_marks_suppressed():
    rows = rcp.parse_statcan(statcan_zip(STATCAN_ROWS))
    assert {row["series"] for row in rows} == {
        "Crude oil production",
        "Equivalent products production",
    }
    ontario = next(row for row in rows if row["region"] == "Ontario")
    assert ontario["volume_m3"] == "" and ontario["status"] == "x"
    canada = next(
        row
        for row in rows
        if row["region"] == "Canada" and row["series"] == "Crude oil production"
    )
    assert canada["rate_m3_per_day"] == pytest.approx(24205419 / 31, abs=0.01)


def test_canada_total_is_checked_against_the_cer_total():
    check = rcp.canada_check(
        rcp.parse_statcan(statcan_zip(STATCAN_ROWS)), rcp.parse_cer(CER)
    )
    assert check["month"] == "2024-12"
    assert check["published_bbl_per_day"] == 5484640.088
    assert check["computed_bbl_per_day"] == pytest.approx(
        (24205419 + 2871092) / 31 * 6.289811, abs=0.1
    )
    assert check["status"] == "pass"
    assert check["province_sum"]["suppressed_regions"] == ["Ontario"]


def test_canada_total_two_percent_off_fails():
    cer = rcp.parse_cer(CER)
    cer["2024-12"] *= 1.02
    assert (
        rcp.canada_check(rcp.parse_statcan(statcan_zip(STATCAN_ROWS)), cer)["status"]
        == "fail"
    )


class _Response:
    def __init__(self, payload):
        self.payload, self.status = payload, 200
        self.headers = {"Content-Type": "text/csv", "Last-Modified": "x"}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, size=-1):
        return self.payload if size < 0 else self.payload[:size]


def test_canada_load_writes_table_raw_file_and_scorecard_records(tmp_path, monkeypatch):
    monkeypatch.setattr(rcp, "PAUSE_SECONDS", 0)
    pages = {rcp.STATCAN_URL: statcan_zip(STATCAN_ROWS), rcp.CER_URL: CER}
    fetcher = rcp.Fetcher(
        opener=lambda request, timeout: _Response(pages[request.full_url])
    )
    out = tmp_path / "modules"
    status, report = rcp.run(["canada"], tmp_path / "store", out, fetcher)
    assert status == 0 and report["canada"]["check"] == "pass"
    metadata = json.loads((out / "canada" / "_metadata.json").read_text())
    table = (out / "canada" / rcp.CANADA_TABLE).read_bytes()
    assert metadata["sha256"] == hashlib.sha256(table).hexdigest()
    manifest = json.loads((out / "canada" / "manifest.json").read_text())
    assert manifest["status"] == "success" and manifest["records_updated"] == 4
    sources = json.loads((out / "canada" / "source_manifest.json").read_text())["files"]
    raw = tmp_path / "store" / sources[0]["stored_as"]
    assert hashlib.sha256(raw.read_bytes()).hexdigest() == sources[0]["sha256"]


def test_country_that_does_not_answer_is_reported_and_writes_nothing(
    tmp_path, monkeypatch
):
    def refuse(*args, **kwargs):
        raise rcp.LoadError("timed out")

    monkeypatch.setitem(rcp.LOADERS, "mexico", refuse)
    status, report = rcp.run(["mexico"], tmp_path / "store", tmp_path / "modules")
    assert status == 2 and report["mexico"]["status"] == "not_loaded"
    assert not (tmp_path / "modules").exists()


def test_store_inside_the_checkout_is_refused():
    with pytest.raises(ValueError, match="outside"):
        rcp.run(["canada"], ROOT / "data")


def test_committed_canada_table_matches_its_metadata():
    folder = ROOT / "data" / "modules" / "canada"
    metadata = json.loads((folder / "_metadata.json").read_text(encoding="utf-8"))
    content = (folder / rcp.CANADA_TABLE).read_bytes()
    assert hashlib.sha256(content).hexdigest() == metadata["sha256"]
    rows = list(csv.DictReader(content.decode("utf-8").splitlines()))
    assert len(rows) == metadata["record_count"]
    assert metadata["check"]["status"] == "pass"


def test_committed_brazil_record_holds_no_table_and_a_passed_check():
    metadata = json.loads(
        (ROOT / "data/modules/brazil_anp/_metadata.json").read_text(encoding="utf-8")
    )
    assert metadata["committed_tables"] == []
    assert not list((ROOT / "data/modules/brazil_anp").glob("*.csv"))
    for item in ("oil_bbl_per_day", "gas_m3_per_day"):
        assert (
            abs(metadata["check"]["items"][item]["relative_difference"])
            <= rcp.TOLERANCE
        )
