"""PRO-123: Spain CORES economics panel is not a green verdict."""

from worldenergydata.spain.reports.cores_html import _SCRIPT, _STYLE


def test_economics_panel_has_no_green_ok_badge():
    # Main wrapped every economics result, negative net cashflow included, in
    # a green ".ok" panel.
    assert 'class="ok"' not in _SCRIPT
    assert ".ok{" not in _STYLE


def test_negative_or_unknown_net_cashflow_is_stated():
    assert "Net cashflow is negative." in _SCRIPT
    assert "Net cashflow is not established." in _SCRIPT
