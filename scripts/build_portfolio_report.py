"""Lower Tertiary portfolio report — all fields, public-basis economics + per-field
by-well/block drilldown. Reads reports/lower_tertiary/data/all_fields_economics.json.
"""
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
D = json.loads((REPO / "reports/lower_tertiary/data/all_fields_economics.json").read_text())
PORT = D["portfolio"]; BYF = D["by_field"]

def m0(x):
    try: return f"${x/1e6:,.0f}M"
    except: return "—"
def b2(x):
    try: return f"${x/1e9:,.2f}B"
    except: return "—"
def mmb(x):
    try: return f"{x/1e6:,.1f}"
    except: return "—"
def pct(x):
    try: return f"{x*100:,.1f}%" if x==x and x is not None else "n/a"
    except: return "—"
def perbbl(rev, oil):
    try: return f"${rev/oil:,.2f}"
    except: return "—"

prod = [r for r in PORT if (r.get("oil_bbl") or 0) > 0]
THROUGH = D["meta"]["data_through"]
tot_oil = sum((r.get("oil_bbl") or 0) for r in PORT)
tot_rev = sum((r.get("revenue_usd") or 0) for r in PORT)
tot_cap = sum((r.get("capex_usd") or 0) for r in PORT)
tot_npv = sum((r.get("npv_usd") or 0) for r in PORT)

def kpis():
    cards = [
        ("Fields", f"{len(PORT)}", f"{len(prod)} producing"),
        ("Cumulative oil", f"{tot_oil/1e6:,.0f} MMbbl", f"through {THROUGH}"),
        ("Gross revenue", b2(tot_rev), "historical WTI"),
        ("CAPEX", b2(tot_cap), "D&C + facilities"),
        ("Portfolio NPV@10%", b2(tot_npv), "full-cycle", True),
        ("Cost basis", "Defaults", "engine screening table"),
    ]
    return "".join(
        f'<div class="kpi-card {"neg" if (len(c)>3 and c[3]) else ""}"><div class="label">{c[0]}</div>'
        f'<div class="value">{c[1]}</div><div class="sub">{c[2]}</div></div>' for c in cards)

def rows():
    h = ""
    for r in sorted(PORT, key=lambda x: (x.get("npv_usd") or -9e18), reverse=True):
        fid = r["id"]
        bf = BYF.get(fid)
        drill = f'{bf["n_wells"]} wells · {bf["n_blocks"]} blocks' if bf else "—"
        npv = r.get("npv_usd")
        op = (r.get("public_metadata") or {}).get("operator", "")
        link = f'<a href="2026-06-17-lower-tertiary-field-deepdive.html#{fid}">{r["field"]} ↗</a>'
        h += (f'<tr><td class="name"><div>{link}</div>'
              f'<div class="rsub">{op + " · " if op else ""}{r.get("dev_system","")} · {r.get("status","")} · FO {str(r.get("first_oil") or "—")[:7]}</div></td>'
              f'<td>{mmb(r.get("oil_bbl"))}</td><td>{b2(r.get("revenue_usd"))}</td>'
              f'<td>{b2(r.get("capex_usd"))}</td>'
              f'<td class="{"neg" if (npv or 0)<0 else "pos"}">{m0(npv)}</td>'
              f'<td>{pct(r.get("mirr_annual"))}</td>'
              f'<td>{perbbl(r.get("revenue_usd"), r.get("oil_bbl"))}</td>'
              f'<td>{r.get("wellbores") or "—"}</td><td class="rsub">{drill}</td></tr>')
    return h

# per-field by-well drilldown blocks (collapsible via <details>)
def drilldowns():
    out = ""
    for r in sorted(PORT, key=lambda x: (x.get("npv_usd") or -9e18), reverse=True):
        bf = BYF.get(r["id"])
        if not bf or not bf["by_well"]:
            continue
        wells = sorted(bf["by_well"].values(), key=lambda w: -(w.get("oil_bbl") or 0))[:12]
        wr = "".join(
            f'<tr><td class="name">…{w.get("api","")[-6:]}</td><td>{mmb(w.get("oil_bbl"))}</td>'
            f'<td>{m0(w.get("revenue_usd"))}</td><td>{m0(w.get("capex_usd"))}</td>'
            f'<td class="{"neg" if (w.get("npv_usd") or 0)<0 else "pos"}">{m0(w.get("npv_usd"))}</td>'
            f'<td>{pct(w.get("mirr_annual"))}</td><td>{w.get("share_pct","")}%</td></tr>' for w in wells)
        nwell = len(bf["by_well"])
        more = f" (top 12 of {nwell})" if nwell > 12 else ""
        out += (f'<details class="dd"><summary><b>{r["field"]}</b> — {nwell} producing wells across {bf["n_blocks"]} block(s){more}</summary>'
                f'<table class="sub"><thead><tr><th class="name">Well (API)</th><th>Oil (MMbbl)</th><th>Revenue</th>'
                f'<th>CAPEX (alloc)</th><th>NPV@10% ≈</th><th>MIRR</th><th>Share</th></tr></thead><tbody>{wr}</tbody></table></details>')
    return out

html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>Lower Tertiary Portfolio — Field Economics from BSEE</title>
<style>
*,*::before,*::after{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:#F5F7FA;color:#212121}}
.report-header{{background:linear-gradient(135deg,#0D47A1,#1565C0 55%,#1976D2);color:#fff;padding:34px 48px}}
.report-header h1{{font-size:25px;font-weight:700}}
.report-header .subtitle{{margin-top:6px;opacity:.88;font-size:14px}}
.navstrip{{background:#0D3578;display:flex;gap:4px;padding:0 32px}}
.navstrip a{{color:rgba(255,255,255,.8);font-size:12px;font-weight:600;text-decoration:none;padding:9px 14px;border-bottom:3px solid transparent}}
.navstrip a:hover{{color:#fff}} .navstrip a.active{{color:#fff;border-bottom-color:#64B5F6;background:rgba(255,255,255,.08)}}
td.name a{{color:#1565C0;text-decoration:none}} td.name a:hover{{text-decoration:underline}}
.kpi-row{{display:flex;gap:16px;padding:22px 32px;flex-wrap:wrap;background:#ECEFF1;border-bottom:1px solid #CFD8DC}}
.kpi-card{{background:#fff;border-radius:10px;padding:16px 20px;flex:1;min-width:150px;box-shadow:0 1px 4px rgba(0,0,0,.07);border-top:3px solid #1565C0}}
.kpi-card.neg{{border-top-color:#C62828}} .kpi-card.neg .value{{color:#C62828}}
.kpi-card .label{{font-size:11px;text-transform:uppercase;letter-spacing:.6px;color:#78909C;font-weight:600}}
.kpi-card .value{{font-size:21px;font-weight:700;color:#1A237E;margin-top:4px}}
.kpi-card .sub{{font-size:11px;color:#90A4AE;margin-top:2px}}
.content{{max-width:1320px;margin:0 auto;padding:26px 32px}}
.section{{background:#fff;border-radius:12px;padding:24px 28px;margin-bottom:22px;box-shadow:0 1px 4px rgba(0,0,0,.06)}}
.section h2{{font-size:17px;color:#0D47A1;margin-bottom:6px}}
.lead{{font-size:13px;color:#607D8B;margin-bottom:14px}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th,td{{text-align:right;padding:9px 11px;border-bottom:1px solid #ECEFF1}}
th{{font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:#78909C;font-weight:600;background:#FAFBFC}}
td.name,th.name{{text-align:left}} td.name div:first-child{{font-weight:600;color:#263238}}
.rsub{{font-size:11px;color:#90A4AE}}
td.neg{{color:#C62828;font-weight:600}} td.pos{{color:#2E7D32;font-weight:600}}
.callout{{background:#E8F5E9;border-left:4px solid #2E7D32;padding:14px 18px;border-radius:6px;font-size:13px;color:#1B5E20}}
.callout.warn{{background:#FFF3E0;border-left-color:#EF6C00;color:#E65100}}
details.dd{{border:1px solid #ECEFF1;border-radius:8px;margin-bottom:8px;padding:6px 12px}}
details.dd summary{{cursor:pointer;font-size:13px;color:#37474F;padding:4px 0}}
table.sub{{margin-top:8px}} table.sub th{{background:#fff}}
.foot{{font-size:11px;color:#90A4AE;padding:18px 32px;max-width:1320px;margin:0 auto;line-height:1.6}}
code{{background:#ECEFF1;padding:1px 6px;border-radius:4px;font-size:12px}}
</style></head><body>
<div class="report-header">
  <h1>Gulf of Mexico Lower Tertiary — Portfolio Field Economics</h1>
  <div class="subtitle">{len(PORT)} ultra-deepwater fields · NPV/MIRR from public BSEE OGOR-A production × WTI on the engine's default cost assumptions</div>
</div>
<div class="navstrip">
  <a class="active">▸ Portfolio (all fields)</a>
  <a href="2026-06-17-lower-tertiary-field-deepdive.html">▸ Field deep-dive</a>
</div>
<div class="kpi-row">{kpis()}</div>
<div class="content">
  <div class="section"><div class="callout warn">⚠ <b>Screening figures on default costs.</b> Production, revenue and
    rig days are public BSEE records; capital and operating costs are the fields engine's stated default assumptions
    (host, SURF per producer, MODU day rate, opex, royalty), not any operator's actual costs. Read the ranking as a
    public-data screen, not as a valuation. Per-field input files: <code>config/ong_field_development/</code>.</div></div>
  <div class="section">
    <h2>Portfolio — all fields ranked by NPV@10%</h2>
    <div class="lead">Field economics on the public basis below. $/bbl = gross revenue per barrel produced.
      Drilldown column shows producing wells × blocks (detail tables below).</div>
    <table><thead><tr>
      <th class="name">Field</th><th>Oil (MMbbl)</th><th>Revenue</th><th>CAPEX</th><th>NPV@10%</th>
      <th>MIRR</th><th>$/bbl</th><th>Bores</th><th class="name">Drilldown</th>
    </tr></thead><tbody>{rows()}</tbody></table>
  </div>
  <div class="section">
    <h2>Per-field well drilldown</h2>
    <div class="lead">Real OGOR production &amp; revenue per producing well; CAPEX &amp; fixed OPEX allocated by production
      share (per-well NPV ≈ indicative). Click to expand.</div>
    {drilldowns()}
  </div>
</div>
<div class="foot">
  Methodology: BSEE OGOR-A monthly oil × WTI (<code>data/wti-monthly.csv</code>) − royalty − variable/fixed OPEX − D&amp;C
  (BSEE WAR rig days × MODU day rate, booked at spud) − host and SURF capital (at first oil), all costs from the fields
  engine's default table (<code>AssumptionsManager(version="source-note-v2")</code>; tieback15 reads as subsea15). NPV
  discounted from the first cash-flow month, 10% annual (monthly compounded); MIRR at the same rate. Per-well/block are an
  indicative decomposition. Production through {THROUGH}. Code: <code>worldenergydata.lower_tertiary.public_economics</code>.
  ACE Engineer · worldenergydata.
</div>
</body></html>"""

(REPO / "reports/gtm/2026-06-17-lower-tertiary-portfolio-economics.html").write_text(html)
print("PORTFOLIO REPORT WRITTEN", len(html), "bytes;", len(PORT), "fields,", len(BYF), "with drilldown")
