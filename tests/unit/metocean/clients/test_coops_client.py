"""Tests for NOAA CO-OPS client dataclasses and constants."""

from datetime import datetime
from unittest.mock import patch

import pytest

from worldenergydata.metocean.clients.coops_client import (
    COOPSClient,
    COOPSCurrent,
    COOPSStation,
    COOPSTidePrediction,
    COOPSWaterLevel,
)
from worldenergydata.metocean.constants import StationType

# ---------------------------------------------------------------------------
# COOPSStation dataclass
# ---------------------------------------------------------------------------


class TestCOOPSStation:
    def test_init(self):
        station = COOPSStation(
            station_id="8761724",
            name="Grand Isle",
            latitude=29.263,
            longitude=-89.957,
        )
        assert station.station_id == "8761724"
        assert station.name == "Grand Isle"
        assert station.latitude == pytest.approx(29.263)
        assert station.longitude == pytest.approx(-89.957)

    def test_defaults(self):
        station = COOPSStation(
            station_id="1234",
            name="Test",
            latitude=0.0,
            longitude=0.0,
        )
        assert station.state is None
        assert station.station_type == StationType.COASTAL
        assert station.has_water_level is False
        assert station.has_currents is False
        assert station.has_predictions is False
        assert station.reference_datum is None
        assert station.metadata == {}

    def test_full_init(self):
        station = COOPSStation(
            station_id="8761724",
            name="Grand Isle",
            latitude=29.263,
            longitude=-89.957,
            state="LA",
            station_type=StationType.COASTAL,
            has_water_level=True,
            has_currents=False,
            has_predictions=True,
            reference_datum="MLLW",
            metadata={"owner": "NOAA"},
        )
        assert station.state == "LA"
        assert station.has_water_level is True
        assert station.has_predictions is True
        assert station.reference_datum == "MLLW"


# ---------------------------------------------------------------------------
# COOPSWaterLevel dataclass
# ---------------------------------------------------------------------------


class TestCOOPSWaterLevel:
    def test_init(self):
        obs = COOPSWaterLevel(
            station_id="8761724",
            observation_time=datetime(2024, 1, 15, 12, 0),
            water_level_m=0.35,
        )
        assert obs.station_id == "8761724"
        assert obs.water_level_m == pytest.approx(0.35)
        assert obs.quality_flag == "v"
        assert obs.datum == "MLLW"

    def test_with_sigma(self):
        obs = COOPSWaterLevel(
            station_id="8761724",
            observation_time=datetime(2024, 1, 15),
            water_level_m=0.5,
            sigma=0.02,
            quality_flag="p",
            datum="MSL",
        )
        assert obs.sigma == pytest.approx(0.02)
        assert obs.quality_flag == "p"
        assert obs.datum == "MSL"


# ---------------------------------------------------------------------------
# COOPSCurrent dataclass
# ---------------------------------------------------------------------------


class TestCOOPSCurrent:
    def test_init(self):
        current = COOPSCurrent(
            station_id="g06010",
            observation_time=datetime(2024, 1, 15, 12, 0),
            speed_ms=0.5,
            direction_deg=180.0,
        )
        assert current.speed_ms == pytest.approx(0.5)
        assert current.direction_deg == pytest.approx(180.0)
        assert current.bin_depth_m is None
        assert current.quality_flag == "v"

    def test_with_bin_depth(self):
        current = COOPSCurrent(
            station_id="g06010",
            observation_time=datetime(2024, 1, 15),
            speed_ms=0.3,
            direction_deg=90.0,
            bin_depth_m=5.0,
        )
        assert current.bin_depth_m == pytest.approx(5.0)


# ---------------------------------------------------------------------------
# COOPSTidePrediction dataclass
# ---------------------------------------------------------------------------


class TestCOOPSTidePrediction:
    def test_init(self):
        pred = COOPSTidePrediction(
            station_id="8761724",
            prediction_time=datetime(2024, 1, 15, 6, 0),
            water_level_m=0.8,
        )
        assert pred.water_level_m == pytest.approx(0.8)
        assert pred.tide_type is None
        assert pred.datum == "MLLW"

    def test_high_tide(self):
        pred = COOPSTidePrediction(
            station_id="8761724",
            prediction_time=datetime(2024, 1, 15, 6, 0),
            water_level_m=1.2,
            tide_type="H",
            datum="MSL",
        )
        assert pred.tide_type == "H"
        assert pred.datum == "MSL"


# ---------------------------------------------------------------------------
# COOPSClient constants
# ---------------------------------------------------------------------------


class TestCOOPSClientConstants:
    def test_data_url(self):
        assert "tidesandcurrents" in COOPSClient.DATA_URL

    def test_stations_url(self):
        assert "stations" in COOPSClient.STATIONS_URL

    def test_products(self):
        products = COOPSClient.PRODUCTS
        assert "water_level" in products
        assert "predictions" in products
        assert "currents" in products
        assert "high_low" in products

    def test_datums(self):
        datums = COOPSClient.DATUMS
        assert "MLLW" in datums
        assert "MSL" in datums
        assert "NAVD" in datums
        assert len(datums) == 8


# ---------------------------------------------------------------------------
# COOPSClient._parse_station
# ---------------------------------------------------------------------------


class TestParseStation:
    def test_basic(self):
        client = COOPSClient()
        data = {
            "id": "8761724",
            "name": "Grand Isle",
            "lat": 29.263,
            "lng": -89.957,
            "state": "LA",
        }
        station = client._parse_station(data)
        assert station.station_id == "8761724"
        assert station.name == "Grand Isle"
        assert station.latitude == pytest.approx(29.263)
        assert station.longitude == pytest.approx(-89.957)

    def test_missing_coords_raises(self):
        client = COOPSClient()
        data = {"id": "1234", "name": "Test"}
        with pytest.raises(ValueError, match="missing coordinates"):
            client._parse_station(data)

    def test_string_coords(self):
        client = COOPSClient()
        data = {
            "id": "9999",
            "name": "Test",
            "lat": "30.0",
            "lng": "-90.0",
        }
        station = client._parse_station(data)
        assert station.latitude == pytest.approx(30.0)
        assert station.longitude == pytest.approx(-90.0)


# CO-OPS Metadata API v1.0 (api.tidesandcurrents.noaa.gov/mdapi/prod/, "Sensor",
# read 26 Dec 2026): each sensor record carries status ("1 if enabled, 0 if
# disabled"), sensorID ("An alphanumeric designation for the sensor type") and
# name. The station list returns sensors as a link unless expand=sensors is
# sent. The records below are station 1611400 from
# webapi/stations.json?expand=sensors on 26 Dec 2026 (refdatum, elevation,
# message and dcp left out).
SENSORS_1611400 = {
    "units": "feet",
    "sensors": [
        {"status": 1, "sensorID": "C1", "name": "Wind"},
        {"status": 1, "sensorID": "F1", "name": "Barometric Pressure"},
        {"status": 1, "sensorID": "site", "name": "site"},
        {"status": 1, "sensorID": "U1", "name": "Tsunami WL"},
        {"status": 1, "sensorID": "Y1", "name": "Microwave WL"},
    ],
}


def _station(sensors, tidal=False):
    return {
        "id": "1611400",
        "name": "Nawiliwili",
        "lat": 21.9544,
        "lng": -159.3561,
        "tidal": tidal,
        "sensors": sensors,
    }


class TestStationSensors:
    def test_station_list_requests_the_sensor_expansion(self):
        client = COOPSClient()
        with patch.object(client, "_get_json", return_value={"stations": []}) as get:
            client.fetch_stations()
        assert get.call_args.kwargs.get("params") == {"expand": "sensors"}

    def test_station_detail_requests_the_sensor_expansion(self):
        client = COOPSClient()
        with patch.object(client, "_get_json", return_value={"stations": []}) as get:
            client.get_station_info("1611400")
        assert get.call_args.kwargs.get("params") == {"expand": "sensors"}

    def test_sensor_ids_are_read_from_sensorID(self):
        station = COOPSClient()._parse_station(_station(SENSORS_1611400))
        assert station.metadata["sensor_ids"] == ["C1", "F1", "site", "U1", "Y1"]

    def test_water_level_from_an_enabled_wl_sensor_without_A1(self):
        # 1611400 has no A1; U1 "Tsunami WL" and Y1 "Microwave WL" are water level sensors.
        station = COOPSClient()._parse_station(_station(SENSORS_1611400, tidal=False))
        assert station.has_water_level is True
        assert station.metadata["water_level_sensor_ids"] == ["U1", "Y1"]

    def test_disabled_sensor_is_not_counted(self):
        sensors = {"sensors": [{"status": 0, "sensorID": "A1", "name": "Acoustic WL"}]}
        station = COOPSClient()._parse_station(_station(sensors, tidal=False))
        assert station.has_water_level is False
        assert station.metadata["sensor_ids"] == []

    def test_sensor_link_only_gives_no_sensor_fields(self):
        link = {
            "self": "https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations/1611400/sensors.json"
        }
        station = COOPSClient()._parse_station(_station(link, tidal=True))
        assert "sensor_ids" not in station.metadata
        assert station.has_water_level is True  # from the station's tidal flag


# ---------------------------------------------------------------------------
# COOPSClient._parse_current
# ---------------------------------------------------------------------------
# CO-OPS Data Retrieval API (api.tidesandcurrents.noaa.gov/api/prod/, read
# 26 Dec 2026), "Units": with units=metric "Currents data is in cm/s".
# Data API Response Help (responseHelp.html), "Currents": s = speed,
# d = direction in degrees, b = "Bin number".


class TestParseCurrent:
    def test_metric_speed_cm_s_is_returned_in_m_s(self):
        client = COOPSClient()
        record = {"t": "2026-12-20 12:00", "s": "52.3", "d": "181", "b": "3"}
        current = client._parse_current("g06010", record)
        assert current.speed_ms == pytest.approx(0.523)
        assert current.direction_deg == pytest.approx(181.0)

    def test_b_field_is_the_bin_number_not_a_depth(self):
        client = COOPSClient()
        record = {"t": "2026-12-20 12:00", "s": "10", "d": "90", "b": "3"}
        current = client._parse_current("g06010", record)
        assert current.bin_number == 3
        assert current.bin_depth_m is None

    def test_missing_bin_leaves_bin_number_unset(self):
        client = COOPSClient()
        record = {"t": "2026-12-20 12:00", "s": "10", "d": "90"}
        current = client._parse_current("g06010", record)
        assert current.bin_number is None
