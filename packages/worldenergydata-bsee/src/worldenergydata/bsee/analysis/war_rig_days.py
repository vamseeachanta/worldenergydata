"""Drilling and completion rig-days from BSEE WAR activity codes.

This is the single implementation of "how many days did a rig spend drilling
and completing this wellbore".  Every other consumer should call it rather
than re-deriving the number; see #1063 for why four divergent implementations
existed and what each of them got wrong.

Basis
-----
A BSEE Well Activity Report (WAR) is a *weekly* return (Form BSEE-0133,
30 CFR 250.743; Sunday 00:00 through Saturday 23:59) carrying one
``WELL_ACTIVITY_CD`` per reported operation.  Rig-days are therefore the sum
of WAR week spans attributed to the relevant activity codes -- not a calendar
span between spud and total depth, which for a suspended or batch-drilled
well measures elapsed time rather than rig time.

Two conventions are pinned deliberately, because getting either wrong moves
every published number:

``INCLUSIVE`` day counting
    A WAR week runs Sunday 00:00 to Saturday 23:59 and is *seven* days, so a
    span is ``(end - start).days + 1``.  The justification is the reporting
    cadence itself: a week that is seven days long must count as seven, and
    ``(end - start).days`` yields six.

    .. warning:: An earlier version of this docstring justified the convention
       by saying it reproduced "the domain owner's own published totals for
       well 608124009500 (DRL 151, PND 49, total 308)".  **That attribution was
       wrong and is withdrawn.**  Those totals sit in
       ``docs/data-sources/bsee/analysis/rig_days/rig_days_summary.md`` under a
       "Summary and Way Forward" heading that is addressed *to* the owner --
       it asks him to choose a completion method -- so it is most likely our
       own output, not his.  Reproducing it validated nothing.

       The owner's own figure for that well is **155** drilling days
       (``rig_days_by_milestone.md``), which is a calendar span counted
       *exclusively*: spud 2014-07-24 to TD 2014-12-26 is 155 days exclusive,
       156 inclusive.  So his practice points the other way, on a different
       basis.  The convention here stands on the reporting-cadence argument
       above and is ours to defend; it is not ratified by the owner.  See
       #1064 and #1072.

Adjacency merging
    Consecutive WAR weeks (Jan 1-7 then Jan 8-14) describe *continuous* rig
    time and must merge into one 14-day span.  Treating them as disjoint
    (the previous behaviour) silently lost one day per week boundary.

Grain
-----
BSEE reports at API12 -- the *wellbore*, including each sidetrack as its own
suffix.  Rolling up to API10 (the *well*) must UNION the underlying WAR weeks
rather than sum per-bore days: at each sidetrack transition a single WAR week
is attributed to both bores, so summing double-counts roughly seven days per
boundary.  Both grains are emitted so consumers can state which one they mean.

``PND`` caveat
--------------
BSEE publishes no code list for ``WELL_ACTIVITY_CD`` and ``PND`` appears in
none of their documented domains, yet it accounts for a material share of
reported weeks.  It is therefore never folded silently into another bucket:
it is emitted as its own ``pnd_days`` column, and a basis either includes it
explicitly or does not.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd

from worldenergydata.common.observation_dates import has_calendar_date

__all__ = [
    "BASIS_DRL_COM",
    "BASIS_DRL_COM_PND",
    "BASIS_METHOD_1",
    "DEFAULT_PHASES",
    "MAX_PLAUSIBLE_SPAN_DAYS",
    "PRESET_BASES",
    "STATUS_COVERED_UNATTRIBUTED",
    "WAR_ACTIVITY_LABELS",
    "Basis",
    "normalize_api12",
    "rig_days_by_bore",
    "rig_days_by_well",
    "union_days",
]


#: Resolved on first read by ``__getattr__`` below.
WAR_ACTIVITY_LABELS: dict[str, str]


def __getattr__(name: str) -> dict[str, str]:
    """Re-export ``WAR_ACTIVITY_LABELS`` lazily (PEP 562).

    Reading it parses the WAR code YAML, so it is resolved on first use rather
    than when this module is imported.
    """
    if name == "WAR_ACTIVITY_LABELS":
        from worldenergydata.lower_tertiary import ops_timeline

        labels: dict[str, str] = ops_timeline._war_activity_labels()
        return labels
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# Emitted when a bore appears in the target population but has no WAR
# activity at all -- distinct from a genuine zero, and never rendered as 0.
STATUS_COVERED = "war_covered"
STATUS_NO_ACTIVITY = "no_war_activity"

#: The bore appears in WAR, but no week is coded to the activity being asked
#: about. That is an absence of evidence, not a measurement of zero: a bore
#: whose drilling predates WAR reporting shows only its later plugging weeks,
#: and "drilled in 0 days" is false. Corpus-wide this is the majority case for
#: drilling, so the day value is null and the reason is stated.
STATUS_NO_ACTIVITY_CODED = "no_activity_coded"

#: The bore has WAR weeks, but NOT ONE of them carries an activity code. BSEE
#: holds a record of the rig being there; what is missing is the attribution.
#: Distinct from ``no_war_activity``, which asserts BSEE holds nothing at all --
#: a claim we must not make about a bore with 32 reported weeks. See #1120.
STATUS_COVERED_UNATTRIBUTED = "war_covered_no_activity_code"

#: A WAR return longer than this is treated as a source-data defect and FLAGGED
#: (never dropped -- discarding it would lose genuine coverage on a guess).
#:
#: Set from the measured distribution, not intuition. WAR is a weekly document
#: (30 CFR 250.743) and the feed agrees: median 7.0 days across 363,786 rows.
#: 286 rows exceed 14 days and 30 exceed a year, topping out at 4,024 -- e.g.
#: "4/30/1991 -> 5/6/2001", transparently a mistyped year, whose successor
#: return resumes in 2001. A 90-day bound clears every plausible return
#: (including partial and amended filings) while catching that class.
MAX_PLAUSIBLE_SPAN_DAYS = 90

_REQUIRED_COLUMNS = (
    "API_WELL_NUMBER",
    "WAR_START_DT",
    "WAR_END_DT",
    "WELL_ACTIVITY_CD",
)


@dataclass(frozen=True)
class Basis:
    """A named, explicit rule for turning activity codes into D&C days.

    The whole defect class in #1063 exists because a rule was applied
    provisionally and never recorded alongside the numbers it produced, so
    every frame this module emits carries ``label`` in a ``basis`` column.
    """

    label: str
    drilling_codes: frozenset[str]
    completion_codes: frozenset[str]
    notes: str = ""

    def describe(self) -> str:
        drl = "+".join(sorted(self.drilling_codes))
        com = "+".join(sorted(self.completion_codes))
        return f"{self.label}(drilling={drl};completion={com};days=inclusive)"


#: Drilling = DRL, completion = COM.  Maps onto IADC DDR Plus Code 31, whose
#: completion phase "commence[s] once drilling is complete, and casing is set"
#: -- i.e. the DRL -> COM code transition.  PND excluded.
BASIS_DRL_COM = Basis(
    label="DRL_COM",
    drilling_codes=frozenset({"DRL"}),
    completion_codes=frozenset({"COM"}),
    notes="IADC DDR Plus Code 31 alignment; PND reported separately.",
)

#: As above but crediting PND to completion, for side-by-side reporting while
#: the meaning of PND is outstanding with BSEE (see #1065).
BASIS_DRL_COM_PND = Basis(
    label="DRL_COM_PND",
    drilling_codes=frozenset({"DRL"}),
    completion_codes=frozenset({"COM", "PND"}),
    notes="PND credited to completion; use only alongside DRL_COM.",
)

#: The domain owner's "method 1" from rig_days_summary.md: COM + PND + TA.
BASIS_METHOD_1 = Basis(
    label="METHOD_1",
    drilling_codes=frozenset({"DRL"}),
    completion_codes=frozenset({"COM", "PND", "TA"}),
    notes="Owner's method 1 (rig_days_summary.md).",
)

PRESET_BASES: dict[str, Basis] = {
    b.label: b for b in (BASIS_DRL_COM, BASIS_DRL_COM_PND, BASIS_METHOD_1)
}


def union_days(intervals) -> int:
    """Total days covered by ``intervals``, inclusive of both endpoints.

    Overlapping *and* directly adjacent intervals are merged, so consecutive
    WAR weeks count as continuous rig time.  Rows with a missing endpoint are
    skipped; an empty or all-missing input yields 0.

    Endpoints are normalised to midnight first.  WAR weeks are stamped with
    times (typically 00:01 to 23:59), and carrying those through the merge
    loses whole days to truncation: seven consecutive weeks measure
    47d23h59m, which floors to 47 rather than the 48 day-boundaries actually
    spanned.  Rig-days are a count of calendar days, not of elapsed time.
    """
    clean = sorted(
        (s.normalize(), e.normalize())
        for s, e in intervals
        if pd.notna(s) and pd.notna(e) and e >= s
    )
    if not clean:
        return 0

    one_day = pd.Timedelta(days=1)
    total = 0
    cur_start, cur_end = clean[0]
    for start, end in clean[1:]:
        if start <= cur_end + one_day:  # overlapping or back-to-back
            cur_end = max(cur_end, end)
        else:
            total += (cur_end - cur_start).days + 1
            cur_start, cur_end = start, end
    total += (cur_end - cur_start).days + 1
    return int(total)


def _day_numbers(values: pd.Series) -> np.ndarray:
    """Calendar day of each timestamp, as whole days since the epoch."""
    days = values.dt.normalize()
    if days.dt.tz is not None:
        days = days.dt.tz_localize(None)
    return days.to_numpy().astype("datetime64[D]").astype("int64")


def _union_days_by_group(groups, starts, ends, n_groups: int) -> np.ndarray:
    """:func:`union_days` for every group at once, without a Python loop.

    ``groups`` holds integer codes in ``range(n_groups)``; ``starts`` and
    ``ends`` hold day numbers with ``end >= start``. After sorting by group and
    start, a row opens a new span when it begins more than one day after the
    latest end seen so far in its group. Groups without rows total 0.
    """
    totals = np.zeros(n_groups, dtype="int64")
    if len(groups) == 0:
        return totals
    order = np.lexsort((ends, starts, groups))
    group, start, end = groups[order], starts[order], ends[order]
    # Shift each group past the previous one so one running maximum serves all.
    floor = start.min()
    width = end.max() - floor + 1
    latest = np.maximum.accumulate(group * width + (end - floor)) - group * width
    latest += floor
    opens = np.ones(len(group), dtype=bool)
    opens[1:] = (group[1:] != group[:-1]) | (start[1:] > latest[:-1] + 1)
    first = np.flatnonzero(opens)
    last = np.append(first[1:], len(group)) - 1
    np.add.at(totals, group[first], latest[last] - start[first] + 1)
    return totals


def _api12_tokens(values) -> pd.Series:
    return (
        pd.Series(values).astype(str).str.strip().str.replace(r"\.0+$", "", regex=True)
    )


def quarantine_war_identifiers(war: pd.DataFrame) -> pd.DataFrame:
    """Exclude malformed WAR keys before aggregation, reporting the row count.

    The input is preserved. Excluded rows contribute no activity; the warning
    means results cover only records with valid keys, not the entire input.
    No padding, truncation, or inference of missing wellbore keys is attempted.
    """
    keys = _api12_tokens(war["API_WELL_NUMBER"])
    valid = keys.str.fullmatch(r"[0-9]{12}", na=False)
    rejected = int((~valid).sum())
    if rejected:
        warnings.warn(
            f"Quarantined {rejected} WAR row(s) with invalid API12 identifiers; "
            "rig-day results exclude these rows.",
            UserWarning,
            stacklevel=2,
        )
    return war.assign(API_WELL_NUMBER=keys).loc[valid].copy()


def normalize_api12(values) -> pd.Series:
    """Normalize and validate BSEE wellbore keys before deriving well families.

    A numeric API column stringifies with a float tail -- ``608124009500.0`` --
    which matches no population entry. Because a non-match is reported as
    "this bore has no WAR activity", the failure is silent and total: every
    bore comes back null and the result looks like a coverage gap rather than
    a dtype mismatch. Callers reach this legitimately, since concatenating
    heterogeneous WAR members widens the column to float64.

    Whitespace and integral decimal tails are accepted for CSV compatibility.
    Missing or malformed keys raise rather than invent a bore by padding an
    API-10 or truncating an API-14. Leading zeros in strings are preserved;
    leading zeros already lost to numeric conversion cannot be recovered.
    Format validation does not establish that BSEE assigned the identifier.
    """
    normalized = _api12_tokens(values)
    # MMS NTL 2009-G33 (2009), attachment pp. 2-3, API Well Number:
    # ten family digits plus two WB digits; interval codes are separate (p. 4).
    # https://www.bsee.gov/sites/bsee.gov/files/notices-to-lessees-ntl/notices-to-lessees/09-g33.pdf
    invalid = ~normalized.str.fullmatch(r"[0-9]{12}", na=False)
    if invalid.any():
        raise ValueError(
            "API_WELL_NUMBER requires 12 ASCII digits after normalization; "
            f"{int(invalid.sum())} invalid identifier(s). "
            "Supply full BSEE wellbore keys, not family or completion keys."
        )
    return normalized


def _parse_war_date(values) -> pd.Series:
    """Parse a WAR bound to a timestamp, tolerating the dtypes the feed uses.

    ``format="mixed"`` because bounds arrive as a mix of ``"YYYY-MM-DD
    HH:MM:SS"`` and bare dates depending on the vintage of the return.

    Numeric columns are stringified first. Passed as integers, pandas reads
    them as **nanoseconds since the epoch**, so ``20240101`` silently becomes
    1970-01-01 and a seven-day week measures one day. As a string it parses to
    the intended date. WAR dates are never epoch offsets.
    """
    s = pd.Series(values)
    if pd.api.types.is_numeric_dtype(s):
        s = s.astype("Int64").astype(str).replace({"<NA>": None})
    if not pd.api.types.is_datetime64_any_dtype(s):
        s = s.where(s.astype(object).map(has_calendar_date))
    return pd.to_datetime(s, errors="coerce", format="mixed")


def _prepare(war: pd.DataFrame) -> pd.DataFrame:
    missing = [c for c in _REQUIRED_COLUMNS if c not in war.columns]
    if missing:
        raise ValueError(
            f"WAR frame is missing required column(s): {', '.join(missing)}. "
            "Join mv_war_main (week bounds, API) to mv_war_main_prop "
            "(WELL_ACTIVITY_CD) on SN_WAR before calling."
        )

    out = pd.DataFrame(
        {
            "api12": normalize_api12(war["API_WELL_NUMBER"]),
            "activity_cd": war["WELL_ACTIVITY_CD"].astype(str).str.strip().str.upper(),
            "start": _parse_war_date(war["WAR_START_DT"]),
            "end": _parse_war_date(war["WAR_END_DT"]),
        }
    )
    # Optional passengers, carried only when the caller supplied them. Absent
    # columns must not fabricate a value -- a bore whose feed lacks RIG_NAME has
    # unattributed days, which is different from days attributed to no rig.
    for source, target in (
        ("RIG_NAME", "rig_name"),
        ("DRILL_FLUID_WGT", "drill_fluid_wgt"),
    ):
        if source in war.columns:
            out[target] = war[source].values
    # A week with no activity code is UNATTRIBUTED, not absent. Dropping it
    # here would erase real coverage: on the 2026-02-19 feed, 2,030 WAR weeks
    # carry no row in mv_war_main_prop, and for 38 bores in the published
    # population that is *every* week they have -- up to 32 weeks of recorded
    # rig presence that would be reported as "no WAR activity". BSEE holds
    # those weeks; what is missing is the attribution. Keep them, exclude them
    # from every activity total, and let the caller see them. See #1120.
    out["activity_cd"] = out["activity_cd"].where(
        out["activity_cd"].ne("")
        & out["activity_cd"].ne("NAN")
        & out["activity_cd"].ne("NONE"),
        other=None,
    )
    out = out.dropna(subset=["start", "end"])

    # A return whose end precedes its start is malformed. Dropping it here --
    # rather than inside union_days -- keeps "no valid interval" distinguishable
    # from "zero days", so a reversed week cannot be published as a bore that
    # was drilled in no time at all. The real WAR feed contains spans down to
    # -7 days, so this is reachable. See #1114.
    #
    # Rejected rows are COUNTED, not merely discarded. A silent drop is the
    # defect this module exists to remove: it reduces a total while leaving the
    # result looking complete. The count travels to the caller as
    # war_weeks_rejected.
    reversed_mask = out["end"] < out["start"]
    out = out.assign(span_rejected=reversed_mask, span_implausible=False)

    # Implausibly long returns are FLAGGED, not dropped. A WAR return is a
    # weekly document (30 CFR 250.743), and the measured distribution agrees:
    # median 7.0 days over 363,786 rows. But 286 rows exceed 14 days and 30
    # exceed a year, topping out at 4,024 -- e.g. a return reading
    # "4/30/1991 -> 5/6/2001", transparently a typo for 1991, whose successor
    # resumes in 2001.
    #
    # These are source-data defects, not computation errors, and dropping them
    # would discard genuine coverage on a guess. The bound below is set from
    # that distribution rather than intuition: long enough that no plausible
    # return is flagged, short enough to catch a mistyped year.
    span_days = (out["end"] - out["start"]).dt.days
    out["span_implausible"] = span_days > MAX_PLAUSIBLE_SPAN_DAYS

    # Rejected rows stay in the frame so they can be counted per bore. Callers
    # must take intervals from valid rows only -- see _Intervals.
    return out


class _Intervals:
    """Usable WAR intervals of one frame, keyed by well or bore.

    Holds each row's group code and day numbers once, so every total below is
    one pass over the rows instead of one DataFrame slice per group.
    """

    def __init__(self, rows: pd.DataFrame, key: pd.Series) -> None:
        self.rows = rows
        self.groups, self.labels = pd.factorize(key, sort=True)
        self.n = len(self.labels)
        self.start = _day_numbers(rows["start"])
        self.end = _day_numbers(rows["end"])

    def count(self, mask=None) -> np.ndarray:
        groups = self.groups if mask is None else self.groups[mask]
        return np.bincount(groups, minlength=self.n)

    def days(self, mask=None) -> np.ndarray:
        """Union days per group, over the rows in ``mask``."""
        if mask is None:
            return _union_days_by_group(self.groups, self.start, self.end, self.n)
        return _union_days_by_group(
            self.groups[mask], self.start[mask], self.end[mask], self.n
        )

    def days_and_status(self, codes) -> tuple[list, list]:
        """Days coded to ``codes``, or (null, no_activity_coded) if none are.

        Returning 0 here would assert that the rig spent no days on the
        activity, which the data does not support -- WAR simply carries nothing
        coded to it for this bore. The caller gets a null and a reason instead.
        """
        mask = self.rows["activity_cd"].isin(codes).to_numpy()
        coded = self.count(mask) > 0
        days = [
            day if found else pd.NA
            for day, found in zip(self.days(mask).tolist(), coded.tolist())
        ]
        status = [
            STATUS_COVERED if found else STATUS_NO_ACTIVITY_CODED
            for found in coded.tolist()
        ]
        return days, status

    def days_by(self, keys: np.ndarray, n_keys: int, mask=None):
        """Yield (group, key, days) per distinct pair, sorted by group then key."""
        rows = slice(None) if mask is None else mask
        pairs, codes = np.unique(
            self.groups[rows] * n_keys + keys[rows], return_inverse=True
        )
        days = _union_days_by_group(codes, self.start[rows], self.end[rows], len(pairs))
        return zip((pairs // n_keys).tolist(), (pairs % n_keys).tolist(), days.tolist())


def _days_by_code(intervals: _Intervals) -> list[dict]:
    """Union days of each reported activity code, one dict per group."""
    result: list[dict] = [{} for _ in range(intervals.n)]
    keys, labels = pd.factorize(intervals.rows["activity_cd"], sort=True)
    if len(labels):
        for group, key, days in intervals.days_by(keys, len(labels), keys >= 0):
            result[group][labels[key]] = days
    return result


def _reject_colliding_phases(phases) -> None:
    """Refuse a phase whose generated columns would shadow an existing one.

    ``phases={"drilling": ...}`` generates ``drilling_days``, overwriting the
    basis-derived drilling days with the phase's codes -- so a caller asking
    for an extra bucket would silently replace a core measurement, and the
    frame would carry two columns of the same name. ``pnd`` collides the same
    way. Raising is the only safe response: the shadowed value looks entirely
    plausible.
    """
    reserved = set(_BORE_COLUMNS) | {"basis"}
    seen: dict = {}
    for phase in phases:
        for suffix in ("_days", "_days_status"):
            column = f"{phase}{suffix}"
            if column in reserved:
                raise ValueError(
                    f"phase {phase!r} would generate column {column!r}, which "
                    "already exists and would be silently overwritten. Choose "
                    "a different phase name."
                )
            if column in seen:
                raise ValueError(
                    f"phases {seen[column]!r} and {phase!r} both generate "
                    f"column {column!r}."
                )
            seen[column] = phase


def _days_by_rig(intervals: _Intervals, totals: list[int]) -> list[dict]:
    """Days attributed to each rig that reported on each bore.

    Ported from the legacy ``ONGFDComponents`` (#1112), which is the only place
    that carried rig attribution. Rebuilt on the union basis: the legacy code
    summed per-rig interval days, double-counting any overlap.

    Rigs are kept as structured identities rather than a joined display string,
    so a consumer can attribute days rather than parse text. A row with no rig
    name is grouped under ``None`` -- absent attribution, not a rig called
    "unknown". A bore whose feed carries no rig column at all also yields
    ``{None: days}``, so unattributed duration has one encoding rather than two.

    Identities are matched on stripped, case-folded text, because ``"ENSCO 1"``
    and ``" ensco 1 "`` are one rig and counting them separately would credit
    the same days twice. The first spelling seen on the bore is kept for display.

    .. note:: ``sum(...values())`` does **not** equal ``war_days_total`` and is
       not meant to. Two rigs genuinely working overlapping weeks are each
       credited; this is a per-rig credit, not a partition of calendar coverage.
    """
    if "rig_name" not in intervals.rows.columns:
        return [{None: days} for days in totals]

    raw = intervals.rows["rig_name"]
    names = [
        None if missing else str(name).strip()
        for name, missing in zip(raw.tolist(), raw.isna().tolist())
    ]
    codes: dict = {}
    keys = np.array(
        [codes.setdefault(n.casefold() if n else None, len(codes)) for n in names],
        dtype="int64",
    )
    days = {
        (group, key): total
        for group, key, total in intervals.days_by(keys, max(len(codes), 1))
    }
    # Row order decides both the order of the rigs and the spelling shown.
    result: list[dict] = [{} for _ in range(intervals.n)]
    for group, key, name in zip(intervals.groups.tolist(), keys.tolist(), names):
        total = days.pop((group, key), None)
        if total is not None:
            result[group][name or None] = total
    return result


def _max_drill_fluid_wgt(intervals: _Intervals) -> list:
    """Heaviest drilling fluid reported on each bore, in ppg.

    Ported from the legacy ``ONGFDComponents`` (#1112). A wellbore
    characteristic, not a duration -- it travels here because this is where the
    WAR rows are already assembled.

    Returns null, never 0, when nothing was reported: a bore with no recorded
    fluid weight is not a bore drilled on water.

    Units: Form BSEE-0133 (expiration 2024), item 10, MW / PPG. The input
    policy is finite positive values, not an engineering acceptance range;
    see docs/modules/bsee/analysis/legacy_component_retirement.md,
    "Fluid-weight contract" (2026-10-20). No upper limit is assumed.
    """
    if "drill_fluid_wgt" not in intervals.rows.columns:
        return [pd.NA] * intervals.n
    values = pd.to_numeric(intervals.rows["drill_fluid_wgt"], errors="coerce").to_numpy(
        dtype="float64", na_value=np.nan
    )
    usable = np.isfinite(values) & (values > 0)
    heaviest = np.zeros(intervals.n)
    np.maximum.at(heaviest, intervals.groups[usable], values[usable])
    return [value if value > 0 else pd.NA for value in heaviest.tolist()]


#: Additional activity phases emitted alongside drilling and completion.
#:
#: Ported from the legacy ``ONGFDComponents`` (#1112), which measured sidetrack
#: and abandonment as separate phases. That capability was real and is absent
#: from the drilling/completion split; the legacy *arithmetic* was not ported,
#: because it inferred days from gaps between WAR reports.
#:
#: Temporary and permanent abandonment stay separate. They are different
#: operational outcomes, and collapsing them would discard the distinction the
#: legacy code was careful to keep.
#:
#: Every code here has ``provenance: unknown`` or ``published_other_domain`` in
#: ``war_activity_codes.yml`` -- the phase name is our reading of the token, not
#: a BSEE definition. See #1065.
#:
#: .. warning:: Phase columns are **not additive with basis columns**. Under
#:    ``BASIS_METHOD_1`` completion includes ``TA``, so the same days appear in
#:    both ``completion_days`` and ``temp_abandonment_days``. Nothing sums them
#:    internally, and a consumer must not either: they answer different
#:    questions over the same weeks.
DEFAULT_PHASES: dict[str, frozenset[str]] = {
    "sidetrack": frozenset({"ST"}),
    "temp_abandonment": frozenset({"TA"}),
    "perm_abandonment": frozenset({"PA"}),
}


def rig_days_by_bore(
    war: pd.DataFrame,
    basis: Basis = BASIS_DRL_COM,
    population: list[str] | None = None,
    phases: dict[str, frozenset[str]] | None = None,
) -> pd.DataFrame:
    """Rig-days per API12 wellbore.

    Parameters
    ----------
    war
        WAR rows carrying ``API_WELL_NUMBER``, ``WAR_START_DT``,
        ``WAR_END_DT`` and ``WELL_ACTIVITY_CD`` (mv_war_main joined to
        mv_war_main_prop on ``SN_WAR``).
    basis
        Which activity codes constitute drilling and completion.
    population
        Optional API12 list to report on.  Bores in ``population`` with no WAR
        activity are emitted with null days and ``days_status`` of
        ``no_war_activity``, so absent coverage is never mistaken for zero.
    """
    phases = DEFAULT_PHASES if phases is None else phases
    _reject_colliding_phases(phases)
    prepared = _prepare_population(war, population)
    return _bore_frame(prepared, basis, population, phases)


def _prepare_population(
    war: pd.DataFrame, population: list[str] | None
) -> pd.DataFrame:
    """Prepared WAR rows, restricted to ``population`` when one is given."""
    prepared = _prepare(war)
    if population is None:
        return prepared
    return prepared[prepared["api12"].isin(set(normalize_api12(population)))]


def _bore_frame(
    prepared: pd.DataFrame,
    basis: Basis,
    population: list[str] | None,
    phases: dict[str, frozenset[str]],
) -> pd.DataFrame:
    """Build the per-bore frame of :func:`rig_days_by_bore`."""
    # Rejected rows are counted on their own and excluded from every interval.
    # A bore whose every row is malformed has no usable interval and no row.
    span_rejected = prepared["span_rejected"].to_numpy(dtype=bool)
    rejected = prepared.loc[span_rejected, "api12"].value_counts().to_dict()
    valid = prepared[~span_rejected]
    intervals = _Intervals(valid, valid["api12"])

    weeks = intervals.count()
    unattributed = intervals.count(valid["activity_cd"].isna().to_numpy())
    implausible = intervals.count(valid["span_implausible"].to_numpy(dtype=bool))
    total_days = intervals.days().tolist()
    by_code = _days_by_code(intervals)
    drilling_days, drilling_status = intervals.days_and_status(basis.drilling_codes)
    completion_days, completion_status = intervals.days_and_status(
        basis.completion_codes
    )
    data = {
        "api12": list(intervals.labels),
        "api10": [api12[:10] for api12 in intervals.labels],
        "bore_suffix": [api12[10:] for api12 in intervals.labels],
        "drilling_days": drilling_days,
        "completion_days": completion_days,
        # pnd_days stays numeric: it is a diagnostic breakdown of the
        # weeks we do hold, not a claim about the bore's history.
        "pnd_days": [codes.get("PND", 0) for codes in by_code],
        "war_days_total": total_days,
        "war_weeks": weeks.tolist(),
        "days_by_code": by_code,
        # A bore whose every week lacks a code is covered-but-unattributed, not
        # uncovered. Saying otherwise discards real reported rig presence.
        "days_status": [
            STATUS_COVERED_UNATTRIBUTED if uncoded else STATUS_COVERED
            for uncoded in (unattributed == weeks).tolist()
        ],
        "war_weeks_unattributed": unattributed.tolist(),
        "war_weeks_rejected": [rejected.get(api12, 0) for api12 in intervals.labels],
        "war_weeks_implausible": implausible.tolist(),
        "drilling_days_status": drilling_status,
        "completion_days_status": completion_status,
        "rig_days_by_rig": _days_by_rig(intervals, total_days),
        "max_drill_fluid_wgt": _max_drill_fluid_wgt(intervals),
    }
    for phase, codes in phases.items():
        days, status = intervals.days_and_status(codes)
        data[f"{phase}_days"] = days
        data[f"{phase}_days_status"] = status
    rows = [dict(zip(data, values)) for values in zip(*data.values())]

    # Phase columns are configurable, so the schema is built rather than fixed.
    # Passing a fixed `columns=` list would SILENTLY DROP every phase key --
    # pd.DataFrame ignores dict keys absent from an explicit column list.
    columns = list(_BORE_COLUMNS)
    for phase in phases:
        columns += [f"{phase}_days", f"{phase}_days_status"]

    if population is not None:
        # Build covered and uncovered rows into ONE frame. Concatenating an
        # all-NA filler frame instead raises a pandas FutureWarning about
        # dtype determination, and would change dtypes under a later pandas.
        rows += _absent_rows(rows, population, phases)

    frame = pd.DataFrame(rows, columns=columns)
    if population is not None:
        frame = frame.sort_values("api12")

    # Mixing real values with pd.NA leaves an `object` column, so a consumer
    # gets Python ints from one call and objects from another depending only on
    # whether any bore was uncovered. Pin the nullable types instead.
    day_columns = ["drilling_days", "completion_days", "pnd_days", "war_days_total"]
    day_columns += [f"{phase}_days" for phase in phases]
    for column in day_columns:
        frame[column] = frame[column].astype("Int64")
    frame["max_drill_fluid_wgt"] = frame["max_drill_fluid_wgt"].astype("Float64")

    frame["basis"] = basis.describe()
    return frame.reset_index(drop=True)


def _absent_rows(rows, population, phases) -> list:
    """Filler rows for requested bores that WAR says nothing about.

    Null days with ``no_war_activity`` -- absent coverage, never a zero.
    """
    present = {r["api12"] for r in rows}
    absent = sorted(set(normalize_api12(population)) - present)

    filler = []
    for api12 in absent:
        row = {
            "api12": api12,
            "api10": api12[:10],
            "bore_suffix": api12[10:],
            "drilling_days": pd.NA,
            "completion_days": pd.NA,
            "pnd_days": pd.NA,
            "war_days_total": pd.NA,
            "war_weeks": 0,
            "war_weeks_unattributed": 0,
            "war_weeks_rejected": 0,
            "war_weeks_implausible": 0,
            "days_by_code": {},
            "days_status": STATUS_NO_ACTIVITY,
            "drilling_days_status": STATUS_NO_ACTIVITY,
            "completion_days_status": STATUS_NO_ACTIVITY,
            "rig_days_by_rig": {},
            "max_drill_fluid_wgt": pd.NA,
        }
        for phase in phases:
            row[f"{phase}_days"] = pd.NA
            row[f"{phase}_days_status"] = STATUS_NO_ACTIVITY
        filler.append(row)
    return filler


_BORE_COLUMNS = [
    "api12",
    "api10",
    "bore_suffix",
    "drilling_days",
    "completion_days",
    "pnd_days",
    "war_days_total",
    "war_weeks",
    "war_weeks_unattributed",
    "war_weeks_rejected",
    "war_weeks_implausible",
    "days_by_code",
    "days_status",
    "drilling_days_status",
    "completion_days_status",
    "rig_days_by_rig",
    "max_drill_fluid_wgt",
]

_DAY_COLUMNS = ("drilling_days", "completion_days", "pnd_days", "war_days_total")


# _apply_population() lived here. Superseded by _absent_rows(), which builds
# covered and uncovered bores into a single frame instead of concatenating an
# all-NA filler -- that concat raised a pandas FutureWarning and would have
# changed result dtypes on a later pandas.


def rig_days_by_well(
    war: pd.DataFrame,
    basis: Basis = BASIS_DRL_COM,
    population: list[str] | None = None,
) -> pd.DataFrame:
    """Rig-days per API10 well, unioning the WAR weeks of all its bores.

    ``*_additive`` columns (the per-bore sums) are emitted alongside the union
    so the difference stays visible: it is dominated by the single WAR week
    that straddles each sidetrack transition, and is not parallel operations.
    """
    prepared = _prepare_population(war, population)
    bores = _bore_frame(prepared, basis, population, DEFAULT_PHASES)

    # Group over ALL requested bores, not just covered ones. Restricting to
    # covered bores dropped an uncovered bore's well from the output entirely,
    # even though the bore itself was correctly reported at API12 grain -- and
    # raised KeyError when every requested bore was uncovered.
    by_well = bores.assign(covered=bores["days_status"].eq(STATUS_COVERED)).groupby(
        "api10"
    )
    # min_count=1: an all-null group must stay null. pandas sums an all-NA
    # group to 0, which would restate "we do not know this bore's drilling
    # days" as "this bore was drilled in zero days" -- the exact confusion
    # days_status exists to prevent.
    #
    # A group of [7, <null>] still sums to 7 -- pandas needs only one valid
    # value. So an additive total over a partially covered well is a LOWER
    # BOUND, not an exact figure. n_bores_covered makes that visible instead of
    # leaving the consumer to assume completeness.
    additive = pd.DataFrame(
        {
            "n_bores": by_well["api12"].count(),
            "n_bores_covered": by_well["covered"].sum().astype("int64"),
            "bore_suffixes": by_well["bore_suffix"].agg(lambda s: ",".join(sorted(s))),
            "drilling_days_additive": by_well["drilling_days"].sum(min_count=1),
            "completion_days_additive": by_well["completion_days"].sum(min_count=1),
            "pnd_days_additive": by_well["pnd_days"].sum(min_count=1),
            "war_days_additive": by_well["war_days_total"].sum(min_count=1),
        }
    ).reset_index()

    # Malformed rows must not reach the well-grain union either.
    valid = prepared[~prepared["span_rejected"].to_numpy(dtype=bool)]
    intervals = _Intervals(valid, valid["api12"].str[:10])
    drilling_days, drilling_status = intervals.days_and_status(basis.drilling_codes)
    completion_days, completion_status = intervals.days_and_status(
        basis.completion_codes
    )
    unions = [
        dict(zip(_UNION_COLUMNS, values))
        for values in zip(
            intervals.labels,
            drilling_days,
            completion_days,
            intervals.days(valid["activity_cd"].eq("PND").to_numpy()).tolist(),
            intervals.days().tolist(),
            drilling_status,
            completion_status,
        )
    ]
    union_frame = pd.DataFrame(unions, columns=_UNION_COLUMNS)
    frame = additive.merge(union_frame, on="api10", how="left")
    frame["overlap_days"] = frame["war_days_additive"] - frame["war_days_total"]
    # A well with no covered bore has no union row; it is uncovered, not a well
    # whose bores took zero days.
    frame["days_status"] = (
        frame["war_days_total"]
        .notna()
        .map({True: STATUS_COVERED, False: STATUS_NO_ACTIVITY})
    )
    frame["basis"] = basis.describe()
    return frame


#: Declared explicitly so an empty ``unions`` list still merges on ``api10``
#: instead of raising KeyError -- reachable whenever every requested bore is
#: uncovered.
_UNION_COLUMNS = [
    "api10",
    "drilling_days",
    "completion_days",
    "pnd_days",
    "war_days_total",
    "drilling_days_status",
    "completion_days_status",
]
