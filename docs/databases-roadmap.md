# Databases road map

**Refresh stale project, discovery and safety evidence first.** Expand the fleet by
operator and retain a dated sample for each article. The
[dataset table](../data/catalog/CATALOG.md) gives counts and freshness as of
16 December 2026. The [curation standard](../data/catalog/CURATION.md) defines promotion.

```mermaid
flowchart LR
    A[Public evidence] --> B[Draft tables and sources]
    B --> C{Schema, rights, tests and freshness}
    C -->|Pass| D[Curated release]
    C -->|Gap| B
    D --> E[Article series]
    D -.->|Validated inputs| F[MCP tools]
    G[BSEE OGOR-A files] --> H[Server production table]
    H --> I[bsee_production_lookup]
```

The production lookup uses its own OGOR-A snapshot. Other named MCP tools
are potential consumers of validated inputs. No direct feed is established.
A blank MCP cell means no identified tool. Review intervals are targets.

| Database | Article series | MCP tool | Status | Review | Next step |
|---|---|---|---|---|---|
| BSEE wells and production | Deckhand Chronicles | `bsee_production_lookup` | Draft | Quarterly | Keep the November well basis pinned. Reconcile OGOR-A vintages. |
| BSEE leases, Atlas and reserves | Lower Tertiary | | Draft | Quarterly or annual | Verify joins and external editions. |
| FDAS and oil prices | Field economics | | Draft | Quarterly, prices monthly or annual | Trace enrichment and replace dated workbooks. |
| Cost, awards and revisions | Megaprojects | | Draft | Quarterly, abandonment monthly | Recheck July disclosures and reconcile staging. |
| LNG terminals and campus pipeline | Megaprojects | | Draft | Quarterly | Check the historical seed separately from the pending phases and campuses. |
| Frontier basins | Frontier deepwater | | Draft | Quarterly | Refresh the June list and date each citation. |
| Offshore assets, reserves | Lower Tertiary | | Draft | Annual | Update the 2023 vintage and rerun comparisons. |
| Offshore assets, [support fleet](../data/modules/offshore_assets/README.md) | Offshore system | | Curated sample | Quarterly | Add operators, verify flags and split aircraft by mission. |
| Vessel fleet and hull models | Offshore system | | Draft | Quarterly or static | Verify legacy rights and deduplicate geometry. |
| Facility specs and subsea | Offshore system | `mooring_catenary` | Draft | On demand or annual | Verify component citations and units. Keep restricted tables withheld. |
| Wind turbines and foundations | Offshore wind | | Draft | Annual | Update US turbines and check foundation references on landing. |
| Metocean | Offshore weather windows | `weather_window`, `scatter_workability` | Draft | Annual | Obtain time series and scatter counts. Percentiles alone cannot supply either. |
| HSE and marine safety | Offshore safety | | Draft | Monthly or quarterly | Complete pilot review and separate examples from incidents. |
| Pipeline screening | Offshore pipelines | `submerged_pipe_weight`, `pipe_burst` | Draft | Quarterly | Verify dimensions and material evidence. |
| Pipeline safety | Pipeline safety | | Draft | Annual | Replace the historical accident extract. |

The LNG and campus pairs land when the `desk/mpds1` PR merges. The wind
foundation pair lands when the `desk/geo1` PR merges. Each pair includes
its own source table. Both branches still need a check against the merged revision.
