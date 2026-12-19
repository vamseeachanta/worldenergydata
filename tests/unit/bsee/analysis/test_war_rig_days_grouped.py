"""The grouped interval merge must agree with :func:`union_days`, group by group."""

import random

import numpy as np
import pandas as pd
import pytest

from worldenergydata.bsee.analysis import war_rig_days
from worldenergydata.bsee.analysis.war_rig_days import (
    BASIS_DRL_COM,
    BASIS_METHOD_1,
    DEFAULT_PHASES,
    STATUS_COVERED,
    STATUS_COVERED_UNATTRIBUTED,
    STATUS_NO_ACTIVITY_CODED,
    rig_days_by_bore,
    rig_days_by_well,
    union_days,
)

CODES = ["DRL", " drl ", "COM", "PND", "TA", "PA", "ST", "WO", "", None, np.nan]
RIGS = ["ENSCO 1", " ensco 1 ", "Ensco 1", "NOBLE 2", "", "  ", None, np.nan]
WEIGHTS = [9.5, "10.25", 0, -1, "bad", None, np.nan, float("inf")]


def _war(seed: int, rows: int = 600) -> pd.DataFrame:
    """Overlapping, adjacent, gapped, reversed, long and undated weeks, unsorted."""
    rng = random.Random(seed)
    records = []
    for _ in range(rows):
        start = pd.Timestamp("2010-01-01") + pd.Timedelta(days=rng.randrange(700))
        end = start + pd.Timedelta(days=rng.choice([-3, 0, 0, 5, 6, 6, 6, 13, 200]))
        records.append(
            {
                "API_WELL_NUMBER": f"60812400{rng.randrange(20):02d}{rng.choice(['00', '01', '02'])}",
                "WAR_START_DT": rng.choice(
                    [f"{start:%Y-%m-%d} 00:01:00", None]
                    if rng.random() < 0.05
                    else [f"{start:%Y-%m-%d} 00:01:00"]
                ),
                "WAR_END_DT": f"{end:%Y-%m-%d} 23:59:00",
                "WELL_ACTIVITY_CD": rng.choice(CODES),
                "RIG_NAME": rng.choice(RIGS),
                "DRILL_FLUID_WGT": rng.choice(WEIGHTS),
            }
        )
    return pd.DataFrame(records)


def _clean(war: pd.DataFrame) -> list[dict]:
    """Usable weeks, read row by row with no grouping code from the module."""
    rows = []
    for row in war.to_dict("records"):
        start, end = pd.Timestamp(row["WAR_START_DT"]), pd.Timestamp(row["WAR_END_DT"])
        if pd.isna(start) or end < start:
            continue
        code = row["WELL_ACTIVITY_CD"]
        rig = row["RIG_NAME"]
        rows.append(
            {
                "bore": row["API_WELL_NUMBER"],
                "span": (start, end),
                "code": code.strip().upper() or None if isinstance(code, str) else None,
                "rig": rig.strip() or None if isinstance(rig, str) else None,
                "weight": row["DRILL_FLUID_WGT"],
            }
        )
    return rows


def _expected_days(rows, codes):
    spans = [r["span"] for r in rows if r["code"] in codes]
    return (
        (union_days(spans), STATUS_COVERED)
        if spans
        else (None, STATUS_NO_ACTIVITY_CODED)
    )


def _or_none(value):
    return None if pd.isna(value) else value


@pytest.mark.parametrize("basis", [BASIS_DRL_COM, BASIS_METHOD_1])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_bore_frame_matches_a_row_by_row_reference(seed, basis):
    war = _war(seed)
    clean = _clean(war)
    frame = rig_days_by_bore(war, basis=basis)
    assert list(frame["api12"]) == sorted({r["bore"] for r in clean})

    for got in frame.to_dict("records"):
        rows = [r for r in clean if r["bore"] == got["api12"]]
        assert got["war_weeks"] == len(rows)
        assert got["war_days_total"] == union_days(r["span"] for r in rows)
        for name, codes in {
            "drilling": basis.drilling_codes,
            "completion": basis.completion_codes,
            **DEFAULT_PHASES,
        }.items():
            days, status = _expected_days(rows, codes)
            assert _or_none(got[f"{name}_days"]) == days
            assert got[f"{name}_days_status"] == status

        by_code = {
            code: union_days(r["span"] for r in rows if r["code"] == code)
            for code in sorted({r["code"] for r in rows if r["code"]})
        }
        assert list(got["days_by_code"].items()) == list(by_code.items())
        assert got["pnd_days"] == by_code.get("PND", 0)
        uncoded = sum(r["code"] is None for r in rows)
        assert got["war_weeks_unattributed"] == uncoded
        assert got["days_status"] == (
            STATUS_COVERED_UNATTRIBUTED if uncoded == len(rows) else STATUS_COVERED
        )

        # Rigs keep the order and the spelling of their first row on the bore.
        rigs: dict = {}
        for row in rows:
            key = row["rig"].casefold() if row["rig"] else None
            rigs.setdefault(key, (row["rig"], []))[1].append(row["span"])
        assert list(got["rig_days_by_rig"].items()) == [
            (name, union_days(spans)) for name, spans in rigs.values()
        ]

        weights = pd.to_numeric(pd.Series([r["weight"] for r in rows]), errors="coerce")
        usable = [w for w in weights if np.isfinite(w) and w > 0]
        assert _or_none(got["max_drill_fluid_wgt"]) == (max(usable) if usable else None)


@pytest.mark.parametrize("seed", [4, 5])
def test_well_frame_matches_a_row_by_row_reference(seed):
    war = _war(seed)
    clean = _clean(war)
    bores = rig_days_by_bore(war).set_index("api12")
    frame = rig_days_by_well(war)
    assert list(frame["api10"]) == sorted({r["bore"][:10] for r in clean})
    for got in frame.to_dict("records"):
        rows = [r for r in clean if r["bore"][:10] == got["api10"]]
        assert got["war_days_total"] == union_days(r["span"] for r in rows)
        assert got["pnd_days"] == (_expected_days(rows, {"PND"})[0] or 0)
        for name in ("drilling", "completion"):
            days, status = _expected_days(rows, getattr(BASIS_DRL_COM, f"{name}_codes"))
            assert _or_none(got[f"{name}_days"]) == days
            assert got[f"{name}_days_status"] == status
            known = [
                d
                for d in bores.loc[sorted({r["bore"] for r in rows}), f"{name}_days"]
                if pd.notna(d)
            ]
            assert _or_none(got[f"{name}_days_additive"]) == (
                sum(known) if known else None
            )
        assert got["n_bores"] == len({r["bore"] for r in rows})


def test_days_before_the_epoch_and_empty_groups():
    """1968 day numbers are negative; a group without rows totals zero."""
    start = np.array([-500, -493, -480, 3])
    end = np.array([-494, -487, -480, 3])
    groups = np.array([2, 2, 2, 0])
    days = war_rig_days._union_days_by_group(groups, start, end, 4)
    # Group 2: two adjacent weeks (14 days) and one separate day.
    assert days.tolist() == [1, 0, 15, 0]


def test_all_rows_rejected_gives_an_empty_frame():
    war = _war(6, rows=3).assign(
        WAR_START_DT="2020-02-10",
        WAR_END_DT="2020-02-01",
        API_WELL_NUMBER="608124000100",
    )
    assert rig_days_by_bore(war).empty
    assert rig_days_by_well(war).empty
    absent = rig_days_by_bore(war, population=["608124000100"])
    assert absent["war_days_total"].isna().all()
