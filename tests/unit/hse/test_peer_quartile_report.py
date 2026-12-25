"""Synthetic checks for the anonymous peer-quartile HTML card (issue #425).

No incident data is opened. The hand case is the one used by
test_peer_quartiles.test_inclusive_quartiles_match_hand_case: sorted rates
0..9 give zero-based ranks 9 * p = 2.25, 4.5 and 6.75, which are also the
quartile values because adjacent rates differ by one.
"""

import datetime
import re
from html.parser import HTMLParser

import numpy as np
import pytest

from worldenergydata.hse.peer_quartile_report import (
    ACTIVITY_CODES,
    render_peer_quartile_html,
)


class _Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.attrs, self.text = [], [], []
        self.in_details = 0

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attrs.extend(attrs)
        self.in_details += tag == "details"

    def handle_endtag(self, tag):
        self.in_details -= tag == "details"

    def handle_data(self, data):
        if not self.in_details:  # the methodology states fixed rule numbers
            self.text.append(data)


def _parse(page):
    parser = _Collector()
    parser.feed(page)
    parser.close()
    return parser


def _numbers(page):
    return set(re.findall(r"(?<![\w.])\d+(?:\.\d+)?", " ".join(_parse(page).text)))


def test_eligible_cell_shows_hand_case_quartiles():
    page = render_peer_quartile_html("DRILL", range(10))
    assert "<td>2.25</td>" in page
    assert "<td>4.5</td>" in page
    assert "<td>6.75</td>" in page
    assert "DRILL" in page


def test_suppressed_cell_shows_no_values():
    page = render_peer_quartile_html("DRILL", range(9))
    assert "<table" not in page
    assert "Not shown" in page
    # Only the published rule (minimum of 10) may appear as a number.
    assert _numbers(page) == {"10"}


def test_no_member_rates_or_counts_in_output():
    """Synthetic 0..9 plus 100: quartiles 2.5, 5.0, 7.5 by the same rank rule.

    n = 11, ranks 10 * p = 2.5, 5, 7.5. Neither 100 nor 11 may appear.
    """
    page = render_peer_quartile_html("PROD", [*range(10), 100])
    assert _numbers(page) == {"2.5", "5", "7.5"}


def test_standalone_without_script_or_external_resource():
    parser = _parse(render_peer_quartile_html("MARINE", range(10)))
    assert "script" not in parser.tags
    assert "details" in parser.tags
    assert not [v for k, v in parser.attrs if k in {"src", "href"}]


def test_synthetic_and_methodology_labels():
    page = render_peer_quartile_html("PERS", range(10))
    assert "Synthetic demonstration" in page
    assert "Methodology" in page
    assert "not an hours-worked incidence rate" in page


def test_deterministic():
    first = render_peer_quartile_html("MAINT", range(10))
    assert render_peer_quartile_html("MAINT", reversed(range(10))) == first


def test_numpy_rates_accepted():
    """NumPy int32 and float64 members give the same hand-case output."""
    expected = render_peer_quartile_html("CONST", range(10))
    assert render_peer_quartile_html("CONST", np.arange(10, dtype=np.int32)) == (
        expected
    )
    assert render_peer_quartile_html("CONST", np.arange(10.0)) == expected


@pytest.mark.parametrize(
    "invalid",
    [
        None,
        float("nan"),
        np.nan,
        -1,
        True,
        np.bool_(True),
        "1",
        1j,
        np.ma.masked,
        datetime.timedelta(1),
        datetime.datetime(2026, 1, 1),
        np.datetime64("2026-01-01"),
    ],
)
@pytest.mark.parametrize("valid_size", [0, 9, 10])
def test_invalid_rates_rejected_even_when_suppressed(invalid, valid_size):
    with pytest.raises(ValueError, match="rates must"):
        render_peer_quartile_html("DRILL", [0.0] * valid_size + [invalid])


def test_missing_rates_rejected():
    with pytest.raises(ValueError, match="rates must"):
        render_peer_quartile_html("DRILL", None)


@pytest.mark.parametrize(
    "activity",
    [
        None,
        True,
        np.bool_(True),
        float("nan"),
        1,
        np.int32(1),
        1j,
        b"DRILL",
        datetime.timedelta(1),
        datetime.datetime(2026, 1, 1),
        "drill",
        " DRILL",
        "DRILL<script>",
        "Operator A",
        "",
        "OTHER",
    ],
)
def test_unknown_activity_rejected(activity):
    with pytest.raises(ValueError, match="activity must"):
        render_peer_quartile_html(activity, range(10))


def test_activity_codes_match_issue_and_taxonomy():
    """Issue #425 names seven activity categories of the WRK-013 taxonomy."""
    assert ACTIVITY_CODES == (
        "DRILL",
        "PROD",
        "MARINE",
        "CONST",
        "MAINT",
        "PSAFE",
        "PERS",
    )
    taxonomy = pytest.importorskip(
        "worldenergydata.safety_analysis.taxonomy.activity_definitions"
    )
    assert set(ACTIVITY_CODES) <= {build().code for build in taxonomy.ALL_BUILDERS}
