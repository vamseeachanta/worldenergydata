"""Tests for official ANP production-by-well direct-source client."""

from __future__ import annotations

import datetime as dt
import io
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from worldenergydata.brazil_anp.production.anp_client import (
    ANPClient,
    ANPDownloadBudgetExceeded,
)


def _official_anp_csv(
    *,
    field: str,
    well: str,
    period: str = "2023/01",
    oil: str = "1.000,5000",
    gas_total: str = "5,5000",
) -> str:
    """Small structurally faithful ANP CSV: two useful header rows + blank row."""
    return (
        "Estado;Bacia;Nome Poço;;Campo;Operador;Número do Contrato;Período;"
        "Óleo (bbl/dia);Condensado (bbl/dia);Petróleo (bbl/dia);"
        "Gás Natural (Mm³/dia);;;Volume Gás Royalties (Mm³/dia);"
        "Água (bbl/dia)\n"
        ";;ANP;Operador;;;;;;;;Associado;Não Associado;Gás Total;;\n"
        ";;;;;;;;;;;;;;;\n"
        f"Rio de Janeiro;Santos;{well};{well};{field};Petrobras;"
        f"480000000000000;{period};{oil};10,0000;1.010,5000;"
        f"2,0000;3,0000;{gas_total};4,0000;20,2500\n"
    )


def _zip_bytes(entries: dict[str, str]) -> bytes:
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        for name, text in entries.items():
            archive.writestr(name, text.encode("utf-8-sig"))
    return payload.getvalue()


def _partition_zip(*, duplicate: bool = False) -> bytes:
    mar = _official_anp_csv(field="TUPI", well="7-TUPI-1")
    presal = _official_anp_csv(
        field="TUPI" if duplicate else "BUZIOS",
        well="7-TUPI-1" if duplicate else "7-BUZ-1",
    )
    terra = _official_anp_csv(field="MOSSORO", well="7-MOS-1")
    return _zip_bytes(
        {
            "2023_01_producao_Mar.csv": mar,
            "2023_01_producao_Presal.csv": presal,
            "2023_01_producao_Terra.csv": terra,
        }
    )


class TestANPClientInit:
    def test_default_cache_dir(self, tmp_path):
        client = ANPClient(cache_dir=str(tmp_path))
        assert client.cache_dir == Path(tmp_path)

    def test_creates_cache_dir(self, tmp_path):
        cache = tmp_path / "anp_cache"
        ANPClient(cache_dir=str(cache))
        assert cache.exists()

    def test_default_base_url_is_official_gov_br_source(self, tmp_path):
        client = ANPClient(cache_dir=str(tmp_path))
        assert "www.gov.br/anp" in client.base_url
        assert "cdp_apex" not in client.base_url
        assert "consulta-producao-por-poco" not in client.base_url


class TestANPClientMonthCache:
    def test_cache_key_includes_year_and_month(self, tmp_path):
        client = ANPClient(cache_dir=str(tmp_path))
        key = client._cache_key(year=2023, month=1)
        assert key == "anp_production_2023_01.zip"

    def test_cache_key_different_for_different_months(self, tmp_path):
        client = ANPClient(cache_dir=str(tmp_path))
        assert client._cache_key(year=2023, month=1) != client._cache_key(
            year=2023,
            month=2,
        )

    def test_is_cached_returns_false_when_missing(self, tmp_path):
        client = ANPClient(cache_dir=str(tmp_path))
        assert client.is_cached(year=2023, month=1) is False

    def test_is_cached_returns_true_when_zip_present(self, tmp_path):
        client = ANPClient(cache_dir=str(tmp_path))
        (tmp_path / client._cache_key(year=2023, month=1)).write_bytes(_partition_zip())
        assert client.is_cached(year=2023, month=1) is True

    def test_load_cached_monthly_zip(self, tmp_path):
        client = ANPClient(cache_dir=str(tmp_path))
        (tmp_path / client._cache_key(year=2023, month=1)).write_bytes(_partition_zip())

        df = client.load_cached(year=2023, month=1)

        assert isinstance(df, pd.DataFrame)
        assert set(df["location_source"]) == {"mar", "presal", "terra"}
        assert "Nome Poço ANP" in df.columns
        assert "Gás Natural (Mm³/dia) Gás Total" in df.columns


class TestANPClientDownloadMonth:
    @patch("worldenergydata.brazil_anp.production.anp_client.requests")
    def test_download_month_uses_official_gov_br_zip_url(self, mock_requests, tmp_path):
        client = ANPClient(cache_dir=str(tmp_path))
        mock_response = MagicMock()
        mock_response.content = _partition_zip()
        mock_response.raise_for_status = MagicMock()
        mock_requests.get.return_value = mock_response

        df = client.download_month(year=2023, month=1)

        called_url = mock_requests.get.call_args.args[0]
        assert "www.gov.br/anp" in called_url
        assert "/2023/producao-01.zip" in called_url
        assert "cdp_apex" not in called_url
        assert len(df) == 3
        assert (tmp_path / "anp_production_2023_01.zip").exists()

    @patch("worldenergydata.brazil_anp.production.anp_client.requests")
    def test_download_month_uses_cache_when_available(
        self,
        mock_requests,
        tmp_path,
    ):
        client = ANPClient(cache_dir=str(tmp_path))
        (tmp_path / client._cache_key(year=2023, month=1)).write_bytes(_partition_zip())

        df = client.download_month(year=2023, month=1)

        mock_requests.get.assert_not_called()
        assert len(df) == 3

    @patch("worldenergydata.brazil_anp.production.anp_client.requests")
    def test_force_refresh_replaces_cache(self, mock_requests, tmp_path):
        client = ANPClient(cache_dir=str(tmp_path))
        (tmp_path / client._cache_key(year=2023, month=1)).write_bytes(_partition_zip())
        mock_response = MagicMock()
        mock_response.content = _partition_zip()
        mock_response.raise_for_status = MagicMock()
        mock_requests.get.return_value = mock_response

        client.download_month(year=2023, month=1, force_refresh=True)

        mock_requests.get.assert_called_once()

    @patch("worldenergydata.brazil_anp.production.anp_client.requests")
    def test_presal_overlap_with_mar_is_deduplicated_to_presal_source(
        self,
        mock_requests,
        tmp_path,
    ):
        client = ANPClient(cache_dir=str(tmp_path))
        mock_response = MagicMock()
        mock_response.content = _partition_zip(duplicate=True)
        mock_response.raise_for_status = MagicMock()
        mock_requests.get.return_value = mock_response

        df = client.download_month(year=2023, month=1, force_refresh=True)

        tupi = df[df["Campo"] == "TUPI"]
        assert len(tupi) == 1
        assert tupi.iloc[0]["location_source"] == "presal"
        assert len(df) == 2


class TestANPClientRetry:
    """Issue 431: named client, retries on 5xx/429/network, none on 404."""

    @staticmethod
    def _response(status, content=b""):
        response = MagicMock()
        response.status_code = status
        response.content = content
        if status >= 400:
            response.raise_for_status.side_effect = RuntimeError(f"HTTP {status}")
        return response

    @patch("worldenergydata.brazil_anp.production.anp_client.time.sleep")
    @patch("worldenergydata.brazil_anp.production.anp_client.requests")
    def test_sends_client_name(self, mock_requests, _sleep, tmp_path):
        mock_requests.get.return_value = self._response(200, _partition_zip())
        ANPClient(cache_dir=str(tmp_path)).download_month(year=2023, month=1)
        headers = mock_requests.get.call_args.kwargs["headers"]
        assert "WorldEnergyData" in headers["User-Agent"]

    @patch("worldenergydata.brazil_anp.production.anp_client.time.sleep")
    @patch("worldenergydata.brazil_anp.production.anp_client.requests")
    def test_retries_server_error_then_succeeds(self, mock_requests, sleep, tmp_path):
        mock_requests.get.side_effect = [
            self._response(503),
            self._response(429),
            self._response(200, _partition_zip()),
        ]
        client = ANPClient(cache_dir=str(tmp_path), retry_delay=1.0)
        df = client.download_month(year=2023, month=1)
        assert len(df) == 3
        assert mock_requests.get.call_count == 3
        assert [c.args[0] for c in sleep.call_args_list] == [1.0, 2.0]

    @patch("worldenergydata.brazil_anp.production.anp_client.time.sleep")
    @patch("worldenergydata.brazil_anp.production.anp_client.requests")
    def test_retries_network_error(self, mock_requests, _sleep, tmp_path):
        mock_requests.get.side_effect = [
            ConnectionError("reset"),
            self._response(200, _partition_zip()),
        ]
        df = ANPClient(cache_dir=str(tmp_path)).download_month(year=2023, month=1)
        assert len(df) == 3

    @patch("worldenergydata.brazil_anp.production.anp_client.time.sleep")
    @patch("worldenergydata.brazil_anp.production.anp_client.requests")
    def test_gives_up_after_max_retries(self, mock_requests, _sleep, tmp_path):
        mock_requests.get.return_value = self._response(502)
        client = ANPClient(cache_dir=str(tmp_path), max_retries=2)
        with pytest.raises(RuntimeError, match="HTTP 502"):
            client.download_month(year=2023, month=1)
        assert mock_requests.get.call_count == 3
        assert not (tmp_path / "anp_production_2023_01.zip").exists()

    @patch("worldenergydata.brazil_anp.production.anp_client.time.sleep")
    @patch("worldenergydata.brazil_anp.production.anp_client.requests")
    def test_does_not_retry_not_found(self, mock_requests, _sleep, tmp_path):
        mock_requests.get.return_value = self._response(404)
        with pytest.raises(RuntimeError, match="HTTP 404"):
            ANPClient(cache_dir=str(tmp_path)).download_month(year=2023, month=1)
        assert mock_requests.get.call_count == 1


# --- aggregate download byte budget (#1164) ----------------------------------

_REQ = "worldenergydata.brazil_anp.production.anp_client.requests"


def _streamed(body: bytes) -> MagicMock:
    """A 200 reply whose body arrives in 7-byte chunks via iter_content."""
    response = MagicMock(status_code=200)
    response.iter_content.side_effect = lambda chunk_size: iter(
        [body[i : i + 7] for i in range(0, len(body), 7)]
    )
    return response


@patch(_REQ)
@pytest.mark.parametrize("extra, ok", [(0, True), (-1, False)])
def test_month_budget_of_exactly_l_succeeds_l_minus_1_fails(
    mock_requests, extra, ok, tmp_path
):
    """L = one synthetic ZIP. Budget L reads it; L - 1 raises, writes no cache."""
    body = _partition_zip()
    mock_requests.get.return_value = _streamed(body)
    client = ANPClient(cache_dir=str(tmp_path))
    if ok:
        assert len(client.download_month(2023, 1, max_bytes=len(body) + extra)) == 3
        assert mock_requests.get.call_args.kwargs["stream"] is True
    else:
        with pytest.raises(ANPDownloadBudgetExceeded):
            client.download_month(2023, 1, max_bytes=len(body) + extra)
    assert client.is_cached(2023, 1) is ok


@patch(_REQ)
@pytest.mark.parametrize("extra, calls, last_chunk", [(1, 3, 2), (0, 2, None)])
def test_semester_gives_each_month_only_the_remaining_bytes(
    mock_requests, extra, calls, last_chunk, tmp_path
):
    """Budget 2L + R: months 1-2 cost 2L. R = 1 lets month 3 read 1 byte
    (chunk size R + 1 = 2) and fail; R = 0 starts no third request."""
    body = _partition_zip()
    replies = [_streamed(body) for _ in range(6)]
    mock_requests.get.side_effect = replies
    client = ANPClient(cache_dir=str(tmp_path))
    with pytest.raises(ANPDownloadBudgetExceeded):
        client.download(2023, 1, max_bytes=2 * len(body) + extra)
    assert mock_requests.get.call_count == calls
    if last_chunk is not None:
        assert replies[2].iter_content.call_args.kwargs["chunk_size"] == last_chunk
    assert client.is_cached(2023, 2) and not client.is_cached(2023, 3)


@patch(_REQ)
def test_zero_budget_starts_no_request_but_cache_costs_nothing(mock_requests, tmp_path):
    client = ANPClient(cache_dir=str(tmp_path))
    with pytest.raises(ANPDownloadBudgetExceeded):
        client.download_month(2023, 7, max_bytes=0)
    for month in range(1, 7):
        (tmp_path / client._cache_key(2023, month)).write_bytes(_partition_zip())
    assert len(client.download(2023, 1, max_bytes=0)) == 18
    mock_requests.get.assert_not_called()


@patch(_REQ)
def test_numpy_integers_are_accepted(mock_requests, tmp_path):
    body = _partition_zip()
    mock_requests.get.return_value = _streamed(body)
    frame = ANPClient(cache_dir=str(tmp_path)).download_month(
        np.int32(2023), np.int64(1), max_bytes=np.int32(len(body))
    )
    assert len(frame) == 3


_REFUSED = [
    True,
    np.bool_(False),
    1.0,
    float("nan"),
    None,
    "1",
    1 + 0j,
    dt.timedelta(days=1),
    dt.datetime(2023, 1, 1),
    np.ma.masked,
    # np.timedelta64 subclasses np.signedinteger, so it needs its own refusal.
    np.timedelta64(1, "ns"),
    np.timedelta64(2023, "Y"),
    np.timedelta64(1, "D"),
    np.timedelta64("NaT"),
]


@pytest.mark.parametrize("bad", _REFUSED)
@pytest.mark.parametrize("name", ["year", "month", "max_bytes"])
@patch(_REQ)
def test_download_month_refuses_non_integer_inputs(mock_requests, name, bad, tmp_path):
    if name == "max_bytes" and bad is None:
        pytest.skip("None means no byte budget")
    kwargs = {"year": 2023, "month": 1, name: bad}
    with pytest.raises(TypeError, match=f"{name} must"):
        ANPClient(cache_dir=str(tmp_path)).download_month(**kwargs)
    mock_requests.get.assert_not_called()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_bytes": -1},
        {"month": 13},
        {"force_refresh": "yes"},
        {"force_refresh": None},
        {"encoding": None},
        {"encoding": 8},
    ],
)
@patch(_REQ)
def test_download_month_refuses_out_of_domain_inputs(mock_requests, kwargs, tmp_path):
    (name,) = kwargs
    with pytest.raises((TypeError, ValueError), match=f"{name} must"):
        ANPClient(cache_dir=str(tmp_path)).download_month(
            **{"year": 2023, "month": 1, **kwargs}
        )
    mock_requests.get.assert_not_called()


@pytest.mark.parametrize(
    "bad",
    [True, 1.0, -1, "1", float("nan"), np.timedelta64(1, "ns"), np.timedelta64("NaT")],
)
@patch(_REQ)
def test_download_semester_refuses_bad_budget_and_semester(
    mock_requests, bad, tmp_path
):
    client = ANPClient(cache_dir=str(tmp_path))
    with pytest.raises((TypeError, ValueError), match="max_bytes must"):
        client.download(2023, 1, max_bytes=bad)
    with pytest.raises((TypeError, ValueError), match="semester must"):
        client.download(2023, bad)
    mock_requests.get.assert_not_called()
