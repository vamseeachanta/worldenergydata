"""PRO-123: Canada analysis summaries do not hide failed or uncomputed results."""

from worldenergydata.canada.analysis.analysis import CanadaAnalysis


def test_compare_production_placeholder_totals_are_not_zero():
    result = CanadaAnalysis().compare_production([{"oil_volume": 5.0}], [])
    # Main returned aer_total 0, bcer_total 0, combined_total 0 for any input.
    assert result["aer_total"] is None
    assert result["combined_total"] is None
    assert result["status"] == "not_evaluated"
    assert result["aer_record_count"] == 1


def test_summary_lists_failed_provinces():
    data = {"alberta": {"wells": [{"id": 1}]}, "bc": {"error": "HTTP 503"}}
    summary = CanadaAnalysis()._analyze_summary({}, data)
    # Main silently left "bc" out of the summary.
    assert summary["provinces_included"] == ["alberta"]
    assert summary["provinces_failed"] == {"bc": "HTTP 503"}
