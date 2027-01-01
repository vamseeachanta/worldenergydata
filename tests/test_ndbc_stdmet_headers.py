# ABOUTME: parse_stdmet_file reads NDBC yearly stdmet files by header (worldenergydata-wiki#10).
# ABOUTME: Excerpts: first lines of station 42001 files, read from ndbc.noaa.gov, 26 Dec 2026.
"""Header-driven reading of NDBC historical stdmet files.

The header changes with the year (worldenergydata-wiki ``wiki/noaa/
ndbc-standard-meteorological.md``, "Fields"): 1976 has 16 columns with no
minute, PTDY or TIDE; 2005 and 2023 have 18 columns with TIDE and no PTDY.
The data lines below are copied from the 42001 yearly files
(``data/historical/stdmet/42001h<year>.txt.gz``). NDBC data are public
domain (NWS disclaimer). The one line marked SYNTHETIC is invented to put a
value in the TIDE column, which is missing in every 42001 line read.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from worldenergydata.metocean.ndbc_analysis import (
    parse_stdmet_file,
    parse_stdmet_line,
    stdmet_columns,
)

H1976 = "YY MM DD hh WD   WSPD GST  WVHT  DPD   APD  MWD  BAR    ATMP  WTMP  DEWP  VIS"
L1976 = "76 01 29 19 338 08.2 99.0 99.00 99.00 99.00 999 1023.8  15.9  20.8  06.4 99.0"
H2005 = "YYYY MM DD hh mm  WD  WSPD GST  WVHT  DPD   APD  MWD  BAR    ATMP  WTMP  DEWP  VIS  TIDE"
L2005 = "2005 01 01 00 00 123  9.4 10.9  2.22  8.33  6.11 100 1020.9  24.2  24.6  20.5 99.0 99.00"
H2023 = "#YY  MM DD hh mm WDIR WSPD GST  WVHT   DPD   APD MWD   PRES  ATMP  WTMP  DEWP  VIS  TIDE"
U2023 = "#yr  mo dy hr mn degT m/s  m/s     m   sec   sec degT   hPa  degC  degC  degC   mi    ft"
L2023 = "2023 01 01 00 00  85  1.6  2.2 99.00 99.00 99.00 999 1015.5  24.8  24.6  24.6 99.0 99.00 "
# SYNTHETIC: the 2005 line with an invented TIDE of 1.23 ft.
L2005_TIDE = L2005[: -len("99.00")] + "1.23"


def _file(tmp_path, *lines):
    path = tmp_path / "42001h.txt"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_1976_file_without_minute_column_is_read(tmp_path):
    records = parse_stdmet_file(_file(tmp_path, H1976, L1976))
    assert len(records) == 1
    rec = records[0]
    assert rec["observation_time"] == datetime(1976, 1, 29, 19, 0)
    assert rec["wdir"] == 338.0
    assert rec["wspd"] == 8.2
    assert rec["pres"] == 1023.8
    assert rec["wtmp"] == 20.8
    assert rec["dewp"] == 6.4
    assert rec["ptdy"] is None and rec["tide"] is None


def test_2005_tide_column_is_tide_not_ptdy(tmp_path):
    rec = parse_stdmet_file(_file(tmp_path, H2005, L2005_TIDE))[0]
    assert rec["tide"] == 1.23
    assert rec["ptdy"] is None


def test_2005_file_fields_by_name(tmp_path):
    rec = parse_stdmet_file(_file(tmp_path, H2005, L2005))[0]
    assert rec["observation_time"] == datetime(2005, 1, 1, 0, 0)
    assert (rec["wdir"], rec["hs"], rec["dpd"], rec["mwd"], rec["pres"]) == (
        123.0,
        2.22,
        8.33,
        100.0,
        1020.9,
    )
    assert rec["tide"] is None  # 99.00 is the missing-value token


def test_2023_file_skips_the_units_line(tmp_path):
    records = parse_stdmet_file(_file(tmp_path, H2023, U2023, L2023))
    assert len(records) == 1
    rec = records[0]
    assert rec["observation_time"] == datetime(2023, 1, 1, 0, 0)
    assert (rec["wdir"], rec["wspd"], rec["pres"], rec["dewp"]) == (
        85.0,
        1.6,
        1015.5,
        24.6,
    )
    assert rec["hs"] is None and rec["ptdy"] is None


def test_stdmet_columns_names_each_header_variant():
    assert stdmet_columns(H1976)[:5] == ["year", "month", "day", "hour", "wdir"]
    assert stdmet_columns(H2005)[-2:] == ["vis", "tide"]
    assert stdmet_columns(H2023) == stdmet_columns(H2005)
    assert stdmet_columns(U2023) is None
    assert stdmet_columns(L2005) is None


def test_line_with_columns_refuses_a_token_count_mismatch():
    with pytest.raises(ValueError, match="18 columns"):
        parse_stdmet_line(L1976, columns=stdmet_columns(H2005))


def test_line_without_columns_keeps_the_19_column_realtime_layout():
    realtime = "2024 01 15 12 00 180 5.0 7.0 1.5 8.0 6.0 190 1013.0 20.0 21.0 15.0 10.0 -1.2 0.5"
    rec = parse_stdmet_line(realtime)
    assert rec["ptdy"] == -1.2 and rec["tide"] == 0.5
