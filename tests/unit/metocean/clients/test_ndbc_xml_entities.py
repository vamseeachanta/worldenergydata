"""NDBC station XML with a DOCTYPE or ENTITY is refused before parsing (#431)."""

from unittest.mock import MagicMock

import pytest

from worldenergydata.metocean.clients import NDBCClient
from worldenergydata.metocean.exceptions import ParsingError

STATION = (
    '<station id="42001" lat="25.926" lon="-89.662" name="MID GULF" '
    'owner="NDBC" pgm="NDBC Meteorological/Ocean" type="buoy" met="y" '
    'currents="n" waterquality="n" dart="n"/>'
)
PLAIN = f'<?xml version="1.0" encoding="UTF-8"?><stations>{STATION}</stations>'
XXE = (
    '<?xml version="1.0"?><!DOCTYPE stations [<!ENTITY x SYSTEM '
    '"file:///etc/hostname">]><stations><station id="&x;" lat="1" lon="1"/>'
    "</stations>"
)


def _client(text):
    client = NDBCClient()
    client._get = MagicMock(return_value=MagicMock(text=text))
    return client


def test_plain_station_list_still_parses():
    result = _client(PLAIN).fetch_stations(active_only=False)
    assert [s.station_id for s in result.data] == ["42001"]


@pytest.mark.parametrize(
    "text",
    [XXE, XXE.replace("DOCTYPE", "doctype"), '<!ENTITY a "b"><stations/>'],
    ids=["doctype", "lowercase", "bare-entity"],
)
def test_entity_declarations_are_refused(text):
    with pytest.raises(ParsingError, match="DOCTYPE or ENTITY"):
        _client(text).fetch_stations(active_only=False)
