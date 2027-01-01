# ABOUTME: Joins BSEE investigated incidents to the structures standing on their block (issue 2660).
# ABOUTME: Covers a known structure's type, unknown facilities, dates, mixed blocks and coverage.

import numpy as np
import pandas as pd
import pytest

from worldenergydata.hse import incident_facility_type as ift

# Synthetic rows in the BSEE file layouts; types follow issue 776's crosswalk.
STRUCTURES = pd.DataFrame(
    {
        "AREA_CODE": ["GC", "SS", "MC", "MC", "HI", "EW"],
        "BLOCK_NUMBER": ["  645", "   69", "  807", "  807", "A 474", "  910"],
        "STRUC_TYPE_CODE": ["SPAR", "CAIS", "TLP", "SEMI", "FPSO", "MOPU"],
        "INSTALL_DATE": [
            "1/1/2004",
            "1/1/1984",
            "1/1/1990",
            "1/1/2010",
            "1/1/2000",
            "1/1/1990",
        ],
        "REMOVAL_DATE": ["", "1/6/2019", "", "", "", ""],
    }
)


def incidents(*rows):
    return pd.DataFrame(rows, columns=["DATE_OCCURRED", "AREA_BLOCK"])


@pytest.mark.parametrize(
    "code,expected",
    [
        ("FIXED", "dry"),
        ("CAIS", "dry"),
        ("WP", "dry"),
        ("CT", "dry"),
        ("TLP", "dry"),
        ("MTLP", "dry"),
        ("SPAR", "dry"),
        ("SEMI", "wet"),
        ("FPSO", "wet"),
        ("MOPU", "other"),
        ("", "other"),
        (None, "other"),
        (np.nan, "other"),
    ],
)
def test_tree_type_follows_issue_776_crosswalk(code, expected):
    assert ift.tree_type_of(code) == expected


@pytest.mark.parametrize(
    "text,key",
    [
        ("SS 069", "SS 69"),
        ("HI A474", "HI A474"),
        ("HI A-474", "HI A474"),
        ("HI 474", "HI 474"),
        ("EI 128A", "EI 128"),
        ("Not Applicable", ""),
        ("", ""),
        (None, ""),
        (np.nan, ""),
        (np.int32(5), ""),
    ],
)
def test_block_key_keeps_the_addition(text, key):
    assert ift.block_key(text) == key


def test_known_structure_gives_its_type():
    out = ift.type_incidents(incidents(("6/1/2010", "GC 645")), STRUCTURES)
    assert out.loc[0, ["tree_type", "basis", "n_structures"]].tolist() == [
        "dry",
        "structures",
        1,
    ]


def test_unknown_facility_stays_unknown():
    out = ift.type_incidents(
        incidents(
            ("6/1/2010", "KC 102"), ("6/1/2010", "Not Applicable"), (None, "GC 645")
        ),
        STRUCTURES,
    )
    assert out["tree_type"].tolist() == ["unknown"] * 3
    assert out["basis"].tolist() == ["no_structure", "no_block", "no_date"]


def test_structure_must_be_standing_on_the_incident_date():
    """SS 69 caisson: installed 1984, removed 6 Jan 2019; GC 645 spar installed 2004."""
    out = ift.type_incidents(
        incidents(("6/1/2010", "SS 69"), ("6/1/2020", "SS 69"), ("6/1/2003", "GC 645")),
        STRUCTURES,
    )
    assert out["tree_type"].tolist() == ["dry", "unknown", "unknown"]


def test_removal_day_counts_until_the_next_calendar_day():
    """Synthetic incident times, using BSEE's BA A 19 structure (accessed 2027-01-01).

    https://www.data.bsee.gov/Platform/PlatformStructures/Default.aspx
    Removal was September 13, 2016. The later site clearance date is irrelevant.
    """
    structure = pd.DataFrame(
        {
            "AREA_CODE": ["BA"],
            "BLOCK_NUMBER": ["A 19"],
            "STRUC_TYPE_CODE": ["FIXED"],
            "INSTALL_DATE": ["6/28/2001"],
            "REMOVAL_DATE": ["9/13/2016"],
        }
    )
    out = ift.type_incidents(
        incidents(("9/13/2016 23:59", "BA A19"), ("9/14/2016 00:00", "BA A19")),
        structure,
    )
    assert out["tree_type"].tolist() == ["dry", "unknown"]
    assert ift.coverage_by_year(out).loc[0, "typed_share"] == 0.5


def test_mixed_block_and_addition_and_other():
    """MC 807: TLP alone before 2010, TLP + semi after. HI A474 is not HI 474."""
    out = ift.type_incidents(
        incidents(
            ("6/1/2005", "MC 807"),
            ("6/1/2015", "MC 807"),
            ("6/1/2015", "HI A474"),
            ("6/1/2015", "HI 474"),
            ("6/1/2015", "EW 910"),
        ),
        STRUCTURES,
    )
    assert out["tree_type"].tolist() == ["dry", "unknown", "wet", "unknown", "other"]
    assert out.loc[1, "basis"] == "mixed"


def test_numpy_int_block_numbers_and_all_nan_removal():
    st = STRUCTURES.iloc[:1].assign(
        BLOCK_NUMBER=np.array([645], dtype=np.int32), REMOVAL_DATE=np.nan
    )
    out = ift.type_incidents(incidents(("6/1/2010", "GC 645")), st)
    assert out.loc[0, "tree_type"] == "dry"


def test_missing_install_date_is_not_standing():
    st = STRUCTURES.iloc[:1].assign(INSTALL_DATE=np.nan)
    out = ift.type_incidents(incidents(("6/1/2010", "GC 645")), st)
    assert out.loc[0, "basis"] == "no_structure"


@pytest.mark.parametrize("drop", ["AREA_BLOCK", "DATE_OCCURRED"])
def test_fully_missing_incident_column_is_named(drop):
    with pytest.raises(ValueError, match=drop):
        ift.type_incidents(
            incidents(("6/1/2010", "GC 645")).drop(columns=drop), STRUCTURES
        )


def test_fully_missing_structure_column_is_named():
    with pytest.raises(ValueError, match="REMOVAL_DATE"):
        ift.type_incidents(
            incidents(("6/1/2010", "GC 645")), STRUCTURES.drop(columns="REMOVAL_DATE")
        )


def test_coverage_by_year_hand_count():
    """2010: dry + unknown -> typed 1/2. 2015: wet -> 1/1. No date -> year unknown, 0/1."""
    typed = ift.type_incidents(
        incidents(
            ("6/1/2010", "GC 645"),
            ("6/1/2010", "KC 1"),
            ("6/1/2015", "HI A474"),
            (None, "GC 645"),
        ),
        STRUCTURES,
    )
    cov = ift.coverage_by_year(typed).set_index("year")
    assert cov.loc[
        "2010", ["dry", "wet", "other", "unknown", "incidents"]
    ].tolist() == [1, 0, 0, 1, 2]
    assert cov.loc["2010", "typed_share"] == 0.5
    assert cov.loc["2015", "typed_share"] == 1.0
    assert cov.loc["unknown", ["unknown", "typed_share"]].tolist() == [1, 0.0]
