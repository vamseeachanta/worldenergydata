"""Exercise the physical legacy file, rather than its redirected replacement.

Missing-token expectations follow issue #1308. pandas 2.3 ``read_csv`` documents
explicit ``na_values``, ``keep_default_na`` and string dtype semantics:
https://pandas.pydata.org/pandas-docs/version/2.3/reference/api/pandas.read_csv.html
Scalar missingness follows pandas 2.3 ``isna``:
https://pandas.pydata.org/pandas-docs/version/2.3/reference/api/pandas.isna.html
These are parsing examples; no engineering coefficients or limits apply.
"""

import csv
import importlib.util
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

COUNT_FIELDS = (
    "operational_period",
    "total_incidents",
    "fatality_count",
    "lost_time_count",
    "recordable_count",
    "near_miss_count",
    "minor_count",
)
TEXT_FIELDS = (
    ("incident_id", "bsee_incident_id"),
    ("report_date", "incident_date"),
    ("operator_name", "operator"),
    ("severity", "severity"),
    ("facility", "facility_name"),
    ("field", "field_name"),
)


@pytest.fixture
def importer():
    """Load the changed source explicitly; retain its real base-class dependency."""
    root = Path(__file__).resolve().parents[4]
    source = (
        root / "src/worldenergydata/modules/hse/importers/bsee_statistics_importer.py"
    )
    spec = importlib.util.spec_from_file_location(
        "legacy_statistics_under_test", source
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert Path(module.__file__).resolve() == source
    return module.BSEEStatisticsImporter(MagicMock())


def write_csv(tmp_path, rows):
    """Write literal inputs independently of pandas' own CSV formatting."""
    csv_path = tmp_path / "statistics.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    return str(csv_path)


@pytest.mark.parametrize("token", ["NA", ""])
@pytest.mark.parametrize("field", COUNT_FIELDS)
def test_csv_missing_counts_and_integer_neighbors(importer, tmp_path, field, token):
    """Hand calculation: decimal '0' = 0 and '1' = 1; missing is not zero.

    The integer literals are synthetic parsing inputs, not measured counts.
    A missing row between them must not promote either result to float.
    """
    importer.csv_file_path = write_csv(
        tmp_path,
        [
            {"incident_id": "first", field: "0"},
            {"incident_id": "missing", field: token},
            {"incident_id": "last", field: "1"},
        ],
    )
    first, missing, last = map(importer.normalize_data, importer.fetch_data())

    assert missing[field] is None
    assert first[field] == 0
    assert type(first[field]) is int
    assert last[field] == 1
    assert type(last[field]) is int


@pytest.mark.parametrize("token", ["NA", ""])
@pytest.mark.parametrize("source,target", TEXT_FIELDS)
def test_csv_missing_text_and_dates(importer, tmp_path, source, target, token):
    """Issue #1308's missing token maps to None, including required fields."""
    importer.csv_file_path = write_csv(tmp_path, [{"other": "keep-row", source: token}])
    (raw,) = importer.fetch_data()

    assert importer.normalize_data(raw)[target] is None


@pytest.mark.parametrize("token", ["NA", ""])
@pytest.mark.parametrize(
    "field", ["incident_id", "report_date", "operator_name", "severity"]
)
def test_csv_missing_required_field_is_rejected(importer, tmp_path, field, token):
    """The real base validator requires each of these fields, not a NaN sentinel."""
    row = {
        "incident_id": "synthetic-record",
        "report_date": "2024-01-01",
        "operator_name": "synthetic-operator",
        "severity": "minor",
    }
    row[field] = token
    importer.csv_file_path = write_csv(tmp_path, [row])
    (raw,) = importer.fetch_data()

    assert importer.validate_data(importer.normalize_data(raw)) is False
    assert any(
        "Missing required field:" in error for error in importer.validation_errors
    )


@pytest.mark.parametrize("missing", [float("nan"), pd.NA, pd.NaT, None])
def test_normalize_missing_scalars_without_mutating_input(importer, missing):
    """pandas' documented scalar nulls become None before any field guard."""
    raw = {field: missing for field in COUNT_FIELDS}
    raw.update({source: missing for source, _ in TEXT_FIELDS})

    normalized = importer.normalize_data(raw)

    for field in COUNT_FIELDS:
        assert normalized[field] is None
    for _, target in TEXT_FIELDS:
        assert normalized[target] is None
    assert all(value is missing for value in raw.values())


@pytest.mark.parametrize("token", ["NULL", "N/A", "NaN", "None", "null"])
def test_csv_preserves_text_outside_explicit_missing_tokens(importer, tmp_path, token):
    """Only the explicit token list defines missing CSV cells (pandas read_csv)."""
    importer.csv_file_path = write_csv(
        tmp_path, [{"incident_id": "leading-zero", "operator_name": token}]
    )
    (raw,) = importer.fetch_data()

    assert importer.normalize_data(raw)["operator"] == token


def test_csv_preserves_identifier_and_parses_date(importer, tmp_path):
    """Hand interpretation: '001' is an identifier; ISO date labels a calendar day."""
    importer.csv_file_path = write_csv(
        tmp_path, [{"incident_id": "001", "report_date": "2024-01-01"}]
    )
    (raw,) = importer.fetch_data()
    normalized = importer.normalize_data(raw)

    assert normalized["bsee_incident_id"] == "001"
    assert normalized["incident_date"] == datetime.fromisoformat("2024-01-01")


@pytest.mark.parametrize("contents", ["", "incident_id,report_date\n"])
def test_empty_csv_returns_no_records(importer, tmp_path, contents):
    """Zero data rows implies an empty record list, independently of field types."""
    csv_path = tmp_path / "empty.csv"
    csv_path.write_text(contents, encoding="utf-8")
    importer.csv_file_path = str(csv_path)

    assert importer.fetch_data() == []


def test_fetch_requires_csv_path(importer):
    """An absent locator cannot identify an input file."""
    with pytest.raises(ValueError, match="csv_file_path not provided"):
        importer.fetch_data()


def test_fetch_requires_existing_file(importer, tmp_path):
    """A locator with no file must fail before parsing."""
    importer.csv_file_path = str(tmp_path / "absent.csv")
    with pytest.raises(FileNotFoundError):
        importer.fetch_data()


def test_malformed_csv_raises_parse_error(importer, tmp_path):
    """An unclosed quoted field has no CSV record interpretation."""
    csv_path = tmp_path / "malformed.csv"
    csv_path.write_text('incident_id,report_date\n"unclosed', encoding="utf-8")
    importer.csv_file_path = str(csv_path)

    with pytest.raises(ValueError, match="Failed to parse CSV file:"):
        importer.fetch_data()


@pytest.mark.parametrize("field", COUNT_FIELDS)
def test_invalid_integer_text_remains_none(importer, field):
    """The nonnumeric word cannot denote an integer; the legacy result is None."""
    assert importer.normalize_data({field: "invalid"})[field] is None


@pytest.mark.parametrize("token", ["NA", ""])
@pytest.mark.parametrize("field", COUNT_FIELDS)
def test_csv_integral_decimal_counts_and_missing_rows(importer, tmp_path, field, token):
    """Decimal '1.0' = 1 and '2.0' = 2, including beside missing CSV cells."""
    importer.csv_file_path = write_csv(
        tmp_path, [{field: "1.0"}, {field: token}, {field: "2.0"}]
    )
    first, missing, last = map(importer.normalize_data, importer.fetch_data())

    assert first[field] == 1
    assert type(first[field]) is int
    assert missing[field] is None
    assert last[field] == 2
    assert type(last[field]) is int


@pytest.mark.parametrize("field", COUNT_FIELDS)
@pytest.mark.parametrize(
    "text,expected",
    [("0.0", 0), (" +001.00 ", 1), ("9007199254740993.0", 9007199254740993)],
)
def test_integral_decimal_count_text_is_exact(importer, field, text, expected):
    """Integral decimals retain their value, including beyond float precision."""
    actual = importer.normalize_data({field: text})[field]

    assert actual == expected
    assert type(actual) is int


@pytest.mark.parametrize("field", COUNT_FIELDS)
@pytest.mark.parametrize("value", ["-1.0", 1.5, True, float("inf")])
def test_invalid_counts_fail_validation(importer, field, value):
    row = {
        "incident_id": "1",
        "operator_name": "test",
        "report_date": "2024-01-01",
        "severity": "minor",
        "incident_type": "spill",
        field: value,
    }
    normalized = importer.normalize_data(row)
    assert normalized[field] is None
    assert not importer.validate_data(normalized)
    assert any(field in error for error in importer.validation_errors)
    row[field] = 2.0
    valid = importer.normalize_data(row)
    assert type(valid[field]) is int
    assert importer.validate_data(valid)


@pytest.mark.parametrize("field", COUNT_FIELDS)
def test_validate_previous_records_without_count_diagnostics(importer, field):
    """An older normalizer could emit -1 for '-1.0' without a marker."""
    record = {
        "bsee_incident_id": "1",
        "operator": "test",
        "incident_date": datetime(2024, 1, 1),
        "severity": "minor",
        "incident_type": "spill",
    }
    assert importer.validate_data(record)
    for value in (None, 0, np.int32(2)):
        assert importer.validate_data({**record, field: value})
    assert not importer.validate_data({**record, field: 0, "_invalid_counts": [field]})
    assert not importer.validate_data({**record, field: 0, "_invalid_counts": None})
    for value in (
        -1,
        np.int32(-1),
        1.5,
        True,
        np.bool_(False),
        np.ma.masked,
        float("nan"),
        float("inf"),
        timedelta(days=1),
        np.timedelta64(1, "ns"),
        datetime(2024, 1, 1),
        np.datetime64("2024-01-01"),
        1 + 0j,
        "bad",
    ):
        importer.validation_errors.clear()
        assert not importer.validate_data({**record, field: value}), value
        assert any(field in error for error in importer.validation_errors)


@pytest.mark.parametrize("field", COUNT_FIELDS)
@pytest.mark.parametrize("text", ["1e2", "1E+2", "1e-2", "0e1000000"])
def test_exponent_count_text_remains_none(importer, field, text):
    """Exponent notation is outside the count grammar, even for integral values."""
    assert importer.normalize_data({field: text})[field] is None


def test_large_exponent_count_returns_none_without_delay():
    """Reject the short exponent input in every count field within ten seconds.

    A subprocess bounds a regression that would otherwise expand a huge integer.
    The timeout allows interpreter/import overhead; it is not a count limit.
    """
    root = Path(__file__).resolve().parents[4]
    source = (
        root / "src/worldenergydata/modules/hse/importers/bsee_statistics_importer.py"
    )
    script = """
import runpy
import sys
from unittest.mock import MagicMock

module = runpy.run_path(sys.argv[1])
importer = module["BSEEStatisticsImporter"](MagicMock())
for field in sys.argv[2:]:
    assert importer.normalize_data({field: "1e1000000"})[field] is None, field
"""
    subprocess.run(
        [sys.executable, "-c", script, str(source), *COUNT_FIELDS],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )


@pytest.mark.parametrize("field", COUNT_FIELDS)
@pytest.mark.parametrize(
    "text",
    ["1.5", "1.0000000000000000000000000001", "NaN", "sNaN", "Infinity", "-Infinity"],
)
def test_fractional_and_nonfinite_count_text_remains_none(importer, field, text):
    """Fractions and nonfinite text cannot denote integer counts; never round."""
    assert importer.normalize_data({field: text})[field] is None


@pytest.mark.parametrize("value", [[], [None], ["first", "second"]])
@pytest.mark.parametrize("field", ["unused", "operator_name"])
def test_direct_dictionary_lists_are_preserved(importer, field, value):
    """Only scalar nulls become None; unrelated list keys remain ignorable."""
    raw = {field: value, "incident_id": "synthetic-record"}

    normalized = importer.normalize_data(raw)

    assert normalized["bsee_incident_id"] == "synthetic-record"
    if field == "unused":
        assert field not in normalized
    else:
        assert normalized["operator"] is value
    assert raw[field] is value


def test_reject_conflicting_headers(importer, tmp_path):
    path = tmp_path / "counts.csv"
    path.write_text('\ufeff"fatality_count",fatality_count\n0,2\n', encoding="utf-8")
    importer.csv_file_path = str(path)
    with pytest.raises(ValueError, match="duplicate.*fatality_count"):
        importer.fetch_data()


def test_preserve_supplied_classification_only(importer):
    raw = {"total_incidents": 2}
    assert (
        importer.normalize_data({**raw, "incident_type": "fire"})["incident_type"]
        == "fire"
    )
    assert importer.normalize_data(raw).get("incident_type") is None


def test_public_listing_rejects_production_and_keeps_period_totals(monkeypatch):
    from worldenergydata.hse.incident_statistics import CATEGORIES, LISTING_URL
    from worldenergydata.hse.monthly_refresh_fetch import CitizenFetcher

    source = (
        Path(__file__).resolve().parents[4]
        / "src/worldenergydata/modules/hse/importers/bsee_statistics_importer_url.py"
    )
    spec = importlib.util.spec_from_file_location("legacy_statistics_url", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    session = MagicMock()
    reader = module.BSEEStatisticsImporterURL(session)
    assert reader.BSEE_INCIDENT_STATS_URL == LISTING_URL
    response = MagicMock(text="lease,month,oil\nG12345,202501,100")
    fetch = MagicMock(return_value=response)
    monkeypatch.setattr(CitizenFetcher, "fetch", fetch)
    with pytest.raises(ValueError, match="no incident totals"):
        reader.fetch_data()
    fetch.assert_called_once_with(LISTING_URL)
    response.text = "<button>2024 CY</button>" + "".join(
        f"<h4>{category}</h4><p>{i}</p>" for i, category in enumerate(CATEGORIES, 1)
    )
    (row,) = reader.fetch_data()
    assert row["report_date"] == "2024-12-31"
    assert row["fatality_count"] == 1
    assert row["fires"] == 4
    assert "total_incidents" not in row
    assert reader.import_data()["error_count"] == 1
    session.add.assert_not_called()
