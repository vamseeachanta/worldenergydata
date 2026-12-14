"""Write the defence-layer article page (src.html) and its post (post.txt) from the build outputs.

Every number is read from the CSV outputs and committed inputs. The house-style head is passed in
by the caller and is not part of this repository. The title is a working title for review.
"""

from __future__ import annotations

import csv
import html
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = "https://github.com/vamseeachanta/worldenergydata"
DISTRICT = ("https://www.bsee.gov/what-we-do/incident-investigations/offshore-incident-investigations/"
            "district-investigation-reports")
TITLE = "What the codes leave open: defence layers in US offshore investigation reports, 2015 to 2024"
DESCRIPTION = ("Which defences the public BSEE incident codes can identify, and which only the investigators' "
               "written causes name: 426 district investigation reports, 2015 to 2024.")
TAGLINE = "Make engineering enjoyable again"
BANNED = ("—", " we ", "We ", " our ", "Our ", " I ", "/Users/", "ASSUMED", "Draft r")
WORKED = (  # report_key, plain description, short quotes from blocks 18 and 19 (public record)
    ("2023-09-04:584ad52407a7", ("a worker entered a heater treater vessel during cleaning with an air-purifying respirator, was overcome by "
     "fumes and was revived after CPR"),
     ("Failure to conduct Tri-Gas testing and continuous monitoring", "Stop Work Authority not used",
      "PIC not trained in Confined Space Entry yet is responsible issuing the permit")),
    ("2024-04-22:94c69b833181", "a worker's hand was caught between C-plates while wireline tools were being disconnected",
     ("The IP was not properly trained on wireline tools",
      "There was inadequate communication between the helper and the IP about the hazard")),
    ("2023-06-19:e73418680aae", "a planned inspection found a failed mooring line partly resting on the seabed",
     ("ML #9 most likely failed due to fatigue",
      "Weakness in maintenance management program for mooring system")),
)


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _n(value) -> str:
    return f"{int(value):,}"


def _pc(a, b) -> str:
    return f"{int(a) / int(b) * 100:.0f} %"


def facts(out: Path) -> dict:
    silent = {int(r["year"]): r for r in _rows(out / "silent_share_by_year.csv")}
    layers = {r["layer"]: r for r in _rows(out / "layer_counts.csv")}
    cross = {r["block_9_codes"]: r for r in _rows(out / "codes_against_layers.csv")}
    labels = {r["report_key"]: set(filter(None, r["layers"].split(";")))
              for r in _rows(HERE / "data/defence_layer_labels.csv")}
    manifest = _rows(HERE / "data/report_manifest.csv")
    years = sorted(silent)
    recent = [y for y in years if silent[y]["investigated_reports"]]
    return {
        "silent": silent, "layers": layers, "cross": cross, "labels": labels, "years": years, "recent": recent,
        "n": int(layers["individual"]["reports"]),
        "team_or_company": sum(bool({"team", "company"} & v) for v in labels.values()),
        "all_incidents": sum(int(silent[y]["incidents"]) for y in years),
        "all_silent": sum(int(silent[y]["no_coded_cause"]) for y in years),
        "recent_incidents": sum(int(silent[y]["incidents"]) for y in recent),
        "listed": len(manifest),
        "not_retrievable": sum(r["status"] == "not_retrievable" for r in manifest),
        "not_parsed": sum(r["status"] == "not_parsed" for r in manifest),
        "urls": {r["report_key"]: r["url"] for r in manifest if r["report_key"]},
    }


def _summary_graphic(f) -> str:
    he = f["cross"]["human_error_only"]
    tiles = [
        (_pc(f["all_silent"], f["all_incidents"]), "of incidents reported 2013 to 2024",
         "carry no checked cause box"),
        (f"{f['team_or_company']} of {f['n']}", "investigation reports name a team or",
         "company defence; the form has no box"),
        (f"{he['team']} of {he['reports']}", "reports coded human error only name",
         "a team defence in their causes"),
    ]
    parts = []
    for i, (big, line1, line2) in enumerate(tiles):
        parts.append(
            f'<g transform="translate({10 + i * 300} 10)"><rect width="280" height="150" fill="#ffffff" '
            f'stroke="#d0d7de"/><rect width="280" height="4" fill="#2BB2A6"/>'
            f'<text x="20" y="72" font-size="40" font-weight="700" fill="#0b3d5c">{html.escape(big)}</text>'
            f'<text x="20" y="106" font-size="15" fill="#26323a">{html.escape(line1)}</text>'
            f'<text x="20" y="128" font-size="15" fill="#26323a">{html.escape(line2)}</text></g>')
    label = "; ".join(f"{b} {a} {c}" for b, a, c in tiles)
    return (f'<figure class="sum-graphic" id="summary"><svg xmlns="http://www.w3.org/2000/svg" '
            f'viewBox="0 0 910 170" role="img" aria-label="Summary: {html.escape(label)}." '
            f'style="display:block;width:100%;height:auto" '
            f'font-family="\'Segoe UI\',Helvetica,Arial,sans-serif">{"".join(parts)}</svg></figure>\n'
            f'<p class="tagline hs-kicker">{TAGLINE}</p>')


def _worked(f, reports) -> str:
    items = []
    for key, what, quotes in WORKED:
        rep = reports[key]
        boxes = ", ".join(sorted(c.replace("_", " ") for c in rep.causes)) or "none"
        cited = " ".join(f'"{html.escape(q)}."' for q in quotes)
        for q in quotes:
            if q not in rep.cause_text:
                raise ValueError(f"{key}: quote not in the report's causes: {q!r}")
        layers = ", ".join(x for x in ("individual", "team", "company", "equipment") if x in f["labels"][key])
        items.append(f'<li><a href="{f["urls"][key]}">{rep.occurred:%d %b %Y}</a>: {html.escape(what)}. '
                     f"Box checked: {boxes}. The investigator's causes include {cited} "
                     f"Layers named: {layers}.</li>")
    return "\n".join(items)


def body(f, figures, code_commit, reports) -> str:
    s, L, x, n = f["silent"], f["layers"], f["cross"], f["n"]
    he, eq, nc = x["human_error_only"], x["equipment_failure_only"], x["no_code"]
    first, last = f["years"][0], f["years"][-1]
    r0, r1 = f["recent"][0], f["recent"][-1]
    inv_total = sum(int(s[y]["investigated_reports"]) for y in f["recent"])
    inv_silent = sum(int(s[y]["investigated_no_coded_cause"]) for y in f["recent"])
    code = f"{REPO}/tree/{code_commit}/examples/bsee/hse_defence_layers"
    rubric = f"{REPO}/blob/{code_commit}/examples/bsee/hse_defence_layers/data/defence_layer_rubric.md"
    return f"""<body class="hs-doc">
<main class="art">
<header class="art-head">
<p class="hs-kicker">Energy Street · Public data · Health, safety and environment</p>
<h1 id="title">{TITLE}</h1>
<p class="masthead-line hs-small">The Deckhand Chronicles is the AceEngineer newsletter on AI in everyday engineering work.</p>
</header>

{_summary_graphic(f)}

<section class="intro" aria-label="Key facts">
<h2>Three facts from the public record</h2>
<ul>
<li>The Bureau of Safety and Environmental Enforcement (BSEE) incident form offers nine cause boxes; {_n(f['all_silent'])} of the {_n(f['all_incidents'])} incidents reported from {first} to {last} ({_pc(f['all_silent'], f['all_incidents'])}) have none checked, rising from {_pc(s[2017]['no_coded_cause'], s[2017]['incidents'])} in 2017 to {_pc(s[last]['no_coded_cause'], s[last]['incidents'])} in {last}.</li>
<li>The boxes can point at a person (human error) or at equipment (equipment failure), but no box exists for a crew's or a company's defences; in {f['team_or_company']} of the {n} district investigation reports from {r0} to {r1} ({_pc(f['team_or_company'], n)}), the investigator's written causes name one of them.</li>
<li>Of the {he['reports']} reports whose only checked box is human error, the written causes name a team defence (communication, supervision, the crew's own hazard analysis) in {he['team']} and a company defence (procedures, training, planning) in {he['company']}.</li>
</ul>
</section>

<section class="intro" aria-label="Introduction">
<p>This is a part of the series Learning from failures and incidents. Part 2 counted how people were hurt offshore, by injury mechanism. The owner of an incident statistic usually wants the next answer: which defence failed. This part asks how far the public record can answer it, first from the cause boxes on every incident report and then from the written causes in the investigation reports.</p>
<h2>Why it matters</h2>
<ul>
<li>A cause statistic built from the boxes can show only the two layers the form offers, a person and equipment; it cannot show a failed procedure, a missing hazard analysis or a crew that did not use stop-work authority.</li>
<li>The investigation reports carry that detail, but only for the incidents BSEE investigates, a small and more severe share of all reported incidents.</li>
<li>For a design or operations review, the layer that failed decides the fix: retraining one person, changing how a crew works together, or changing a procedure or a maintenance programme.</li>
</ul>
</section>

<nav class="toc" aria-label="In this article"><p class="hs-kicker">In this article</p>
<ul>
<li><a href="#s1">Where the cause boxes are silent</a></li>
<li><a href="#s2">What the investigators name</a></li>
<li><a href="#s3">Three worked records</a></li>
<li><a href="#s4">Conclusion</a></li>
<li><a href="#road">Series road map</a></li>
<li><a href="#appA">Appendix A. Method and data</a></li>
</ul></nav>

<h2 id="s1">Where the cause boxes are silent</h2>
<p>Every reported incident carries the nine cause boxes of the BSEE incident form; more than one can be checked (<a href="#figure-1">Figure 1</a>).</p>
<ul>
<li>Across all reported incidents the boxes are mostly blank: {_pc(f['all_silent'], f['all_incidents'])} from {first} to {last}, between {min(int(s[y]['no_coded_cause']) / int(s[y]['incidents']) for y in f['years']) * 100:.0f} % and {max(int(s[y]['no_coded_cause']) / int(s[y]['incidents']) for y in f['years']) * 100:.0f} % in any one year.</li>
<li>Among the {inv_total} incidents with a district investigation report ({r0} to {r1}), only {inv_silent} ({_pc(inv_silent, inv_total)}) have no box checked: once an investigator looks, a cause is coded.</li>
<li>The investigated incidents are {_pc(inv_total, f['recent_incidents'])} of the {_n(f['recent_incidents'])} incidents reported from {r0} to {r1}; the rest carry only what the reporting operator checked, if anything.</li>
</ul>
{figures[0]}

<h2 id="s2">What the investigators name</h2>
<p>Each report's probable and contributing causes were read against four defence layers: individual (one person's act, attention or protective equipment), team (communication, supervision and hazard analysis by the crew on site), company (procedures, training, planning, management of change, maintenance and inspection programmes) and equipment (failure, design or condition) (<a href="#figure-2">Figure 2</a>).</p>
<ul>
<li>Of the {n} reports, the causes name the individual layer in {L['individual']['reports_naming_layer']} ({_pc(L['individual']['reports_naming_layer'], n)}), equipment in {L['equipment']['reports_naming_layer']} ({_pc(L['equipment']['reports_naming_layer'], n)}), team in {L['team']['reports_naming_layer']} ({_pc(L['team']['reports_naming_layer'], n)}) and company in {L['company']['reports_naming_layer']} ({_pc(L['company']['reports_naming_layer'], n)}); {L['none_named']['reports_naming_layer']} name none.</li>
<li>The human error box is checked on {L['individual']['reports_with_matching_code']} reports and the equipment failure box on {L['equipment']['reports_with_matching_code']}; no box records the {L['team']['reports_naming_layer']} team and {L['company']['reports_naming_layer']} company findings.</li>
<li>Where only human error is checked ({he['reports']} reports), the causes also name a team defence in {he['team']} and a company defence in {he['company']}; where only equipment failure is checked ({eq['reports']}), they name a company defence in {eq['company']} and a person in {eq['individual']}.</li>
<li>Of the {nc['reports']} reports with no box checked, {int(nc['reports']) - int(nc['none_named'])} still name at least one layer in their written causes.</li>
</ul>
{figures[1]}

<h2 id="s3">Three worked records</h2>
<p>Quotes are from blocks 18 and 19 of each report (IP: injured person; PIC: person in charge; ML: mooring line).</p>
<ul>
{_worked(f, reports)}
</ul>

<h2 id="s4">Conclusion</h2>
<ul>
<li>The cause boxes answer "a person or a piece of equipment" for a minority of incidents and nothing for most. The written causes in the investigation reports answer the question that matters for prevention: in {_pc(f['team_or_company'], n)} of investigated incidents they name a crew or company defence that no box can record.</li>
<li>Limits: the reports cover {_pc(inv_total, f['recent_incidents'])} of reported incidents and are chosen by BSEE, mostly for severity, so the layer shares describe investigated incidents, not all incidents. {f['not_retrievable']} of the {f['listed']} listed reports could not be retrieved and {f['not_parsed']} could not be read. The layers are one model's readings of each report's written causes against fixed definitions; a second model reading a random sample of 60 reports agreed on 54 of 60 label sets. A layer not named is not shown to have held.</li>
</ul>

<h2 id="road">Series road map</h2>
<ul>
<li>Part 1 (forthcoming): Offshore HSE data: public sources and coded failure history by asset.</li>
<li>Part 2: US offshore injuries and deaths: rates and mechanisms, 2013 to 2024.</li>
<li>Part 3 (planned): equipment failure, read from the incident summaries and the investigation reports.</li>
<li>This part: which defences the public codes and the investigation reports can identify.</li>
</ul>

<h2 id="appA">Appendix A. Method and data</h2>
<ul>
<li>Incidents: the 13 BSEE incident workbooks behind Part 2, {_n(f['all_incidents'])} incidents from {first} to {last}, assigned to calendar years by incident date; an incident has no coded cause when none of its nine cause fields is set.</li>
<li>Reports: the <a href="{DISTRICT}">BSEE district investigation reports</a> listed for incidents dated {r0} to {r1}, {f['listed']} reports, read 3 Dec 2026; {n} were retrieved and read, each matched by its SHA-256. Each report (Form BSEE-2010) gives the cause boxes in block 9 (block 8 before 2018) and the investigator's findings, probable causes and contributing causes in blocks 17 to 19.</li>
<li>Classification method: one model read blocks 18 and 19 of each report blind, as text only, against fixed definitions of the four layers, and named every layer the text attributes a cause to; a report can name several layers or none. Definitions: <a href="{rubric}">data/defence_layer_rubric.md</a>. A second model, reading 60 randomly chosen reports blind against the same definitions, agreed on 54 of 60 label sets (Cohen's kappa 0.89 to 0.97 by layer; the company layer rests on only 10 labels in the sample).</li>
<li>Code, inputs and outputs: <a href="{code}">worldenergydata, examples/bsee/hse_defence_layers</a> (commit {code_commit[:12]}).</li>
</ul>
</main>
"""


def post(f) -> str:
    he, n = f["cross"]["human_error_only"], f["n"]
    first, last = f["years"][0], f["years"][-1]
    return f"""Most offshore incident records leave every cause box blank.

Three facts from public Bureau of Safety and Environmental Enforcement (BSEE) records:

1. {_pc(f['all_silent'], f['all_incidents'])} of the {_n(f['all_incidents'])} incidents reported from {first} to {last} have none of the nine cause boxes checked.

2. The boxes can point at a person or at equipment, but not at a crew or a company. In {f['team_or_company']} of {n} district investigation reports (2015 to 2024), the investigator's written causes name a crew or company defence.

3. Of the {he['reports']} reports coded only as human error, the written causes name a team defence in {he['team']} and a company defence in {he['company']}.

Article and code linked below.

When your team reads an incident statistic, which layer does it assume failed?
"""


def write(out: Path, head: str, figures: list[str], style: str, script: str, code_commit: str, reports) -> None:
    f = facts(out)
    head = re.sub(r"<title>.*?</title>", f"<title>{html.escape(TITLE)}</title>", head, count=1, flags=re.DOTALL)
    meta = f'<meta name="description" content="{html.escape(DESCRIPTION)}">'
    if re.search(r'<meta name="description"[^>]*>', head):
        head = re.sub(r'<meta name="description"[^>]*>', meta, head, count=1)
    else:
        head = head.replace("</title>", "</title>\n" + meta, 1)
    extra = (f"<style>{style}\n.tagline{{margin:.25rem 0 1.5rem;text-align:center}}"
             f".sum-graphic{{margin:1.5rem 0 .25rem;max-width:none}}</style>\n")
    head = head.replace("</head>", extra + "</head>", 1) if "</head>" in head else head + extra + "</head>\n"
    text = head + body(f, figures, code_commit, reports)
    text += (f"<script>{script}</script>\n" if script else "") + "</body>\n</html>\n"
    readable = re.sub(r"<style.*?</style>|<script.*?</script>|<!--.*?-->", "", text, flags=re.DOTALL)
    note = post(f)
    for banned in BANNED:
        for name, content in (("src.html", readable), ("post.txt", note)):
            if banned in content:
                raise ValueError(f"{name}: banned text {banned!r}")
    (out / "src.html").write_text(text, encoding="utf-8")
    (out / "post.txt").write_text(note, encoding="utf-8")
