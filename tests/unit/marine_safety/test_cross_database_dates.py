"""Incidents without a date, and reversed year bounds."""

import pandas as pd
import pytest

from worldenergydata.marine_safety.cross_database import (
    CrossDatabaseAnalyzer,
    CrossDatabaseQuery,
    _normalize_imo,
    _normalize_maib,
    _normalize_tsb,
)


@pytest.fixture
def analyzer():
    return CrossDatabaseAnalyzer(allow_synthetic=True)


@pytest.fixture
def incidents(analyzer):
    return analyzer.query(CrossDatabaseQuery()).data


@pytest.mark.parametrize("normalize", [_normalize_maib, _normalize_imo, _normalize_tsb])
@pytest.mark.parametrize("missing", [None, pd.NaT, ""])
def test_missing_date_stays_missing(normalize, missing):
    record = {"source_incident_id": "1", "incident_date": missing}
    assert normalize(record)["date"] is None


@pytest.mark.parametrize("missing", [None, "None", ""])
def test_undated_incident_only_leaves_the_yearly_counts(analyzer, incidents, missing):
    undated = incidents.iloc[[0]].assign(date=missing)
    with_undated = pd.concat([incidents, undated], ignore_index=True)

    pd.testing.assert_frame_equal(
        analyzer.trend_analysis(with_undated), analyzer.trend_analysis(incidents)
    )
    before = analyzer.correlations(incidents)
    after = analyzer.correlations(with_undated)
    assert after["source_overlap_rate"] == before["source_overlap_rate"]
    pd.testing.assert_frame_equal(after["trend_yoy"], before["trend_yoy"])
    matrix = "vessel_type_region"
    assert after[matrix].to_numpy().sum() == before[matrix].to_numpy().sum() + 1


def test_reversed_years_are_refused(analyzer):
    with pytest.raises(ValueError, match="2022 is later than end_year 2019"):
        analyzer.query(CrossDatabaseQuery(start_year=2022, end_year=2019))


def test_single_year_is_accepted(analyzer, incidents):
    year = int(incidents["date"].iloc[0][:4])
    result = analyzer.query(CrossDatabaseQuery(start_year=year, end_year=year))
    assert result.total_incidents > 0
