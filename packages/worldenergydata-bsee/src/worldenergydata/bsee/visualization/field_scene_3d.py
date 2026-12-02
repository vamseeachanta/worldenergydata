# ABOUTME: Builds a 3D field architecture scene (hosts, well paths, pipelines, seabed)
# ABOUTME: from public BSEE and BOEM files and renders it as one three.js HTML page.
"""3D field architecture scene from public regulator data.

The scene shows, in one local metric frame, what the public record holds for a
Gulf of America field:

* host facilities from BSEE Platform Structures, typed with the structure
  codes of the live file (``bsee.data.models.structure_types``);
* borehole paths from BSEE survey stations or labelled estimates. Estimated
  branches start at a published kickoff on an identifiable parent survey;
* pipeline routes from the BSEE pipeline location points;
* a seabed interpolated from the water depths in the same records.

Frame: ``x`` east, ``y`` north, ``z`` up, metres, with ``z = 0`` at sea level
and the origin at the field's main host. Longitude and latitude are used as
published (NAD 27) and projected with a local tangent approximation on the
Clarke 1866 ellipsoid, which is accurate to well under a metre per kilometre
at field scale.

Everything here is standard library only. The readers stream the large BSEE
text files, so a field scene builds in about a minute without pandas.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import struct
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from itertools import pairwise
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from ..data.models.structure_types import (
    BSEE_STRUCTURE_TYPES,
    HOST_CODES,
    host_type,
    structure_type_label,
)
from .well_path_export import minimum_curvature

__all__ = [
    "BSEE_STRUCTURE_TYPES",
    "HOST_CODES",
    "build_scene",
    "render_field_scene_html",
    "structure_type_label",
]

SCHEMA_VERSION = "1.0"
THREE_VERSION = "0.160.0"
FT_TO_M = 0.3048

_TEMPLATE = Path(__file__).parent / "templates" / "field_scene_3d.html"

BOREHOLE_STATUS = {
    "COM": "Completed",
    "PA": "Permanently abandoned",
    "TA": "Temporarily abandoned",
    "ST": "Sidetracked",
    "DRL": "Drilling",
    "DSI": "Drilling suspended",
    "CNL": "Cancelled",
    "APD": "Permit approved",
    "AST": "Sidetrack approved",
    "BP": "Bypassed",
    "VCW": "Volume chamber well",
    "CT": "Core test",
}

PIPELINE_PRODUCTS = {
    "OIL": "Oil",
    "GAS": "Gas",
    "BLKO": "Bulk oil",
    "BLKG": "Bulk gas",
    "G/C": "Gas and condensate",
    "G/O": "Gas and oil",
    "LIFT": "Gas lift",
    "INJ": "Gas injection",
    "H2O": "Water",
    "UMB": "Umbilical",
    "UMBH": "Umbilical (hydraulic)",
    "UMBC": "Umbilical (chemical)",
    "UMBE": "Umbilical (electrical)",
    "UBEH": "Umbilical (electro-hydraulic)",
    "CBLC": "Communications cable (non-umbilical)",
    "CHEM": "Chemical",
    "SERV": "Service",
    "TEST": "Test",
    "COND": "Condensate",
    "SPLY": "Supply",
    "CSNG": "Casing",
    "SULF": "Sulphur",
    "FLG": "Flare gas",
    "LGER": "Lift gas return",
    "METH": "Methanol",
    "NGL": "Natural gas liquids",
}

PIPELINE_STATUS = {
    "ACT": "Active",
    "PROP": "Proposed",
    "OUT": "Out of service",
    "ABN": "Abandoned",
    "REM": "Removed",
    "PABN": "Proposed abandonment",
    "PREM": "Proposed removal",
    "COMB": "Combined",
    "CNCL": "Cancelled",
    "RELQ": "Relinquished",
}
# Statuses for a line that is installed and not yet taken out of use.
IN_PLACE_STATUSES = frozenset({"ACT", "COMB", "PABN", "PREM"})

WELL_STYLES: dict[str, dict[str, Any]] = {
    "near_host_survey": {
        "label": "Wellhead within 250 m of a present host; BSEE survey stations",
        "color": "#35c2d1",
        "dashed": False,
    },
    "remote_survey": {
        "label": "Wellhead over 250 m from a present host; BSEE survey stations",
        "color": "#e45756",
        "dashed": False,
    },
    "estimated": {
        "label": "Estimated borehole path",
        "color": "#f2b701",
        "dashed": True,
    },
}

PIPELINE_STYLES: dict[str, dict[str, Any]] = {
    "oil": {"label": "Oil and bulk oil", "color": "#54a24b", "radius_km": 0.022},
    "gas": {"label": "Gas and bulk gas", "color": "#b279a2", "radius_km": 0.022},
    "service": {
        "label": "Umbilical, lift gas, water and service",
        "color": "#9d755d",
        "radius_km": 0.012,
    },
    "proposed": {
        "label": "Proposed, not yet built",
        "color": "#d8d8d8",
        "radius_km": 0.012,
    },
    "out_of_service": {
        "label": "Abandoned, removed or out of service",
        "color": "#66757f",
        "radius_km": 0.012,
    },
}

# ---------------------------------------------------------------------------
# Geometry helpers (pure functions)
# ---------------------------------------------------------------------------
_CLARKE_A = 6378206.4
_CLARKE_F = 1.0 / 294.9786982


@dataclass(frozen=True)
class LocalFrame:
    """Local east-north frame in metres about a longitude and latitude origin."""

    lon0: float
    lat0: float

    def _radii(self) -> tuple[float, float]:
        e2 = _CLARKE_F * (2.0 - _CLARKE_F)
        s = math.sin(math.radians(self.lat0))
        w = math.sqrt(1.0 - e2 * s * s)
        return _CLARKE_A * (1.0 - e2) / w**3, _CLARKE_A / w  # meridian, prime vertical

    def xy(self, lon: float, lat: float) -> tuple[float, float]:
        """Project to metres east and north of the origin."""
        m, n = self._radii()
        x = math.radians(lon - self.lon0) * n * math.cos(math.radians(self.lat0))
        y = math.radians(lat - self.lat0) * m
        return x, y

    def lonlat(self, x: float, y: float) -> tuple[float, float]:
        """Inverse of :meth:`xy`."""
        m, n = self._radii()
        lon = self.lon0 + math.degrees(x / (n * math.cos(math.radians(self.lat0))))
        return lon, self.lat0 + math.degrees(y / m)


def quadrant_to_azimuth(ns: str, degrees: float, minutes: float, ew: str) -> float:
    """Convert a BSEE quadrant bearing (for example N 35 30 E) to azimuth degrees.

    The bearing is measured from the north or south axis toward east or west.
    """
    angle = float(degrees) + float(minutes) / 60.0
    ns, ew = (ns or "N").strip().upper(), (ew or "E").strip().upper()
    if ns == "N":
        az = angle if ew == "E" else 360.0 - angle
    else:
        az = 180.0 - angle if ew == "E" else 180.0 + angle
    return az % 360.0


def survey_path_from_positions(
    stations: Sequence[dict[str, float]],
    frame: LocalFrame,
    rkb_m: float,
) -> list[tuple[float, float, float]]:
    """Well path from BSEE stations using the published station positions.

    Each station carries its own ``lon``, ``lat`` and ``tvd_ft``. Depth is
    referenced to the rig floor, so ``rkb_m`` (rig floor above sea level) is
    added back to place ``z`` on a sea level datum.
    """
    return [
        (*frame.xy(st["lon"], st["lat"]), rkb_m - st["tvd_ft"] * FT_TO_M)
        for st in stations
    ]


def survey_path_minimum_curvature(
    stations: Sequence[dict[str, float]],
    surface_xy: tuple[float, float],
    rkb_m: float,
) -> list[tuple[float, float, float]]:
    """Well path recomputed from measured depth, inclination and azimuth.

    Uses the package minimum-curvature routine, whose ``x`` is the north
    component and ``y`` the east component, in feet. The routine starts at zero
    depth, so the first station's true vertical depth is added back.
    """
    pts = minimum_curvature(
        {"md": st["md_ft"], "inc": st["inc_deg"], "az": st["az_deg"]} for st in stations
    )
    sx, sy = surface_xy
    top = rkb_m - stations[0]["tvd_ft"] * FT_TO_M if stations else rkb_m
    return [
        (sx + p["y"] * FT_TO_M, sy + p["x"] * FT_TO_M, top - p["z"] * FT_TO_M)
        for p in pts
    ]


def max_path_difference(
    a: Sequence[tuple[float, float, float]], b: Sequence[tuple[float, float, float]]
) -> float:
    """Largest station-to-station distance between two paths of equal length."""
    return max((math.dist(p, q) for p, q in zip(a, b, strict=True)), default=0.0)


def estimate_build_hold_path(
    surface_xy: tuple[float, float],
    bottom_xy: tuple[float, float],
    tvd_ss_m: float,
    water_depth_m: float,
    *,
    kickoff_below_mudline_m: float = 300.0,
    build_radius_m: float = 573.0,
) -> list[tuple[float, float, float]]:
    """Estimate a path when only surface and bottom-hole locations are public.

    The profile is vertical to a kickoff point below the mudline, then a
    circular build, then a straight hold to the bottom-hole location. A build
    radius of 573 m equals 3 degrees per 30 m. If the target is too close for
    that radius, the radius is reduced; if the well is vertical the path is a
    straight line. This is an assumed shape, not survey data.
    """
    sx, sy = surface_xy
    bx, by = bottom_xy
    reach = math.hypot(bx - sx, by - sy)
    total = tvd_ss_m
    if reach < 1.0:
        return [(sx, sy, 0.0), (sx, sy, -total)]
    ux, uy = (bx - sx) / reach, (by - sy) / reach
    kop = min(water_depth_m + kickoff_below_mudline_m, total * 0.8)
    drop = total - kop
    radius = build_radius_m
    # Feasible only if the target lies outside the build circle.
    for _ in range(40):
        if math.hypot(reach - radius, drop) >= radius:
            break
        radius *= 0.8
    d = math.hypot(reach - radius, drop)
    theta = math.atan2(drop, radius - reach) - math.acos(min(1.0, radius / d))
    theta = max(0.0, theta)
    pts = [(sx, sy, 0.0), (sx, sy, -kop)]
    steps = max(2, int(math.degrees(theta) / 3.0))
    for i in range(1, steps + 1):
        t = theta * i / steps
        h = radius * (1.0 - math.cos(t))
        v = kop + radius * math.sin(t)
        pts.append((sx + ux * h, sy + uy * h, -v))
    pts.append((bx, by, -total))
    return pts


def path_length(points: Sequence[tuple[float, float, float]]) -> float:
    """Polyline length in the units of the points."""
    return sum(math.dist(points[i], points[i + 1]) for i in range(len(points) - 1))


def trim_above(
    points: Sequence[tuple[float, float, float]], z_top: float
) -> list[tuple[float, float, float]]:
    """Drop the part of a path above ``z_top`` and start it exactly there."""
    out: list[tuple[float, float, float]] = []
    for i, p in enumerate(points):
        if p[2] <= z_top:
            if not out and i > 0 and points[i - 1][2] > z_top:
                q = points[i - 1]
                t = (q[2] - z_top) / (q[2] - p[2])
                out.append((q[0] + (p[0] - q[0]) * t, q[1] + (p[1] - q[1]) * t, z_top))
            out.append(p)
    return out


def simplify_path(
    points: Sequence[tuple[float, float, float]], tolerance: float
) -> list[tuple[float, float, float]]:
    """Douglas-Peucker simplification in 3D; end points are always kept."""
    if len(points) < 3:
        return list(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        i0, i1 = stack.pop()
        a, b = points[i0], points[i1]
        ab = [b[k] - a[k] for k in range(3)]
        ab2 = sum(c * c for c in ab) or 1e-12
        worst, idx = 0.0, -1
        for i in range(i0 + 1, i1):
            ap = [points[i][k] - a[k] for k in range(3)]
            t = max(0.0, min(1.0, sum(ap[k] * ab[k] for k in range(3)) / ab2))
            dist = math.dist(points[i], [a[k] + ab[k] * t for k in range(3)])
            if dist > worst:
                worst, idx = dist, i
        if worst > tolerance:
            keep[idx] = True
            stack.extend(((i0, idx), (idx, i1)))
    return [p for p, k in zip(points, keep, strict=True) if k]


@dataclass
class SeabedGrid:
    """Regular grid of seabed elevation (metres, negative down)."""

    x0: float
    y0: float
    dx: float
    dy: float
    nx: int
    ny: int
    z: list[float] = field(default_factory=list)

    def at(self, x: float, y: float) -> float:
        """Bilinear elevation at a point, clamped to the grid edge."""
        fx = min(max((x - self.x0) / self.dx, 0.0), self.nx - 1.000001)
        fy = min(max((y - self.y0) / self.dy, 0.0), self.ny - 1.000001)
        i, j = int(fx), int(fy)
        tx, ty = fx - i, fy - j
        k = j * self.nx + i
        z00, z10 = self.z[k], self.z[k + 1]
        z01, z11 = self.z[k + self.nx], self.z[k + self.nx + 1]
        return (z00 * (1 - tx) + z10 * tx) * (1 - ty) + (z01 * (1 - tx) + z11 * tx) * ty


def interpolate_seabed(
    controls: Sequence[tuple[float, float, float]],
    extent_x: tuple[float, float],
    extent_y: tuple[float, float],
    *,
    n: int = 36,
    power: float = 2.0,
    smoothing_m: float = 400.0,
) -> SeabedGrid:
    """Inverse-distance seabed from ``(x, y, water_depth_m)`` control points.

    This is an interpolation of point water depths, not a bathymetry survey.
    """
    if not controls:
        raise ValueError("at least one water-depth control point is required")
    dx = (extent_x[1] - extent_x[0]) / (n - 1)
    dy = (extent_y[1] - extent_y[0]) / (n - 1)
    grid = SeabedGrid(extent_x[0], extent_y[0], dx, dy, n, n)
    s2 = smoothing_m * smoothing_m
    for j in range(n):
        y = extent_y[0] + j * dy
        for i in range(n):
            x = extent_x[0] + i * dx
            wsum = zsum = 0.0
            for cx, cy, depth in controls:
                w = 1.0 / ((x - cx) ** 2 + (y - cy) ** 2 + s2) ** (power / 2.0)
                wsum += w
                zsum += w * depth
            grid.z.append(round(-zsum / wsum, 1))
    return grid


# ---------------------------------------------------------------------------
# Readers for the public files
# ---------------------------------------------------------------------------
def _num(value: Any) -> float | None:
    try:
        text = str(value).strip()
        return float(text) if text else None
    except ValueError:
        return None


def _rows(path: Path) -> Iterator[dict[str, str]]:
    with path.open(encoding="latin-1", newline="") as fh:
        yield from csv.DictReader(fh)


def _date_iso(text: str | None) -> str:
    text = (text or "").strip().split(" ")[0]
    if not text:
        return ""
    try:
        return datetime.strptime(text, "%m/%d/%Y").date().isoformat()
    except ValueError:
        return text


def read_field_blocks(deepqual_path: Path, field_code: str) -> dict[str, Any]:
    """Blocks, nickname and field-level dates of a BSEE deepwater field."""
    blocks: list[tuple[str, str]] = []
    info: dict[str, Any] = {}
    for row in _rows(deepqual_path):
        if row["FIELD_NAME_CODE"].strip() != field_code:
            continue
        blocks.append((row["AREA_CODE"].strip(), row["BLOCK_NUMBER"].strip()))
        info = {
            "nickname": row["FLD_NICK_NAME"].strip(),
            "avg_water_depth_m": round((_num(row["FLD_AVG_WTR_DPTH"]) or 0) * FT_TO_M),
            "discovery_date": _date_iso(row["FLD_DISCVR_DATE"]),
            "first_production": _date_iso(row["FLD_FIRST_PROD"]),
        }
    if not blocks:
        raise ValueError(f"field {field_code} not found in {deepqual_path.name}")
    info["blocks"] = sorted(set(blocks))
    return info


def read_boreholes(
    path: Path, blocks: Iterable[tuple[str, str]]
) -> list[dict[str, Any]]:
    """Boreholes whose bottom-hole block is in ``blocks``."""
    wanted = set(blocks)
    out = []
    for row in _rows(path):
        key = (row["BOTM_AREA_CODE"].strip(), row["BOTM_BLOCK_NUMBER"].strip())
        if key not in wanted:
            continue
        lon, lat = _num(row["SURF_LONGITUDE"]), _num(row["SURF_LATITUDE"])
        if lon is None or lat is None:
            continue
        out.append(
            {
                "api12": row["API_WELL_NUMBER"].strip(),
                "suffix": row["WELL_NAME_SUFFIX"].strip(),
                "kickoff_md_ft": _num(row["WELL_BP_ST_KICKOFF_MD"]),
                "name": f"{key[0]} {key[1]} {row['WELL_NAME'].strip()} "
                f"{row['WELL_NAME_SUFFIX'].strip()}".strip(),
                "operator": row["COMPANY_NAME"].strip(),
                "status": row["BOREHOLE_STAT_CD"].strip(),
                "type_code": row["WELL_TYPE_CODE"].strip(),
                "spud_date": _date_iso(row["WELL_SPUD_DATE"]),
                "md_ft": _num(row["BH_TOTAL_MD"]),
                "tvd_ft": _num(row["WELL_BORE_TVD"]),
                "tvd_ss_ft": _num(row["WELL_TD_SS"]),
                "rkb_ft": _num(row["RKB_ELEVATION"]),
                "water_depth_ft": _num(row["WATER_DEPTH"]),
                "surf_lon": lon,
                "surf_lat": lat,
                "botm_lon": _num(row["BOTM_LONGITUDE"]),
                "botm_lat": _num(row["BOTM_LATITUDE"]),
            }
        )
    return out


def read_surveys(path: Path, apis: Iterable[str]) -> dict[str, list[dict[str, float]]]:
    """Directional survey stations per API number from ``dsptsdelimit.txt``.

    The file has no header. Columns: API, inclination degrees and minutes,
    measured depth, N/S code, direction degrees and minutes, E/W code, true
    vertical depth, longitude and latitude offsets from the surface location
    (degrees), and the longitude and latitude of the station itself.
    """
    wanted = set(apis)
    out: dict[str, list[dict[str, float]]] = defaultdict(list)
    with path.open(encoding="latin-1", newline="") as fh:
        for row in csv.reader(fh):
            if len(row) < 11 or row[0] not in wanted:
                continue
            md, tvd = _num(row[3]), _num(row[8])
            lon, lat = (_num(row[11]), _num(row[12])) if len(row) > 12 else (None, None)
            if md is None or tvd is None or lon is None or lat is None:
                continue
            out[row[0]].append(
                {
                    "md_ft": md,
                    "inc_deg": (_num(row[1]) or 0.0) + (_num(row[2]) or 0.0) / 60.0,
                    "az_deg": quadrant_to_azimuth(
                        row[4], _num(row[5]) or 0.0, _num(row[6]) or 0.0, row[7]
                    ),
                    "tvd_ft": tvd,
                    "lon": lon,
                    "lat": lat,
                }
            )
    for stations in out.values():
        stations.sort(key=lambda s: s["md_ft"])
    return dict(out)


def read_structures(
    path: Path, blocks: Iterable[tuple[str, str]], field_code: str | None = None
) -> list[dict[str, Any]]:
    """Platform structures located in the given blocks or filed under the field code.

    Both tests are needed. One deepwater field can hold structures filed under
    more than one field code, and a host can sit in a block that the field
    lease list does not name.
    """
    wanted = set(blocks)
    out = []
    for row in _rows(path):
        in_block = (row["AREA_CODE"].strip(), row["BLOCK_NUMBER"].strip()) in wanted
        if not in_block and not (
            field_code and row["FIELD_NAME_CODE"].strip() == field_code
        ):
            continue
        lon, lat = _num(row["LONGITUDE"]), _num(row["LATITUDE"])
        if lon is None or lat is None:
            continue
        code = row["STRUC_TYPE_CODE"].strip().upper()
        out.append(
            {
                "name": row["STRUCTURE_NAME"].strip(),
                "complex_id": row["COMPLEX_ID_NUM"].strip(),
                "struc_type_code": code,
                "type_label": structure_type_label(code),
                "host_type": host_type(code),
                "bsee_field_code": row["FIELD_NAME_CODE"].strip(),
                "area_block": f"{row['AREA_CODE'].strip()} {row['BLOCK_NUMBER'].strip()}",
                "operator": row["BUS_ASC_NAME"].strip(),
                "install_date": _date_iso(row["INSTALL_DATE"]),
                "removal_date": _date_iso(row["REMOVAL_DATE"]),
                "water_depth_ft": _num(row["WATER_DEPTH"]) or 0.0,
                "lon": lon,
                "lat": lat,
            }
        )
    return out


def read_pipeline_points(
    path: Path,
    lon_range: tuple[float, float],
    lat_range: tuple[float, float],
    seq_ranges: dict[str, tuple[int, int]] | None = None,
) -> dict[str, list[tuple[int, float, float]]]:
    """Complete source polylines whose bounds overlap the requested window.

    Returns ``{segment: [(sequence, lon, lat), ...]}`` ordered by sequence. If
    ``seq_ranges`` is given it is filled with the first and last sequence
    number of every segment in the whole file, so a caller can tell whether a
    route end inside the window is the true end of the segment.
    """
    out: dict[str, list[tuple[int, float, float]]] = defaultdict(list)
    for row in _rows(path):
        lon, lat = _num(row["LONGITUDE"]), _num(row["LATITUDE"])
        if lon is None or lat is None:
            continue
        seg = row["SEGMENT_NUM"].strip()
        seq = int(_num(row["ASBUILT_SEQ_NUM"]) or 0)
        if seq_ranges is not None:
            lo, hi = seq_ranges.get(seg, (seq, seq))
            seq_ranges[seg] = (min(lo, seq), max(hi, seq))
        out[seg].append((seq, lon, lat))
    # Keep outside vertices until edge clipping, even when both ends of a
    # crossing edge are outside or an intermediate vertex leaves the window.
    return {
        seg: sorted(pts)
        for seg, pts in out.items()
        if not (
            all(p[1] < lon_range[0] for p in pts)
            or all(p[1] > lon_range[1] for p in pts)
            or all(p[2] < lat_range[0] for p in pts)
            or all(p[2] > lat_range[1] for p in pts)
        )
    }


def read_dbf(path: Path) -> Iterator[dict[str, str]]:
    """Yield records of a dBase III table (the attribute file of a shapefile)."""
    with path.open("rb") as fh:
        header = fh.read(32)
        count, header_len, record_len = struct.unpack("<xxxxIHH20x", header)
        fields = []
        while True:
            desc = fh.read(32)
            if not desc or desc[0] == 0x0D:
                break
            name = desc[:11].split(b"\x00", 1)[0].decode("ascii", "replace")
            fields.append((name, desc[16]))
        fh.seek(header_len)
        for _ in range(count):
            record = fh.read(record_len)
            if len(record) < record_len:
                break
            if record[:1] == b"*":
                continue
            pos, row = 1, {}
            for name, size in fields:
                row[name] = record[pos : pos + size].decode("latin-1").strip()
                pos += size
            yield row


def read_pipeline_attributes(
    dbf_path: Path, segments: Iterable[str]
) -> dict[str, dict[str, str]]:
    """Segment attributes from the BOEM pipeline layer attribute table."""
    wanted = set(segments)
    out: dict[str, dict[str, str]] = {}
    for row in read_dbf(dbf_path):
        seg = (row.get("SEGMENT_NU") or row.get("SEGMENT_NUM") or "").strip()
        if seg in wanted and seg not in out:
            out[seg] = row
    return out


def read_pipeline_master(
    path: Path, segments: Iterable[str]
) -> dict[str, dict[str, str]]:
    """Segment origin, destination, status, size and product from ``pplmastdelimit.txt``.

    The file has no header; the positions used here are segment number (1),
    origin name, area and block (3 to 5), destination name, area and block
    (7 to 9), status (24), size code (25) and product (30).
    """
    wanted = set(segments)
    out: dict[str, dict[str, str]] = {}
    with path.open(encoding="latin-1", newline="") as fh:
        for row in csv.reader(fh):
            if len(row) < 30 or row[0].strip() not in wanted:
                continue
            c = [v.strip() for v in row]
            out[c[0]] = {
                "STATUS_COD": c[23],
                "PPL_SIZE_C": c[24],
                "PROD_CODE": c[29],
                "FROM_NAME": c[2],
                "TO_NAME": c[6],
                "FROM": " ".join(v for v in (c[3], c[4], c[2]) if v),
                "TO": " ".join(v for v in (c[7], c[8], c[6]) if v),
            }
    return out


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# Scene assembly
# ---------------------------------------------------------------------------
def pipeline_style(product: str, status: str) -> str:
    """Legend class for a pipeline segment from product and status codes."""
    status = (status or "").upper()
    if status == "PROP":
        return "proposed"
    if status and status not in IN_PLACE_STATUSES:
        return "out_of_service"
    product = (product or "").upper()
    if product in {"OIL", "BLKO", "COND", "G/O"}:
        return "oil"
    if product in {"GAS", "BLKG", "G/C"}:
        return "gas"
    return "service"


# Subsea component types that can be read from the origin and destination
# names in the BSEE pipeline masters. Each has a one-line plain description.
COMPONENT_TYPES: dict[str, dict[str, Any]] = {
    "plet": {
        "label": "PLET (pipeline end termination)",
        "plain": "A skid on the end of a flowline that gives it one connection "
        "point, so a jumper can link it to a well or a manifold.",
        "color": "#ff8c42",
        "shape": "box",
        "size_km": 0.09,
    },
    "plem": {
        "label": "PLEM (pipeline end manifold)",
        "plain": "An end structure with more than one connection, so several "
        "lines or wells can join one pipeline.",
        "color": "#ffd23f",
        "shape": "box",
        "size_km": 0.11,
    },
    "manifold": {
        "label": "Manifold",
        "plain": "A seabed structure that gathers the flow of several wells "
        "into one or two flowlines.",
        "color": "#3bceac",
        "shape": "box",
        "size_km": 0.14,
    },
    "subsea_well": {
        "label": "Subsea well (tree)",
        "plain": "The well end of a line. The subsea tree is the valve block "
        "on the wellhead that opens and shuts the well.",
        "color": "#ee4266",
        "shape": "cone",
        "size_km": 0.09,
    },
    "umbilical_termination": {
        "label": "Umbilical termination (UTA, UTH, SUTA, SDU)",
        "plain": "Where an umbilical ends and its hydraulic, chemical and "
        "electrical lines are shared out to the wells.",
        "color": "#c3a6ff",
        "shape": "sphere",
        "size_km": 0.08,
    },
    "sled": {
        "label": "Pipeline sled",
        "plain": "An end or in-line structure laid with the pipeline that "
        "carries a valve or a connection hub.",
        "color": "#8ecae6",
        "shape": "box",
        "size_km": 0.08,
    },
    "tie_in": {
        "label": "Subsea tie-in (SSTI)",
        "plain": "A point on the seabed where one pipeline joins another.",
        "color": "#f4f1de",
        "shape": "sphere",
        "size_km": 0.08,
    },
}

_COMPONENT_PATTERNS: tuple[tuple[str, str], ...] = (
    ("plem", r"\bPLEM"),
    ("plet", r"\bPLET|\bPLE\b"),
    ("umbilical_termination", r"\bS?UTA\b|\bUTH|\bSUDA\b|\bSDU\b|\bETU"),
    ("manifold", r"MANIFO|\bMFD|\bMFLD"),
    ("sled", r"SLED"),
    ("tie_in", r"\bSSTI\b"),
    ("subsea_well", r"\bSSW|\bWELL\b|\bSS WELL"),
)
_SURFACE_PATTERN = r"PLAT|TLP|FPU|FPS\b|MOPU|SPAR|^A$|^[A-Z] ?\(|^A[- ]"


def classify_component(name: str | None) -> str | None:
    """Component type named by a pipeline origin or destination, or ``None``.

    Surface facilities, cut ends and names that state no component type return
    ``None``. The match is on the operator's free text, so it is a reading of
    the record, not a regulator classification.
    """
    text = (name or "").strip().upper()
    if not text or re.search(_SURFACE_PATTERN, text):
        return None
    for key, pattern in _COMPONENT_PATTERNS:
        if re.search(pattern, text):
            return key
    return None


def pipeline_size_label(code: str) -> str:
    """Preserve the BSEE enumeration when a diameter is not established."""
    if not code:
        return ""
    label = f"BSEE size code {code}"
    # BSEE pipeline masters field definitions, PPL_SIZE_CODE.
    return f"2 1/2 or 2 7/8 in ({label})" if code == "02" else label


def _round_pts(points: Iterable[tuple[float, float, float]]) -> list[list[float]]:
    return [[round(p[0], 1), round(p[1], 1), round(p[2], 1)] for p in points]


def _metres(feet: float | None) -> float | None:
    return round(feet * FT_TO_M, 1) if feet is not None else None


def _branch_tie_point(
    bh: dict[str, Any],
    original: dict[str, Any] | None,
    stations: Sequence[dict[str, float]],
    frame: LocalFrame,
) -> tuple[float, float, float] | None:
    """Interpolate only a first sidetrack/bypass on its unique original bore."""
    md = bh["kickoff_md_ft"]
    if (
        md is None
        or not bh["api12"].endswith("01")
        or bh["suffix"] not in {"ST01BP00", "ST00BP01"}
        or original is None
        or original["api12"] != bh["api12"][:10] + "00"
        or original["suffix"] != "ST00BP00"
        or bh["rkb_ft"] is None
        or bh["rkb_ft"] != original["rkb_ft"]
    ):
        return None
    for a, b in pairwise(stations):
        if a["md_ft"] <= md <= b["md_ft"] and b["md_ft"] > a["md_ft"]:
            fraction = (md - a["md_ft"]) / (b["md_ft"] - a["md_ft"])
            left, right = survey_path_from_positions(
                [a, b], frame, original["rkb_ft"] * FT_TO_M
            )
            return tuple(p + fraction * (q - p) for p, q in zip(left, right, strict=True))
    return None


def build_well(
    bh: dict[str, Any],
    stations: Sequence[dict[str, float]] | None,
    frame: LocalFrame,
    hosts_xy: Sequence[tuple[float, float]],
    *,
    original: dict[str, Any] | None = None,
    original_stations: Sequence[dict[str, float]] = (),
    simplify_tolerance_m: float = 1.0,
) -> dict[str, Any] | None:
    """Build one scene well from a borehole record and optional survey stations."""
    sxy = frame.xy(bh["surf_lon"], bh["surf_lat"])
    if not bh["water_depth_ft"]:
        return None
    water_m = bh["water_depth_ft"] * FT_TO_M
    nearest_host_m = min(math.dist(sxy, h) for h in hosts_xy)
    check_m: float | None = None

    if stations and len(stations) >= 2:
        if bh["rkb_ft"] is None:
            return None
        rkb_m = bh["rkb_ft"] * FT_TO_M
        pts = survey_path_from_positions(stations, frame, rkb_m)
        # Independent check: recompute from inclination and direction, starting
        # at the first published station.
        check_m = max_path_difference(
            pts, survey_path_minimum_curvature(stations, pts[0][:2], rkb_m)
        )
        style = "near_host_survey" if nearest_host_m <= 250 else "remote_survey"
        basis = (
            f"{len(stations)} BSEE directional survey stations, positions as "
            "published by BSEE"
        )
    else:
        if (
            bh["botm_lon"] is None or bh["botm_lat"] is None
            or bh["tvd_ss_ft"] is None or bh["tvd_ss_ft"] <= bh["water_depth_ft"]
        ):
            return None
        bxy = frame.xy(bh["botm_lon"], bh["botm_lat"])
        tvd_ss_m = bh["tvd_ss_ft"] * FT_TO_M
        if (
            bh["kickoff_md_ft"] is not None
            or bh["suffix"] != "ST00BP00"
            or not bh["api12"].endswith("00")
        ):
            tie = _branch_tie_point(bh, original, original_stations, frame)
            if tie is None:
                return None
            pts = [tie, (*bxy, -tvd_ss_m)]
            basis = (
                f"estimated: straight segment from kickoff at {bh['kickoff_md_ft']:g} ft "
                f"MD (rig floor) on the survey of API {original['api12']} "
                "to the published bottom-hole location"
            )
        else:
            pts = estimate_build_hold_path(sxy, bxy, tvd_ss_m, water_m)
            basis = (
                "estimated: build-and-hold path between the published surface and "
                "bottom-hole locations"
            )
        style = "estimated"

    # Proximity and installation dates alone do not document a platform connection.
    pts = trim_above(pts, -water_m)
    if len(pts) < 2:
        return None
    reach = max((math.dist(p[:2], pts[0][:2]) for p in pts), default=0.0)
    pts = simplify_path(pts, simplify_tolerance_m)
    return {
        "api12": bh["api12"],
        "name": bh["name"],
        "status": bh["status"],
        "status_label": BOREHOLE_STATUS.get(
            bh["status"], bh["status"] or "Status not stated"
        ),
        "spud_year": bh["spud_date"][:4] if bh["spud_date"] else "",
        "style": style,
        "nearest_host_m": nearest_host_m,
        "path_basis": basis,
        "n_stations": len(stations) if stations else 0,
        "md_m": _metres(bh["md_ft"]),
        "tvd_rig_m": _metres(bh["tvd_ft"]),
        "tvd_ss_m": _metres(bh["tvd_ss_ft"]),
        "survey_md_rig_m": _metres(stations[-1]["md_ft"]) if stations else None,
        "survey_tvd_rig_m": _metres(stations[-1]["tvd_ft"]) if stations else None,
        "water_depth_m": round(water_m, 1),
        "reach_m": round(reach, 1),
        "survey_check_m": None if check_m is None else round(check_m, 1),
        "points": _round_pts(pts),
    }


def _clip_runs(
    pts: Sequence[tuple[float, float]], ex: tuple[float, float], ey: tuple[float, float]
) -> list[list[tuple[float, float]]]:
    """Clip consecutive source edges to the rectangle and join at visible vertices."""
    runs: list[list[tuple[float, float]]] = []
    continuing = False
    for a, b in pairwise(pts):
        if a == b:
            continue
        # Intersect the edge's parameter interval with each axis-aligned slab.
        enter, leave = 0.0, 1.0
        for axis, (lo, hi) in enumerate((ex, ey)):
            delta = b[axis] - a[axis]
            if delta == 0:
                if not lo <= a[axis] <= hi:
                    leave = 0.0
                    break
            else:
                t0, t1 = sorted(((lo - a[axis]) / delta, (hi - a[axis]) / delta))
                enter, leave = max(enter, t0), min(leave, t1)
        if enter >= leave:
            continuing = False
            continue
        dx, dy = b[0] - a[0], b[1] - a[1]
        start = a if enter == 0 else (a[0] + enter * dx, a[1] + enter * dy)
        stop = b if leave == 1 else (a[0] + leave * dx, a[1] + leave * dy)
        if not continuing:
            runs.append([start])
        runs[-1].append(stop)
        continuing = leave == 1
    return runs


def _densify(
    pts: Sequence[tuple[float, float]], step: float
) -> list[tuple[float, float]]:
    out = [pts[0]]
    for a, b in zip(pts, pts[1:], strict=False):
        n = max(1, int(math.dist(a, b) / step))
        out.extend(
            (a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n)
            for i in range(1, n + 1)
        )
    return out


def build_scene(
    *,
    title: str,
    field_code: str,
    field_info: dict[str, Any],
    boreholes: Sequence[dict[str, Any]],
    surveys: dict[str, list[dict[str, float]]],
    structures: Sequence[dict[str, Any]],
    pipeline_points: dict[str, list[tuple[int, float, float]]] | None = None,
    pipeline_attributes: dict[str, dict[str, str]] | None = None,
    pipeline_seq_ranges: dict[str, tuple[int, int]] | None = None,
    sources: Sequence[dict[str, str]] = (),
    margin_m: float = 2500.0,
    generated_utc: str = "",
) -> dict[str, Any]:
    """Assemble the scene dictionary that the HTML template renders."""
    hosts = [
        s
        for s in structures
        if s["struc_type_code"] in HOST_CODES and not s["removal_date"]
    ]
    if not hosts:
        raise ValueError("no in-place host structure found for the field")
    main = min(hosts, key=lambda s: s["install_date"] or "9999")
    frame = LocalFrame(main["lon"], main["lat"])

    scene_structures = []
    for s in structures:
        x, y = frame.xy(s["lon"], s["lat"])
        is_host = s in hosts
        label = (
            f"{s['name']} ({s['type_label']})" if s["name"] else s["type_label"]
        )
        scene_structures.append(
            {
                "role": "host" if is_host else "other",
                "label": label,
                "x": round(x, 1),
                "y": round(y, 1),
                "water_depth_m": round(s["water_depth_ft"] * FT_TO_M, 1),
                **{
                    k: s[k]
                    for k in (
                        "name",
                        "complex_id",
                        "struc_type_code",
                        "type_label",
                        "host_type",
                        "area_block",
                        "operator",
                        "install_date",
                        "removal_date",
                    )
                },
            }
        )
    hosts_xy = [frame.xy(s["lon"], s["lat"]) for s in hosts]

    by_api = {bh["api12"]: bh for bh in boreholes}
    wells = []
    for api, bh in by_api.items():
        original_api = api[:10] + "00"
        well = build_well(
            bh, surveys.get(api), frame, hosts_xy,
            original=by_api.get(original_api),
            original_stations=surveys.get(original_api, ()),
        )
        if well is not None:
            wells.append(well)
    n_not_drawn = len(boreholes) - len(wells)
    wells.sort(key=lambda w: w["api12"])

    xs = [p[0] for w in wells for p in w["points"]] + [s["x"] for s in scene_structures]
    ys = [p[1] for w in wells for p in w["points"]] + [s["y"] for s in scene_structures]
    zs = [p[2] for w in wells for p in w["points"]]
    ex = (math.floor(min(xs) - margin_m), math.ceil(max(xs) + margin_m))
    ey = (math.floor(min(ys) - margin_m), math.ceil(max(ys) + margin_m))

    # Seabed control: one point per distinct wellhead location plus structures.
    controls: dict[tuple[int, int], tuple[float, float, float]] = {}
    for bh in boreholes:
        if bh["water_depth_ft"]:
            x, y = frame.xy(bh["surf_lon"], bh["surf_lat"])
            controls[(round(x / 50), round(y / 50))] = (
                x,
                y,
                bh["water_depth_ft"] * FT_TO_M,
            )
    for s in scene_structures:
        if s["water_depth_m"]:
            controls[(round(s["x"] / 50), round(s["y"] / 50))] = (
                s["x"],
                s["y"],
                s["water_depth_m"],
            )
    seabed = interpolate_seabed(list(controls.values()), ex, ey)

    pipelines = []
    found: dict[tuple[str, str, int, int], dict[str, Any]] = {}

    def note_component(name: str, xy: tuple[float, float], seg: str, end: str) -> None:
        kind = classify_component(name)
        if kind is None:
            return
        key = (
            kind, " ".join(name.casefold().split()),
            round(xy[0] / 30), round(xy[1] / 30),
        )
        item = found.setdefault(
            key,
            {
                "type": kind,
                "names": [],
                "segments": [],
                "x": round(xy[0], 1),
                "y": round(xy[1], 1),
                "z": round(seabed.at(*xy) + 12.0, 1),
            },
        )
        if name not in item["names"]:
            item["names"].append(name)
        if seg not in item["segments"]:
            item["segments"].append(seg)

    for seg, raw in sorted((pipeline_points or {}).items()):
        attrs = (pipeline_attributes or {}).get(seg, {})
        plan = [frame.xy(lon, lat) for _, lon, lat in raw]
        first_seq, last_seq = (pipeline_seq_ranges or {}).get(
            seg, (raw[0][0], raw[-1][0])
        )
        inside = [ex[0] <= p[0] <= ex[1] and ey[0] <= p[1] <= ey[1] for p in plan]
        status_code = attrs.get("STATUS_COD", "")
        # A component is placed only at a true end of a segment that is in place.
        if len(plan) >= 2 and status_code in IN_PLACE_STATUSES:
            if raw[0][0] == first_seq and inside[0]:
                note_component(attrs.get("FROM_NAME", ""), plan[0], seg, "origin")
            if raw[-1][0] == last_seq and inside[-1]:
                note_component(attrs.get("TO_NAME", ""), plan[-1], seg, "destination")
        product = attrs.get("PROD_CODE", "")
        status = attrs.get("STATUS_COD", attrs.get("STATUS_CODE", ""))
        size_code = attrs.get("PPL_SIZE_C") or attrs.get("PPL_SIZE_CODE", "")
        origin = attrs.get("FROM") or attrs.get("FROM_NAME") or "unrecorded origin"
        destination = attrs.get("TO") or attrs.get("TO_NAME") or "unrecorded destination"
        for run in _clip_runs(plan, ex, ey):
            dense = _densify(run, 250.0)
            pts = [(x, y, seabed.at(x, y) + 8.0) for x, y in dense]
            pipelines.append(
                {
                    "segment": seg,
                    "style": pipeline_style(product, status),
                    "product": product,
                    "product_label": PIPELINE_PRODUCTS.get(
                        product, product or "Product not stated"
                    ),
                    "status_label": PIPELINE_STATUS.get(status, status or "not stated"),
                    "size_code": size_code,
                    "size_label": pipeline_size_label(size_code),
                    "operator": attrs.get("SDE_COMPAN", attrs.get("COMPANY_NAME", "")),
                    "from_to": f"From {origin} to {destination}",
                    "points": _round_pts(pts),
                }
            )

    components = []
    for item in sorted(found.values(), key=lambda c: (c["type"], c["x"], c["y"])):
        meta = COMPONENT_TYPES[item["type"]]
        components.append(
            {
                **item,
                "name": " / ".join(item["names"]),
                "type_label": meta["label"],
                "plain": meta["plain"],
            }
        )
    component_counts = {
        key: sum(1 for c in components if c["type"] == key) for key in COMPONENT_TYPES
    }
    component_words = ", ".join(
        f"{n} {COMPONENT_TYPES[k]['label']}" for k, n in component_counts.items() if n
    )

    n_survey = sum(1 for w in wells if w["style"] != "estimated")
    n_est = len(wells) - n_survey
    n_host = sum(1 for w in wells if w["nearest_host_m"] <= 250)
    checks = sorted(
        w["survey_check_m"] for w in wells if w["survey_check_m"] is not None
    )
    median_check = checks[len(checks) // 2] if checks else None
    host_scene = [s for s in scene_structures if s["role"] == "host"]
    host_words = "; ".join(
        f"{s['label']}: {s['type_label']}, BSEE code {s['struc_type_code']}, "
        f"{round(s['water_depth_m'])} m water depth"
        for s in host_scene
    )
    fidelity = [
        {
            "item": "Well paths",
            "statement": (
                f"{n_survey} of {len(wells)} boreholes are drawn from BSEE directional "
                f"survey stations (measured depth, inclination, direction, true vertical "
                f"depth and station positions as published). {n_est} paths are estimated. "
                "Estimated branches start at a published kickoff on the parent survey."
                + (
                    f" {n_not_drawn} more boreholes are omitted where the public records "
                    "do not establish a submerged path or branch tie point."
                    if n_not_drawn
                    else ""
                )
                + (
                    f" A minimum-curvature recomputation from inclination and direction "
                    f"differs from the published positions by a median of {median_check} m "
                    "at the worst station of each well."
                    if median_check is not None
                    else ""
                )
            ),
        },
        {
            "item": "Wellhead position",
            "statement": (
                f"{n_host} drawn boreholes have a surface location within 250 m of a present host. "
                "No platform connection is documented in these records. Traces are clipped at "
                "the mudline or start at the first available submerged station or branch kickoff."
            ),
        },
        {
            "item": "Host facilities",
            "statement": host_words
            + ". Position, type, water depth and install date are the BSEE Platform Structures record. The marker is a symbol, not the hull shape.",
        },
        {
            "item": "Pipelines",
            "statement": (
                f"{len(pipelines)} segment runs follow the plan route points in the BSEE "
                "pipeline location file. That file has no depth, so each route is draped "
                "on the interpolated seabed. The hover label gives the recorded product "
                "and segment endpoints."
            ),
        },
        {
            "item": "Subsea components",
            "statement": (
                (
                    f"{len(components)} markers: {component_words}. "
                    if components
                    else "No component is named at a segment end in view. "
                )
                + "Each is read from the origin or destination name that the operator "
                "gave an in-place pipeline segment in the BSEE pipeline masters, and is "
                "placed at that end of the route. The type is a reading of free text, "
                "not a regulator classification, and a component with no pipeline "
                "segment ending on it is absent."
            ),
        },
        {
            "item": "Seabed",
            "statement": (
                f"Interpolated from {len(controls)} BSEE water-depth records at wellheads "
                "and structures (inverse distance). It is not a bathymetry survey and "
                "is flat-biased away from the wells."
            ),
        },
        {
            "item": "Coordinates",
            "statement": (
                "Longitude and latitude as published (NAD 27), projected to a local "
                "east-north frame in metres about the first host. Scene elevations "
                "are relative to sea level. Survey elevations use the rig-floor "
                "elevation in the borehole record."
            ),
        },
    ]
    # Open the view on the middle of the wellheads, part way down the wells.
    starts_x = sorted(w["points"][0][0] for w in wells) or [0.0]
    starts_y = sorted(w["points"][0][1] for w in wells) or [0.0]
    focus = {
        "x": round(starts_x[len(starts_x) // 2]),
        "y": round(starts_y[len(starts_y) // 2]),
        "z": round(0.3 * min(zs, default=0.0)),
        "radius_m": round(min(max(0.9 * -min(zs, default=0.0), 6000.0), 14000.0)),
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "title": title,
        "subtitle": (
            f"BSEE field {field_code}"
            + (f" ({field_info['nickname']})" if field_info.get("nickname") else "")
            + f": {len(host_scene)} host {'facility' if len(host_scene) == 1 else 'facilities'}, "
            f"{len(wells)} boreholes drawn in the selected bottom-hole blocks, {len(pipelines)} pipeline segment runs"
        ),
        "headline_note": (
            "Built only from public BSEE and BOEM files. Solid well paths are regulator "
            "survey stations; dashed paths are estimates. See Sources and data fidelity."
        ),
        "legend_note_html": (
            "Counts are boreholes, so each sidetrack and bypass is counted. "
            "<span class='est'>Dashed</span> items are estimates."
        ),
        "generated_note": (
            f"Scene schema {SCHEMA_VERSION}, generated {generated_utc} by "
            "worldenergydata bsee.visualization.field_scene_3d. three.js "
            f"{THREE_VERSION}."
        ),
        "field": {"code": field_code, **field_info},
        "origin": {
            "lon": main["lon"],
            "lat": main["lat"],
            "datum": "NAD 27 as published",
        },
        "frame": "x east, y north, z up, metres; z = 0 at sea level",
        "extent": {
            "x": [round(ex[0]), round(ex[1])],
            "y": [round(ey[0]), round(ey[1])],
            "z": [round(min(zs, default=0.0)), 0],
        },
        "focus": focus,
        "default_vertical_exaggeration": 1.0,
        "well_styles": WELL_STYLES,
        "pipeline_styles": PIPELINE_STYLES,
        "structures": scene_structures,
        "wells": wells,
        "pipelines": pipelines,
        "component_types": COMPONENT_TYPES,
        "components": components,
        "seabed": {
            "legend": "Seabed (interpolated from BSEE water depths)",
            "method": "inverse distance from wellhead and structure water depths",
            "x0": round(seabed.x0, 1),
            "y0": round(seabed.y0, 1),
            "dx": round(seabed.dx, 2),
            "dy": round(seabed.dy, 2),
            "nx": seabed.nx,
            "ny": seabed.ny,
            "z": seabed.z,
        },
        "counts": {
            "wells": len(wells),
            "wells_survey": n_survey,
            "wells_estimated": n_est,
            "wells_near_host": n_host,
            "boreholes_not_drawn": n_not_drawn,
            "hosts": len(host_scene),
            "pipeline_runs": len(pipelines),
            "components": len(components),
            "seabed_controls": len(controls),
        },
        "fidelity": fidelity,
        "sources": list(sources),
    }


def render_field_scene_html(scene: dict[str, Any], output_path: str | Path) -> Path:
    """Write the scene as one self-contained HTML page and return its path."""
    template = _TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps(scene, separators=(",", ":")).replace("</", "<\\/")
    title = str(scene.get("title", "Field architecture"))
    html = template.replace("__TITLE__", title).replace("__SCENE_JSON__", payload)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
