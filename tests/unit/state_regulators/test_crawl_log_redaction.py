"""The crawl warning names the route, never its query string."""

import pytest

from worldenergydata.modules.state_regulators.fetch.policy import choose_route


@pytest.mark.parametrize("has_bulk", [False, True])
def test_crawl_warning_leaves_out_queries(caplog, has_bulk):
    crawl = "https://crawl.example.org/search?key=SYNTHETIC_CRAWL_MARKER"
    bulk = "https://records.example.org/bulk?key=SYNTHETIC_BULK_MARKER"
    routes = [bulk] if has_bulk else []

    # The selected address is still returned in full for the request itself.
    assert choose_route(routes, crawl, use_crawl=has_bulk) == crawl

    bulk_files = ["https://records.example.org/bulk"] if has_bulk else []
    assert caplog.records[-1].getMessage() == (
        "crawl selected: https://crawl.example.org/search; "
        f"available official bulk routes: {bulk_files}"
    )
    assert "MARKER" not in caplog.text
