"""Compare lease-level abandonment costs with the existing per-asset model."""

from __future__ import annotations

from collections import Counter, defaultdict
from statistics import fmean

from worldenergydata.decommissioning.cost_model import DecommissioningCostEstimator

# Only use structures with a corresponding model. No FPSO proxy for semisubs.
STRUCTURE_MODELS = {
    "FIXED": "jacket",
    "SPAR": "spar",
    "TLP": "tlp",
    "MTLP": "tlp",
    "FPSO": "fpso",
}


def _depth_band(depth: int) -> tuple[int, str]:
    if depth < 1000:
        return 305, "305–999"
    if depth >= 2500:
        return 2500, "2500+"
    start = depth // 500 * 500
    return start, f"{start}–{start + 499}"


def comparison_report(rows: list[dict[str, str]]) -> str:
    """Compare mean lease totals on the same sample at all three percentiles."""
    estimator = DecommissioningCostEstimator()
    leases = defaultdict(dict)
    for row in rows:
        if row["REGION"] == "GoM" and row["SCOPE"] == "installed":
            bands = leases[row["ASSET_OR_LEASE"], row["ASSET_CLASS"]]
            # A repeated row would silently replace the first in the means.
            if row["PERCENTILE"] in bands:
                raise ValueError(
                    "Duplicate installed estimate for "
                    f"{row['ASSET_OR_LEASE']} {row['ASSET_CLASS']} {row['PERCENTILE']}"
                )
            bands[row["PERCENTILE"]] = row

    groups = defaultdict(list)
    excluded = Counter()
    for (_, asset), bands in leases.items():
        row = bands["P50"]
        depth = int(row["WATER_DEPTH_M"])
        quantity = float(row["ASSET_COUNT"])
        if asset == "pipeline":
            if not row["PIPELINE_KM"]:
                excluded["incomplete segment lengths"] += 1
                continue
            model = "pipeline_km"
            quantity = float(row["PIPELINE_KM"])
        elif asset == "well":
            model = "well_p_and_a"
        else:
            model = STRUCTURE_MODELS.get(row["STRUCTURE_TYPE"])
            if not model:
                excluded["unsupported structure types"] += 1
                continue

        # Pipeline input is length. Price one km, then scale by actual length.
        unit = estimator.estimate(
            model, 1 if asset == "pipeline" else depth, region="gom"
        )
        prices = [float(bands[p]["ESTIMATE_USD_MM"]) for p in ("P50", "P70", "P90")]
        groups[asset, model, _depth_band(depth)].append(
            [unit.estimated_cost_musd * quantity, *prices]
        )

    if not groups:
        raise ValueError("No comparable installed lease estimates")
    retrieved = next(iter(leases.values()))["P50"]["ACCESSED_DATE"]
    matched = sum(map(len, groups.values()))
    lines = [
        "# Deepwater Gulf of Mexico abandonment costs",
        "",
        f"The model covers {matched} of {len(leases)} installed lease and asset class pairs in the "
        "[BSEE observations](../../data/modules/cost/curated/abex_observations.csv) "
        f"dated {retrieved}.",
        "Values are mean USD millions per lease. Each lease counts once within a group.",
        "The BSEE columns average individual lease estimates at each percentile, "
        "including deterministic costs.",
        "Groups with fewer than five leases are indicative.",
        "",
        "## Revision history",
        "",
        "This table records changes to the comparison method, not individual data refreshes.",
        "The observation retrieval date is stated in the summary above.",
        "",
        "| Revision | Date | Change and reason |",
        "|---|---|---|",
        "| 1 | 2026-12-14 | Initial comparison from the curated observations. |",
        "| 2 | 2026-12-15 | Exclude unpriced estimates and flag missing structure "
        "weights to prevent misleading comparisons. |",
        "",
        "## Comparison",
        "",
        "| Class | Model | Block max depth (m) | Leases | Model USD MM | "
        "BSEE P50 | BSEE P70 | BSEE P90 | Sample |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for (asset, model, (_, band)), values in sorted(groups.items()):
        means = " | ".join(
            f"{fmean(column):.3f}" for column in zip(*values, strict=True)
        )
        n = len(values)
        flag = "indicative" if n < 5 else ""
        if model in STRUCTURE_MODELS.values():
            flag = "; ".join(
                part for part in (flag, "weight term omitted, not comparable") if part
            )
        lines.append(f"| {asset} | {model} | {band} | {n} | {means} | {flag} |")
    lines += [
        "",
        "## Basis and coverage",
        "",
        "The comparison passes block maximum depth to `DecommissioningCostEstimator` "
        "as a proxy for asset depth.",
        "Well and structure estimates use the BSEE asset count. Fixed structures "
        "use the jacket model and mini-TLPs use the TLP model.",
        "Structure weights are unavailable, so the weight term is zero. Pipeline "
        "estimates multiply the model's one-kilometre rate by summed federal segment length.",
        "BSEE does not specify a common price year. The model applies no escalation.",
        "",
        "The comparison excludes proposals, separate site clearance, and non-US "
        "observations with different units, currencies or scopes.",
        "",
    ]
    for reason, n in sorted(excluded.items()):
        lines.append(f"- {n} installed lease groups excluded for {reason}.")
    return "\n".join(lines) + "\n"
