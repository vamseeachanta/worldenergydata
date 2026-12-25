"""ANP production-by-well downloader using official monthly gov.br ZIP files."""

import io
import logging
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from worldenergydata.brazil_anp.production.well_production import WellProductionLoader

try:
    import requests
except ImportError:
    requests = None

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = (
    "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/"
    "arquivos/arquivos-producao-de-petroleo-e-gas-natural-por-poco"
)
USER_AGENT = (
    "WorldEnergyData ANP client (+https://github.com/vamseeachanta/worldenergydata)"
)


_CHUNK_BYTES = 64 * 1024


class ANPIngestionError(ValueError):
    """The archive cannot establish complete production observations."""


class ANPDownloadBudgetExceeded(RuntimeError):
    """A download would read more bytes than the caller allowed (#1164)."""


def _integer(value, name: str) -> int:
    """Return a Python or NumPy integer as ``int``; refuse every other type.

    Booleans, floats (including NaN), text, None, complex, datetime,
    timedelta and masked values raise ``TypeError``. ``np.timedelta64``
    (NaT too) is refused by name: NumPy makes it a subclass of
    ``np.signedinteger``, so the integer check alone would let it in.
    """
    if isinstance(value, (bool, np.bool_, np.timedelta64)) or not isinstance(
        value, (int, np.integer)
    ):
        raise TypeError(f"{name} must be an integer, got {type(value).__name__}")
    return int(value)


def _byte_budget(max_bytes) -> int | None:
    if max_bytes is None:
        return None
    budget = _integer(max_bytes, "max_bytes")
    if budget < 0:
        raise ValueError("max_bytes must not be negative")
    return budget


def _read_capped(response, remaining: int) -> bytes:
    """Read at most ``remaining`` bytes of a streamed reply, else raise.

    Chunks hold at most ``remaining + 1`` bytes: one byte past the budget
    proves the reply is too large, and the rest is never read.
    """
    body = bytearray()
    chunk_size = max(1, min(_CHUNK_BYTES, remaining + 1))
    try:
        for chunk in response.iter_content(chunk_size=chunk_size):
            body.extend(chunk)
            if len(body) > remaining:
                raise ANPDownloadBudgetExceeded(
                    f"ANP reply exceeds the remaining download budget of "
                    f"{remaining} bytes"
                )
    finally:
        response.close()
    return bytes(body)


class ANPClient:
    """Download and cache ANP well-production ZIPs by year/month."""

    def __init__(
        self,
        cache_dir: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        max_retries: int = 3,
        retry_delay: float = 2.0,
    ):
        if cache_dir is None:
            cache_dir = str(Path(__file__).resolve().parents[1] / "data")
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.base_url = base_url
        self.max_retries = max_retries
        self.retry_delay = retry_delay

    def _cache_key(self, year: int, month: int) -> str:
        return f"anp_production_{year}_{month:02d}.zip"

    def is_cached(self, year: int, month: int) -> bool:
        return (self.cache_dir / self._cache_key(year, month)).exists()

    def load_cached(
        self,
        year: int,
        month: int,
        encoding: str = "utf-8-sig",
    ) -> pd.DataFrame:
        path = self.cache_dir / self._cache_key(year, month)
        return self._read_zip(path.read_bytes(), encoding=encoding)

    def download_month(
        self,
        year: int,
        month: int,
        force_refresh: bool = False,
        encoding: str = "utf-8-sig",
        max_bytes: int | None = None,
    ) -> pd.DataFrame:
        """Download one official ANP production-by-well month.

        ``year`` and ``month`` are Python or NumPy integers (month 1..12).
        ``max_bytes`` caps the reply body: a non-negative integer, or None
        for no cap. A reply over the cap raises ``ANPDownloadBudgetExceeded``
        and writes no cache; a cap of 0 starts no request. A cached month
        reads no network bytes.
        """
        frame, _ = self._fetch_month(
            year, month, force_refresh, encoding, _byte_budget(max_bytes)
        )
        return frame

    def _fetch_month(self, year, month, force_refresh, encoding, budget):
        """Return the month's frame and the network bytes read for it."""
        year = _integer(year, "year")
        month = _integer(month, "month")
        if not 1 <= month <= 12:
            raise ValueError("month must be in 1..12")
        if not isinstance(force_refresh, (bool, np.bool_)):
            raise TypeError("force_refresh must be a boolean")
        if not isinstance(encoding, str):
            raise TypeError("encoding must be a string")
        if not force_refresh and self.is_cached(year, month):
            logger.info("Using cached ANP data for %04d-%02d", year, month)
            return self.load_cached(year, month, encoding=encoding), 0

        if requests is None:
            raise RuntimeError("requests library required for downloads")
        if budget is not None and budget <= 0:
            raise ANPDownloadBudgetExceeded(
                f"ANP download budget is spent before {year:04d}-{month:02d}"
            )

        url = self._build_month_url(year, month)
        logger.info("Downloading ANP data from %s", url)

        if budget is None:
            content = self._get_with_retry(url).content
        else:
            content = _read_capped(self._get_with_retry(url, stream=True), budget)

        cache_path = self.cache_dir / self._cache_key(year, month)
        frame = self._read_zip(content, encoding=encoding)
        cache_path.write_bytes(content)
        return frame, len(content)

    def _get_with_retry(self, url: str, stream: bool = False):
        """GET with a client name; retry network errors, 429 and 5xx.

        Waits double on each retry. 4xx answers other than 429 are raised
        at once.
        """
        extra = {"stream": True} if stream else {}
        for attempt in range(self.max_retries + 1):
            last = attempt >= self.max_retries
            try:
                response = requests.get(
                    url, timeout=60, headers={"User-Agent": USER_AGENT}, **extra
                )
            except OSError as exc:  # requests network errors subclass OSError
                if last:
                    raise
                logger.warning("ANP download failed (%s); retrying", exc)
            else:
                status = getattr(response, "status_code", None)
                transient = isinstance(status, int) and (
                    status == 429 or status >= 500
                )
                if not transient or last:
                    response.raise_for_status()
                    return response
                if stream:
                    response.close()
                logger.warning("ANP download got HTTP %d; retrying", status)
            time.sleep(self.retry_delay * (2**attempt))
        raise RuntimeError("unreachable")  # pragma: no cover

    def download(
        self,
        year: int,
        semester: int,
        force_refresh: bool = False,
        encoding: str = "utf-8-sig",
        max_bytes: int | None = None,
    ) -> pd.DataFrame:
        """Concatenate the six months of a semester (1 or 2).

        ``max_bytes`` caps the network bytes over all six months. Each month
        may read only ``max_bytes`` minus the bytes already read; once none
        are left no further request starts. Cached months cost nothing.
        """
        semester = _integer(semester, "semester")
        if semester not in (1, 2):
            raise ValueError("semester must be 1 or 2")
        budget = _byte_budget(max_bytes)

        start = 1 if semester == 1 else 7
        frames, spent = [], 0
        for month in range(start, start + 6):
            frame, used = self._fetch_month(
                year,
                month,
                force_refresh,
                encoding,
                None if budget is None else budget - spent,
            )
            frames.append(frame)
            spent += used
        return pd.concat(frames, ignore_index=True)

    def _build_month_url(self, year: int, month: int) -> str:
        if not 1 <= int(month) <= 12:
            raise ValueError("month must be in 1..12")
        return f"{self.base_url}/{year}/producao-{month:02d}.zip"

    def _build_url(self, year: int, month: int) -> str:
        """Backward-compatible alias for the official monthly URL builder."""
        return self._build_month_url(year, month)

    def _read_zip(self, payload: bytes, encoding: str = "utf-8-sig") -> pd.DataFrame:
        frames = []
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            for name in sorted(archive.namelist()):
                if not name.lower().endswith(".csv"):
                    continue
                with archive.open(name) as fh:
                    frame = self._read_partition_csv(fh, encoding=encoding)
                frame["location_source"] = _location_source_from_name(name)
                frames.append(frame)

        if not frames:
            raise ANPIngestionError("ANP archive contains no CSV partitions")

        df = pd.concat(frames, ignore_index=True)
        result = _deduplicate_expected_overlaps(df)
        if result.empty:
            raise ANPIngestionError("ANP archive contains no production records")
        return result

    @staticmethod
    def _read_partition_csv(handle, encoding: str = "utf-8-sig") -> pd.DataFrame:
        df = pd.read_csv(
            handle,
            sep=";",
            encoding=encoding,
            header=[0, 1],
            skiprows=[2],
            dtype=str,
        )
        df.columns = _flatten_anp_columns(df.columns)
        df = df.dropna(how="all")
        if "Período" not in df.columns:
            raise ANPIngestionError("ANP partition is missing the production period")
        periods = df["Período"].astype("string")
        valid = periods.str.fullmatch(r"\d{4}[/\-]\d{2}").fillna(False)
        dates = pd.to_datetime(
            periods.str.replace("/", "-", regex=False) + "-01", errors="coerce"
        )
        if not valid.all() or dates.isna().any():
            raise ANPIngestionError("Invalid ANP production period; no rows accepted")
        try:
            WellProductionLoader().load(df)
        except (KeyError, ValueError) as exc:
            raise ANPIngestionError(
                "Invalid or incomplete ANP production observations"
            ) from exc
        return df.reset_index(drop=True)


def _flatten_anp_columns(columns) -> list[str]:
    flattened = []
    current_top = ""
    for top, sub in columns:
        top_text = "" if str(top).startswith("Unnamed") else str(top).strip()
        sub_text = "" if str(sub).startswith("Unnamed") else str(sub).strip()
        if top_text:
            current_top = top_text
        base = top_text or current_top
        if sub_text and sub_text.lower() != base.lower():
            flattened.append(f"{base} {sub_text}".strip())
        else:
            flattened.append(base.strip())
    return flattened


def _location_source_from_name(name: str) -> str:
    normalized = name.lower()
    if "presal" in normalized or "pre-sal" in normalized:
        return "presal"
    if "terra" in normalized:
        return "terra"
    if "mar" in normalized:
        return "mar"
    return "unknown"


def _deduplicate_expected_overlaps(df: pd.DataFrame) -> pd.DataFrame:
    keys = ["Campo", "Nome Poço ANP", "Período"]
    if any(key not in df.columns for key in keys):
        return df
    duplicated = df.duplicated(keys, keep=False)
    if not duplicated.any():
        return df

    duplicate_groups = df.loc[duplicated].groupby(keys, dropna=False)
    unexpected = []
    for _, group in duplicate_groups:
        sources = set(group["location_source"].dropna().astype(str))
        if not sources <= {"mar", "presal"} or sources != {"mar", "presal"}:
            unexpected.append(group)

    if unexpected:
        sample = pd.concat(unexpected, ignore_index=True)
        sample = sample.loc[:, keys + ["location_source"]].head(5)
        raise ValueError(
            "unexpected duplicate ANP production keys across partitions: "
            f"{sample.to_dict(orient='records')}"
        )

    priority = df["location_source"].map({"presal": 0, "terra": 1, "mar": 2})
    deduped = (
        df.assign(_location_priority=priority.fillna(9))
        .sort_values(keys + ["_location_priority"])
        .drop_duplicates(keys, keep="first")
        .drop(columns=["_location_priority"])
        .sort_index()
        .reset_index(drop=True)
    )
    return deduped
