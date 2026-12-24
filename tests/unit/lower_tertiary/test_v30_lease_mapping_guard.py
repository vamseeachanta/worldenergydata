"""Canonical V30 OGOR path: no silent misattribution or invented zeros (#875).

B12 in #875: the lease-to-development mapping was an unguarded ``dict(zip())``.
A lease listed under two developments went to whichever came last, and a lease
with no development name had its rows dropped by the groupby. Separately, an
oil volume that could not be read (for example "1,234") became 0 bbl.
"""

from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest

from worldenergydata.lower_tertiary import v30_reproducer as v30


def ogor(lease, oil, period=202401, interval="S01"):
    return pd.DataFrame(
        {
            "LEASE_NUMBER": [lease],
            "PRODUCT_CODE": ["O"],
            "MON_O_PROD_VOL": [oil],
            "date": [pd.Timestamp(f"{str(period)[:4]}-{str(period)[4:]}-01")],
        }
    )


def two_leases():
    return pd.concat([ogor("G00001", 10.0), ogor("G00002", 5.0)], ignore_index=True)


def test_lease_under_two_developments_raises():
    leases = pd.DataFrame(
        {"LEASE_NUM": ["G00001", "G00002", "G00001"], "DEV_NAME": ["A", "A", "B"]}
    )
    # Before the fix: {"A": 5, "B": 10}, G00001 silently moved to B.
    with pytest.raises(ValueError, match="G00001.*A.*B"):
        v30.aggregate_production_by_development(two_leases(), leases)


@pytest.mark.parametrize("missing", [None, np.nan, pd.NA, "", "  "])
def test_lease_without_development_name_raises(missing):
    leases = pd.DataFrame(
        {"LEASE_NUM": ["G00001", "G00002"], "DEV_NAME": ["A", missing]}
    )
    # Before the fix: a null name gave {"A": 10} and lost the 5 bbl on G00002;
    # "" or "  " kept the 5 bbl under an unnamed development.
    with pytest.raises(ValueError, match="G00002"):
        v30.aggregate_production_by_development(two_leases(), leases)


def test_missing_development_column_raises():
    leases = pd.DataFrame({"LEASE_NUM": ["G00001"]})
    with pytest.raises(ValueError, match="DEV_NAME"):
        v30.aggregate_production_by_development(two_leases(), leases)


def test_repeated_identical_mapping_and_int32_volumes_still_aggregate():
    """Control: a lease listed twice under the same development is one lease."""
    leases = pd.DataFrame(
        {"LEASE_NUM": ["G00001", "G00002", "G00001"], "DEV_NAME": ["A", "A", "A"]}
    )
    data = two_leases()
    data["MON_O_PROD_VOL"] = data["MON_O_PROD_VOL"].astype(np.int32)
    result = v30.aggregate_production_by_development(data, leases)
    assert list(result) == ["A"]
    assert result["A"].oil_bbl.tolist() == [15]


def _archive(root, oil_values):
    rows = []
    for i, oil in enumerate(oil_values):
        r = [
            "G00001",
            "A",
            "202401",
            "10",
            "O",
            oil,
            "0",
            "0",
            "123456789012",
            "08",
            "AA 001",
            "00001",
            "Synthetic",
            "AA001",
            "0",
            f"S0{i}",
            "",
            "",
            "",
        ]
        rows.append(",".join(r))
    with ZipFile(root / "ogora2024delimit.zip", "w") as output:
        output.writestr("ogora2024delimit.txt", "\n".join(rows) + "\n")


@pytest.mark.parametrize(
    "bad",
    # NULL, NaN, none and <NA> were read as missing (pandas NA rules or the
    # old exemption list) and '"1""2"' (text 1"2) lost its quote to give 12.
    ['"1,234"', "abc", "inf", "-inf", "NULL", "NaN", "none", "<NA>", '"1""2"'],
)
def test_unreadable_oil_volume_raises(tmp_path, monkeypatch, bad):
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", bad])
    # Before #2640: 10 + 0 = 10 bbl for "1,234", abc, NULL, NaN, none and <NA>;
    # 10 + inf = inf and 10 - inf = -inf; 10 + 12 = 22 bbl for 1"2.
    with pytest.raises(ValueError, match="MON_O_PROD_VOL"):
        v30.load_ogor_production(2024, 2024)


def test_blank_oil_volume_stays_zero(tmp_path, monkeypatch):
    """Control: a blank volume on an OGOR-A row means no oil reported."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", "", '"7"'])
    data = v30.load_ogor_production(2024, 2024)
    assert data.MON_O_PROD_VOL.tolist() == [10.0, 0.0, 7.0]


def test_padded_blank_and_integer_oil_volumes(tmp_path, monkeypatch):
    """Control: spaces around a value or a blank are trimmed; integers stay int64."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, [" 10 ", "7"])
    data = v30.load_ogor_production(2024, 2024)
    assert data.MON_O_PROD_VOL.tolist() == [10, 7]
    assert data.MON_O_PROD_VOL.dtype == np.int64
    _archive(tmp_path, ["10", "   "])
    assert v30.load_ogor_production(2024, 2024).MON_O_PROD_VOL.tolist() == [10.0, 0.0]


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        # Text after a closing quote: pandas read "1"2 as 12, total 10 + 12 = 22.
        ('"1"2', "malformed"),
        # NUL inside the field: pandas stopped at it, 1 and then 0 bbl,
        # totals 10 + 1 = 11 and 10 + 0 = 10.
        ("1\x002", "NUL"),
        ("\x0012", "NUL"),
    ],
)
def test_malformed_oil_field_raises(tmp_path, monkeypatch, bad, message):
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", bad])
    with pytest.raises(ValueError, match=f"line 2.*{message}"):
        v30.load_ogor_production(2024, 2024)


def test_record_without_oil_field_raises(tmp_path, monkeypatch):
    """A row cut before the sixth field is not a blank oil field."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10"])
    with ZipFile(tmp_path / "ogora2024delimit.zip", "a") as output:
        output.writestr("part2.txt", "G00001,A,202401,10,O\n")
    # Before: pandas padded the row and A totalled 10 + 0 = 10 bbl.
    with pytest.raises(ValueError, match="part2.txt line 1.*5 fields, expected 19"):
        v30.load_ogor_production(2024, 2024)


def test_unquoted_thousands_separator_raises(tmp_path, monkeypatch):
    """2,345 unquoted adds a 20th field; pandas shifted every column."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["2,345", "1,234"])
    # Before: lease read as "A", oil 345 + 234 = 579 bbl, and the development
    # aggregate was {} (2,345 + 1,234 = 3,579 bbl lost).
    with pytest.raises(ValueError, match="line 1.*20 fields, expected 19"):
        v30.load_ogor_production(2024, 2024)


def test_blank_lines_and_crlf_still_load(tmp_path, monkeypatch):
    """Control: blank lines are skipped and CRLF endings read as before."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", "", '"7"'])
    path = tmp_path / "ogora2024delimit.zip"
    with ZipFile(path) as source:
        text = source.read("ogora2024delimit.txt").decode()
    with ZipFile(path, "w") as output:
        output.writestr("ogora2024delimit.txt", "\r\n" + text.replace("\n", "\r\n\r\n"))
    data = v30.load_ogor_production(2024, 2024)
    # 10 + 0 + 7 = 17 bbl, blank oil still 0.
    assert data.MON_O_PROD_VOL.tolist() == [10.0, 0.0, 7.0]
    assert data.MON_O_PROD_VOL.sum() == 17.0
    assert data.LEASE_NUMBER.unique().tolist() == ["G00001"]


def test_oil_column_missing_from_every_record_raises(tmp_path, monkeypatch):
    """A file one column short throughout: pandas would read gas as oil."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10"])
    path = tmp_path / "ogora2024delimit.zip"
    with ZipFile(path) as source:
        lines = source.read("ogora2024delimit.txt").decode().splitlines()
    cut = [",".join(line.split(",")[:5] + line.split(",")[6:]) for line in lines]
    with ZipFile(path, "w") as output:
        output.writestr("ogora2024delimit.txt", "\n".join(cut) + "\n")
    # Before: oil read the gas column, 0 bbl instead of the row's 10 bbl.
    with pytest.raises(ValueError, match="line 1.*18 fields, expected 19"):
        v30.load_ogor_production(2024, 2024)


def _rewrite(root, edit):
    """Apply ``edit`` to the archive's TXT member text and write it back."""
    path = root / "ogora2024delimit.zip"
    with ZipFile(path) as source:
        text = source.read("ogora2024delimit.txt").decode("utf-8")
    with ZipFile(path, "w") as output:
        output.writestr("ogora2024delimit.txt", edit(text).encode("utf-8"))


def _total_a(data):
    leases = pd.DataFrame({"LEASE_NUM": ["G00001"], "DEV_NAME": ["A"]})
    result = v30.aggregate_production_by_development(data, leases)
    return {dev: frame.oil_bbl.sum() for dev, frame in result.items()}


@pytest.mark.parametrize(
    "start",
    [
        # pandas dropped the mark and joined the trailing 1: lease G00001,
        # A = 10 bbl, from a record the strict reader saw as 19 plain fields.
        '\ufeff"G0000"1',
        # pandas read "G00001,A" as one lease field: 18 fields, gas 0 became
        # oil, A = {} instead of 10 bbl.
        '\ufeff"G00001,A"',
    ],
)
def test_byte_order_mark_does_not_hide_malformed_first_field(
    tmp_path, monkeypatch, start
):
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10"])
    old = "G00001" if start.endswith("1") else "G00001,A"
    _rewrite(tmp_path, lambda text: text.replace(old, start, 1))
    with pytest.raises(ValueError, match="line 1"):
        v30.load_ogor_production(2024, 2024)


def test_byte_order_mark_with_valid_quoted_lease_still_loads(tmp_path, monkeypatch):
    """Control: a mark before a well-formed quoted lease is only an encoding mark."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", "7"])
    _rewrite(tmp_path, lambda text: "\ufeff" + text.replace("G00001", '"G00001"', 1))
    data = v30.load_ogor_production(2024, 2024)
    assert data.LEASE_NUMBER.tolist() == ["G00001", "G00001"]
    # 10 + 7 = 17 bbl under A.
    assert _total_a(data) == {"A": 17.0}


def test_shifted_record_with_nineteen_fields_raises(tmp_path, monkeypatch):
    """2,345 unquoted plus a lost trailing comma: 19 + 1 - 1 = 19 fields."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", "2,345"])
    _rewrite(tmp_path, lambda text: text[:-2] + "\n")
    # Before: oil [10, 2], A = 10 + 2 = 12 bbl (intended 10 + 2,345 = 2,355),
    # 345 in gas and the API number 123456789012 in the 2-character status.
    with pytest.raises(ValueError, match="line 2.*WELL_STAT_CD.*12 characters"):
        v30.load_ogor_production(2024, 2024)


@pytest.mark.parametrize(
    ("column", "index", "value"),
    [
        ("PRODUCTION_DATE", 2, "2024011"),
        ("DAYS_ON_PROD", 3, "100"),
        ("PRODUCT_CODE", 4, "OO"),
        ("PROD_INTERVAL_CD", 15, "S001"),
    ],
)
def test_overwide_code_field_raises(tmp_path, monkeypatch, column, index, value):
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10"])

    def widen(text):
        fields = text.rstrip("\n").split(",")
        fields[index] = value
        return ",".join(fields) + "\n"

    _rewrite(tmp_path, widen)
    with pytest.raises(ValueError, match=f"line 1.*{column}"):
        v30.load_ogor_production(2024, 2024)


def test_quoted_operator_name_with_comma_and_padded_codes_still_load(
    tmp_path, monkeypatch
):
    """Control: a quoted comma is one field; spaces around a code are padding."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", "2345"])
    _rewrite(
        tmp_path,
        lambda text: text.replace("Synthetic", '"Synthetic, Inc."').replace(
            ",08,", ", 08 ,"
        ),
    )
    data = v30.load_ogor_production(2024, 2024)
    assert data.SORT_NAME.tolist() == ["Synthetic, Inc.", "Synthetic, Inc."]
    # 10 + 2,345 = 2,355 bbl under A.
    assert _total_a(data) == {"A": 2355.0}


def _on_line_2(change):
    """Apply ``change`` to line 2 only, keeping its newline."""

    def edit(text):
        lines = text.split("\n")
        lines[1] = change(lines[1])
        return "\n".join(lines)

    return edit


def _join_water_to_api(line):
    assert ",0,123456789012," in line
    return line.replace(",0,123456789012,", ",0123456789012,", 1)


def _blank_api_and_drop_final_comma(line):
    assert line.count("123456789012") == 1 and line.endswith(",")
    return line.replace("123456789012", "", 1)[:-1]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        # Water joined to the API number. Raw API "0123456789012" has
        # 1 + 12 = 13 digits; pandas read it as a number and dropped the
        # leading zero. Status stayed 08.
        (_join_water_to_api, "API_WELL_NUMBER '0123456789012' is 13 characters"),
        # Blank API number and a lost final comma. Status is blank, and
        # "Synthetic" (9 characters) lands in BOEM_FIELD.
        (_blank_api_and_drop_final_comma, "BOEM_FIELD 'Synthetic' is 9 characters"),
    ],
)
def test_shifted_record_past_status_check_raises(
    tmp_path, monkeypatch, change, message
):
    """2,345 unquoted plus one lost separator: 19 + 1 - 1 = 19 fields."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", "2,345"])
    _rewrite(tmp_path, _on_line_2(change))
    # Before: oil [10, 2], gas [0, 345], A = 10 + 2 = 12 bbl instead of
    # 10 + 2,345 = 2,355 (a difference of 2,343 bbl).
    with pytest.raises(ValueError, match=f"line 2: {message}"):
        v30.load_ogor_production(2024, 2024)


def _shorter_operator_blank_api(line):
    return _blank_api_and_drop_final_comma(line).replace("Synthetic", "Test Oil")


def _oil_digits_joined_to_gas(line):
    assert line.count("345,0,0,") == 1
    return line.replace("345,0,0,", "3451234567,0,", 1)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        # #2645 r3 point 1: as the blank-API shift above, but the operator
        # name "Test Oil" fits BOEM_FIELD (4 + 1 + 3 = 8). Block "AA 001"
        # (6 characters) lands in OPERATOR_NUM, which allows 5.
        (_shorter_operator_blank_api, "OPERATOR_NUM 'AA 001' is 6 characters"),
        # #2645 r3 point 2: the separator after the oil digits 345 is lost and
        # they join gas 1234567: 345 x 10^7 + 1,234,567 = 3,451,234,567
        # (10 digits; BSEE allows 9).
        (_oil_digits_joined_to_gas, "MON_G_PROD_VOL '3451234567' is 10 characters"),
    ],
)
def test_shifted_record_with_fitting_codes_raises(
    tmp_path, monkeypatch, change, message
):
    """2,345 unquoted plus one lost separator: 19 + 1 - 1 = 19 fields."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", "2,345"])
    _rewrite(tmp_path, _on_line_2(change))
    # Before: oil [10, 2], A = 10 + 2 = 12 bbl instead of 2,355 (2,343 short).
    with pytest.raises(ValueError, match=f"line 2: {message}"):
        v30.load_ogor_production(2024, 2024)


@pytest.mark.parametrize(
    "change",
    [
        lambda s: s.replace("Synthetic", "Test Oil").replace("123456789012", ""),
        lambda s: s.replace("2345,0,0,", "2345,1234567,0,"),
    ],
    ids=["short-operator-blank-api", "seven-digit-gas"],
)
def test_aligned_short_operator_and_wide_gas_still_load(tmp_path, monkeypatch, change):
    """Controls for r3: the same values, separators intact."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", "2345"])
    _rewrite(tmp_path, _on_line_2(change))
    data = v30.load_ogor_production(2024, 2024)
    assert data.MON_O_PROD_VOL.tolist() == [10.0, 2345.0]
    # 10 + 2,345 = 2,355 bbl under A.
    assert _total_a(data) == {"A": 2355.0}


# The five widths added in a9a6c760 to fix the #2645 r1 points (first seen by
# the second reader in the r2 diff), set explicitly so this test does not
# depend on which other widths the table holds.
_R1_WIDTHS = {
    2: ("PRODUCTION_DATE", 6),
    3: ("DAYS_ON_PROD", 2),
    4: ("PRODUCT_CODE", 1),
    9: ("WELL_STAT_CD", 2),
    15: ("PROD_INTERVAL_CD", 3),
}


@pytest.mark.parametrize(
    "change",
    [
        _join_water_to_api,
        _blank_api_and_drop_final_comma,
        _shorter_operator_blank_api,
        _oil_digits_joined_to_gas,
        lambda s: _shorter_operator_blank_api(s).replace("AA 001", "MC807"),
    ],
    ids=["water-api", "blank-api", "short-operator", "gas-join", "five-char-block"],
)
def test_shifted_records_loaded_before_width_checks(tmp_path, monkeypatch, change):
    """Show what pandas made of each shifted row with only the r1 widths."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    monkeypatch.setattr(v30, "_OGOR_CODE_WIDTHS", _R1_WIDTHS)
    # r4 point 2 added a numeric check; switch it off to show the old result.
    monkeypatch.setattr(v30, "_OGOR_NUMERIC_FIELDS", {})
    _archive(tmp_path, ["10", "2,345"])
    _rewrite(tmp_path, _on_line_2(change))
    data = v30.load_ogor_production(2024, 2024)
    assert data.MON_O_PROD_VOL.tolist() == [10.0, 2.0]
    assert _total_a(data) == {"A": 12.0}


def test_every_ogor_field_has_a_width():
    """All 19 raw fields are checked, each against one BSEE width."""
    assert sorted(v30._OGOR_CODE_WIDTHS) == list(range(19))
    assert sum(width for _, width in v30._OGOR_CODE_WIDTHS.values()) == 161


@pytest.mark.parametrize("field", ["GB123456", '"MC 807  "', " MC807 ", "NaN", ""])
def test_full_width_api_and_field_code_still_load(tmp_path, monkeypatch, field):
    """Control: 12-digit API and up to 8 characters of field code are valid."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", "2345"])
    _rewrite(tmp_path, lambda text: text.replace(",AA001,", f",{field},"))
    data = v30.load_ogor_production(2024, 2024)
    # 10 + 2,345 = 2,355 bbl under A.
    assert _total_a(data) == {"A": 2355.0}


def test_stray_quote_in_lease_raises(tmp_path, monkeypatch):
    """#2645 r4 point 1: an unquoted G0000"1 is malformed CSV (RFC 4180 2.5)."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10"])
    _rewrite(tmp_path, lambda s: s + s.replace("G00001", 'G0000"1'))
    # Before: the duplicate check saw two leases (G00001, G0000"1), the later
    # quote strip made both G00001 and A = 10 + 10 = 20 bbl.
    with pytest.raises(ValueError, match="line 2: LEASE_NUMBER 'G0000\"1' has a quote"):
        v30.load_ogor_production(2024, 2024)


@pytest.mark.parametrize(
    "copy", ['"G00001"', "G00001"], ids=["quoted-lease", "unchanged"]
)
def test_quoted_or_repeated_lease_is_one_duplicate(tmp_path, monkeypatch, copy):
    """Control: a valid quoted copy of the record is the same record."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10"])
    _rewrite(tmp_path, lambda s: s + s.replace("G00001", copy))
    data = v30.load_ogor_production(2024, 2024)
    assert data.attrs["duplicate_rows_dropped"] == 1
    # One copy dropped: A = 10 bbl.
    assert _total_a(data) == {"A": 10.0}


def test_shifted_record_with_text_injection_volume_raises(tmp_path, monkeypatch):
    """#2645 r4 point 2: block MC807 fits OPERATOR_NUM (5 characters)."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", "2,345"])
    _rewrite(
        tmp_path,
        _on_line_2(lambda s: _shorter_operator_blank_api(s).replace("AA 001", "MC807")),
    )
    # Before: every width fitted; oil [10, 2], gas [0, 345], A = 12 bbl
    # instead of 10 + 2,345 = 2,355 (2,343 short). Field code AA001 lands in
    # INJECTION_VOLUME, a number in the BSEE layout.
    with pytest.raises(
        ValueError, match="line 2: INJECTION_VOLUME 'AA001' is not a number"
    ):
        v30.load_ogor_production(2024, 2024)


def test_aligned_record_with_five_character_block_still_loads(tmp_path, monkeypatch):
    """Control for r4 point 2: the same values, separators intact."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", "2345"])
    _rewrite(
        tmp_path,
        _on_line_2(
            lambda s: s.replace("Synthetic", "Test Oil")
            .replace("123456789012", "")
            .replace("AA 001", "MC807")
        ),
    )
    data = v30.load_ogor_production(2024, 2024)
    # 10 + 2,345 = 2,355 bbl under A.
    assert _total_a(data) == {"A": 2355.0}


@pytest.mark.parametrize("value", ["", "   ", "0", " 12 ", '"7"', "1.5"])
def test_blank_or_numeric_injection_volume_still_loads(tmp_path, monkeypatch, value):
    """Control: blank, padded, quoted and decimal injection volumes are valid."""
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10", "2345"])
    _rewrite(tmp_path, lambda s: s.replace(",AA001,0,", f",AA001,{value},"))
    assert _total_a(v30.load_ogor_production(2024, 2024)) == {"A": 2355.0}


@pytest.mark.parametrize("value", ["NaN", "abc", "1,2", "inf"])
def test_nonnumeric_injection_volume_raises(tmp_path, monkeypatch, value):
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10"])
    quoted = f'"{value}"' if "," in value else value
    _rewrite(tmp_path, lambda s: s.replace(",AA001,0,", f",AA001,{quoted},"))
    with pytest.raises(ValueError, match="line 1: INJECTION_VOLUME"):
        v30.load_ogor_production(2024, 2024)


@pytest.mark.parametrize(
    ("column", "old"), [("MON_G_PROD_VOL", ",O,10,0,"), ("MON_WTR_PROD_VOL", ",0,0,1")]
)
@pytest.mark.parametrize("value", ["MC807", "NaN"])
def test_text_gas_or_water_volume_raises(tmp_path, monkeypatch, column, old, value):
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10"])
    if column == "MON_G_PROD_VOL":
        new = f",O,10,{value},"
    else:
        new = f",0,{value},1"
    _rewrite(tmp_path, lambda s: s.replace(old, new, 1))
    with pytest.raises(ValueError, match=f"line 1: {column} '{value}' is not a number"):
        v30.load_ogor_production(2024, 2024)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("G00001", " G00001"),
        ("G00001", "G00001 "),
        ("G00001", "g00001"),
        ("G00001", "G0000 1"),
        (",O,", ",o,"),
        (",O,", ", O,"),
        (",08,", ",08 ,"),
    ],
    ids=[
        "lead-space",
        "trail-space",
        "lower",
        "inner-space",
        "product-lower",
        "product-space",
        "status-space",
    ],
)
def test_padded_or_lowercase_copy_is_one_duplicate(tmp_path, monkeypatch, old, new):
    """#2645 r5 point 1: a copy that differs only in padding or case is a copy.

    Before: the duplicate check ran on the raw codes and saw two keys; the
    later strip and uppercase made the rows identical, so A = 10 + 10 = 20
    bbl. The status code is not a key field, so its padded copy shared the
    key, differed in WELL_STAT_CD and raised DuplicateProductionError.
    """
    monkeypatch.setattr(v30, "OGOR_ZIP_DIR", tmp_path)
    _archive(tmp_path, ["10"])
    _rewrite(tmp_path, lambda s: s + s.replace(old, new, 1))
    data = v30.load_ogor_production(2024, 2024)
    assert data.attrs["duplicate_rows_dropped"] == 1
    assert len(data) == 1
    assert data["LEASE_NUMBER"].tolist() == ["G00001"]
    assert data["PRODUCT_CODE"].tolist() == ["O"]
    # WELL_STAT_CD is not asserted: pandas reads 08 as the number 8 (base
    # behaviour, which the classifier's '1' test relies on).
    # One copy dropped: A = 10 bbl.
    assert _total_a(data) == {"A": 10.0}
