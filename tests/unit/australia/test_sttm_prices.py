"""Synthetic AEMO STTM schema tests; no publisher records or market prices.

All numbers are invented parser tokens. Expected values are literal readings of
those tokens, not price estimates. There are no unit conversions, currency
conversions, acceptance tolerances or economic equations in this slice.
"""

import hashlib
from datetime import date, datetime, timedelta
from decimal import Decimal

import numpy as np
import pytest

from worldenergydata.australia.sttm_monthly import monthly_hub_prices
from worldenergydata.australia.sttm_prices import (
    hub_series,
    inspect_sttm_ex_ante_csv,
)

# AEMO STTM INT651 ex ante market price report header, observed 2026-12-25 in
# https://nemweb.com.au/Reports/CURRENT/STTM/Day01.zip
# (member int651_v1_ex_ante_market_price_rpt_1~20261201113229.csv).
HEADER = (
    "gas_date,hub_identifier,hub_name,schedule_identifier,ex_ante_market_price,"
    "administered_price_period,cap_applied,administered_price_cap,schedule_price,"
    "approval_datetime,report_datetime"
)
ROW_A = (
    "02 Jan 2026,AAA,Synthetic hub A,101,1.2345,N,,,,"
    "01 Jan 2026 11:31:21,01 Jan 2026 11:32:29"
)
ROW_B = (
    "01 Jan 2026,AAA,Synthetic hub A,100,2.5000,N,,,,"
    "31 Dec 2025 11:31:08,01 Jan 2026 11:32:29"
)
ROW_C = (
    "02 Jan 2026,BBB,Synthetic hub B,102,3.0000,Y,Y,4.0000,5.0000,"
    "01 Jan 2026 11:31:39,01 Jan 2026 11:32:29"
)


def _raw(*rows, header=HEADER):
    return (header + "\r\n" + "\r\n".join(rows) + "\r\n").encode()


def _inspect(raw):
    # Test-only resource budgets; not engineering acceptance limits.
    return inspect_sttm_ex_ante_csv(raw, max_bytes=max(1, len(raw)), max_rows=10)


def test_values_are_read_literally_without_unit_or_currency_inference():
    report = _inspect(_raw(ROW_A))
    record = report.records[0]
    assert record.gas_date == date(2026, 1, 2)
    assert record.hub_identifier == "AAA"
    assert record.hub_name == "Synthetic hub A"
    assert record.schedule_identifier == "101"
    assert record.ex_ante_market_price == Decimal("1.2345")
    assert record.administered_price_period is False
    assert record.cap_applied is None
    assert record.administered_price_cap is None
    assert record.schedule_price is None
    assert record.approval_datetime == datetime(2026, 1, 1, 11, 31, 21)
    assert record.report_datetime == datetime(2026, 1, 1, 11, 32, 29)
    assert report.units is None
    assert report.currency is None


def test_administered_period_fields_are_kept_not_dropped():
    record = _inspect(_raw(ROW_C)).records[0]
    assert record.administered_price_period is True
    assert record.cap_applied == "Y"
    assert record.administered_price_cap == Decimal("4.0000")
    assert record.schedule_price == Decimal("5.0000")


def test_only_administered_rows_may_lack_a_schedule():
    row = ROW_C.replace("102,3.0000,Y,Y,4.0000,5.0000", ",3.0000,Y,N,,")
    report = _inspect(_raw(row))
    assert report.records[0].schedule_identifier is None
    assert hub_series(report, "BBB") == ((date(2026, 1, 2), Decimal("3.0000")),)
    with pytest.raises(ValueError):
        _inspect(_raw(ROW_A.replace(",101,", ",,")))


@pytest.mark.parametrize("price", ["1_2345", "12.54401", "1e4", "123456789012"])
def test_invalid_source_price_is_refused(price):
    with pytest.raises(ValueError, match="invalid ex_ante_market_price"):
        _inspect(_raw(ROW_A.replace("1.2345", price)))


@pytest.mark.parametrize(
    "fields",
    [
        "Y,X,,",
        "Y,,,",
        "Y,Y,,",
        "Y,Y,4.0000,",
        "Y,Y,,5.0000",
        "Y,N,4.0000,5.0000",
        "N,Y,4.0000,5.0000",
    ],
)
def test_invalid_cap_fields_are_refused(fields):
    with pytest.raises(ValueError, match="cap"):
        _inspect(_raw(ROW_C.replace("Y,Y,4.0000,5.0000", fields)))


def test_single_quoted_hub_shares_series_and_duplicate_key():
    quoted = ROW_B.replace("AAA", "'AAA'")
    report = _inspect(_raw(ROW_A, quoted))
    assert hub_series(report, "AAA") == (
        (date(2026, 1, 1), Decimal("2.5000")),
        (date(2026, 1, 2), Decimal("1.2345")),
    )
    with pytest.raises(ValueError, match="duplicate gas date/hub key"):
        _inspect(_raw(ROW_B, quoted))


# AEMO STTM Reports Specifications v19.1 §§2.1, 2.3 and 5.4.1 (INT651).
@pytest.mark.parametrize(
    "hub", ["AAA\t", "A\x00AA", "AAA\x7f", "AA\u0410", '"AA\r\nA"']
)
def test_malformed_hub_cannot_split_a_two_day_series(hub):
    clean = _inspect(_raw(ROW_A, ROW_B))
    assert len(hub_series(clean, "AAA")) == 2
    # (2.5000 + 1.2345) / 2 = 3.7345 / 2 = 1.86725
    monthly = monthly_hub_prices(clean, "AAA", basis="daily_mean")
    assert monthly.prices == {"2026-01": Decimal("1.86725")}
    with pytest.raises(ValueError, match="hub_identifier"):
        _inspect(_raw(ROW_A, ROW_B.replace("AAA", hub)))


@pytest.mark.parametrize(
    "raw",
    [
        b"\xef\xbb\xbf" + _raw(ROW_A),
        _raw(ROW_A.replace("Synthetic", "Syn\tthetic")),
        _raw(ROW_A.replace("02 Jan", "\u0660\u0662 Jan")),
        _raw(ROW_A.replace("N,,,,", "N,,\t,,")),
    ],
)
def test_printable_ascii_is_required_throughout_the_report(raw):
    with pytest.raises(ValueError):
        _inspect(raw)


def test_single_quoted_literals_are_decoded_before_record_checks():
    plain = _inspect(_raw(ROW_A, ROW_C))
    quoted = _inspect(
        _raw(
            ROW_A.replace(",N,", ",'N',"),
            ROW_C.replace("Synthetic hub B", "'Synthetic hub B'").replace(
                ",Y,Y,", ",'Y','Y',"
            ),
        )
    )
    assert quoted.records == plain.records
    assert quoted.records[0].administered_price_period is False
    assert quoted.records[1].cap_applied == "Y"


@pytest.mark.parametrize("name", ["''", "'   '", "'unclosed", "unopened'"])
def test_empty_or_unbalanced_single_quoted_name_is_refused(name):
    with pytest.raises(ValueError):
        _inspect(_raw(ROW_A.replace("Synthetic hub A", name)))


def test_quoted_names_keep_internal_apostrophes_and_csv_commas():
    first = ROW_A.replace("Synthetic hub A", "'O'Brien'")
    second = ROW_B.replace("Synthetic hub A", '"O\'Brien, East"')
    assert [r.hub_name for r in _inspect(_raw(first, second)).records] == [
        "O'Brien",
        "O'Brien, East",
    ]


@pytest.mark.parametrize("original,limit", [("AAA", 10), ("Synthetic hub A", 255)])
@pytest.mark.parametrize("quote", ["", "'", '"'])
def test_decoded_hub_field_length_limits(original, limit, quote):
    exact = "X" * limit
    row = ROW_A.replace(original, f"{quote}{exact}{quote}")
    record = _inspect(_raw(row)).records[0]
    assert (record.hub_identifier if original == "AAA" else record.hub_name) == exact
    with pytest.raises(ValueError, match="hub"):
        _inspect(_raw(ROW_A.replace(original, f"{quote}{exact}X{quote}")))


@pytest.mark.parametrize("token", ["1.2345", "4.0000", "5.0000"])
@pytest.mark.parametrize("prefix", ["+", "0", "-0"])
def test_price_sign_and_leading_zeroes(token, prefix):
    row = ROW_A if token == "1.2345" else ROW_C
    with pytest.raises(ValueError, match="invalid"):
        _inspect(_raw(row.replace(token, prefix + token)))


def test_fractional_zeroes_and_quoted_numbers_keep_their_scale():
    row = ROW_C.replace("3.0000,Y,Y,4.0000,5.0000", "'0.0001',Y,Y,-0.0001,0.0000")
    record = _inspect(_raw(row)).records[0]
    assert str(record.ex_ante_market_price) == "0.0001"
    assert str(record.administered_price_cap) == "-0.0001"
    assert str(record.schedule_price) == "0.0000"


def test_schedule_cannot_be_padded_with_zeroes():
    with pytest.raises(ValueError, match="schedule identifier"):
        _inspect(_raw(ROW_A.replace(",101,", ",0101,")))


def test_spaces_cannot_stand_in_for_empty_optional_prices():
    with pytest.raises(ValueError, match="cap"):
        _inspect(_raw(ROW_A.replace("N,,,,", "N,, , ,")))


def test_digest_covers_exact_source_bytes_and_readiness_is_explicit():
    raw = _raw(ROW_A, ROW_B)
    report = _inspect(raw)
    assert report.source_sha256 == hashlib.sha256(raw).hexdigest()
    assert report.source_size_bytes == len(raw)
    assert report.economics_status == "NOT_EVALUATED"
    assert {check.name for check in report.economics_checks} == {
        "source_units",
        "reuse_rights",
        "marker_selection",
        "currency_basis",
    }
    assert all(check.status == "NOT_EVALUATED" for check in report.economics_checks)
    assert all(check.reason for check in report.economics_checks)


def test_hub_series_is_sorted_by_gas_date_and_keeps_one_hub():
    report = _inspect(_raw(ROW_A, ROW_C, ROW_B))
    # Source order is retained in records; the series is in gas-date order.
    assert [r.hub_identifier for r in report.records] == ["AAA", "BBB", "AAA"]
    assert hub_series(report, "AAA") == (
        (date(2026, 1, 1), Decimal("2.5000")),
        (date(2026, 1, 2), Decimal("1.2345")),
    )
    assert report.date_range == (date(2026, 1, 1), date(2026, 1, 2))


def test_hub_series_refuses_a_hub_with_no_records():
    report = _inspect(_raw(ROW_A))
    with pytest.raises(ValueError, match="no records for hub"):
        hub_series(report, "SYD")


@pytest.mark.parametrize(
    "rows, message",
    [
        ((ROW_A, ROW_A.replace(",101,", ",109,")), "duplicate gas date/hub key"),
        ((ROW_A.replace("1.2345", "abc"),), "invalid ex_ante_market_price"),
        ((ROW_A.replace("1.2345", "NaN"),), "non-finite ex_ante_market_price"),
        ((ROW_A.replace("1.2345", "Infinity"),), "non-finite ex_ante_market_price"),
        ((ROW_A.replace("1.2345", ""),), "missing record identity, price or date"),
        ((ROW_A.replace(",N,", ",X,"),), "invalid administered_price_period"),
        ((ROW_A.replace("02 Jan 2026", "2026-01-02"),), "invalid source date"),
        ((ROW_A.replace("02 Jan 2026", "31 Feb 2026"),), "invalid source date"),
        ((ROW_A.replace(",101,", ",1x1,"),), "invalid schedule identifier"),
        ((ROW_A + ",extra",), "malformed source row"),
        ((ROW_A.rsplit(",", 1)[0],), "malformed source row"),
    ],
)
def test_malformed_rows_fail_closed(rows, message):
    with pytest.raises(ValueError, match=message):
        _inspect(_raw(*rows))


def test_header_drift_fails_closed():
    renamed = HEADER.replace("ex_ante_market_price", "price")
    with pytest.raises(ValueError, match="unrecognized source header"):
        _inspect(_raw(ROW_A, header=renamed))


def test_entirely_missing_optional_column_is_refused():
    header = HEADER.replace("cap_applied,", "")
    with pytest.raises(ValueError, match="unrecognized source header"):
        _inspect(_raw(ROW_A.replace("N,,,,", "N,,,"), header=header))


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(True),
        np.ma.masked,
        np.ma.array(500, mask=True),
        float("nan"),
        None,
        timedelta(days=1),
        np.timedelta64(500, "s"),
        datetime(2026, 1, 1),
        np.datetime64("2026-01-01"),
        500 + 0j,
        "500",
    ],
)
def test_invalid_csv_and_budget_input_types_are_refused(bad):
    raw = _raw(ROW_A)
    with pytest.raises(ValueError):
        inspect_sttm_ex_ante_csv(bad, max_bytes=len(raw), max_rows=1)
    with pytest.raises(ValueError, match="byte budget must"):
        inspect_sttm_ex_ante_csv(raw, max_bytes=bad, max_rows=1)
    with pytest.raises(ValueError, match="row budget must"):
        inspect_sttm_ex_ante_csv(raw, max_bytes=len(raw), max_rows=bad)


def test_numpy_integer_budgets_accept_the_exact_limits():
    raw = _raw(ROW_A)
    report = inspect_sttm_ex_ante_csv(
        raw, max_bytes=np.uint64(len(raw)), max_rows=np.int32(1)
    )
    assert report.records == _inspect(raw).records


@pytest.mark.parametrize("budget", [0, -1, 1.5, True, None])
def test_resource_budgets_are_required_positive_integers(budget):
    raw = _raw(ROW_A)
    with pytest.raises(ValueError, match="budget must be a positive integer"):
        inspect_sttm_ex_ante_csv(raw, max_bytes=budget, max_rows=10)
    with pytest.raises(ValueError, match="budget must be a positive integer"):
        inspect_sttm_ex_ante_csv(raw, max_bytes=len(raw), max_rows=budget)


def test_budgets_are_enforced():
    raw = _raw(ROW_A, ROW_B)
    with pytest.raises(ValueError, match="source byte budget exceeded"):
        inspect_sttm_ex_ante_csv(raw, max_bytes=len(raw) - 1, max_rows=10)
    with pytest.raises(ValueError, match="source row budget exceeded"):
        inspect_sttm_ex_ante_csv(raw, max_bytes=len(raw), max_rows=1)


def test_non_utf8_bytes_fail_closed():
    with pytest.raises(ValueError, match="not UTF-8 CSV"):
        _inspect(_raw(ROW_A) + b"\xff")
