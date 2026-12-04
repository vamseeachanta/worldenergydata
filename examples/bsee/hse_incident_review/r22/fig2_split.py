"""r2.2: Figure 2 split into one comparison per figure (Gemini review of r2.1, house musts).
Figure 2a: share of lost-time and of other recordable incidents in each mechanism (two aligned share panels).
Figure 2b: work-related deaths in each mechanism (one people panel, not interactive).
Counts come from output/mechanism_counts.json; bar and label helpers are the r2.1 ones in r21/fig2.py."""
import json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "r21"))
from fig2 import NAMES, YS, axis, bars  # noqa: E402

HEAD = ('<svg xmlns="http://www.w3.org/2000/svg"{cls} viewBox="0 0 960 392" role="group" aria-labelledby="hse-{n}-title" '
        'aria-describedby="hse-{n}-desc" style="display:block;width:100%;min-width:640px;height:auto;background:white" '
        'font-family="\'Segoe UI\',Helvetica,Arial,sans-serif" font-size="13" fill="#26323a">'
        '<title id="hse-{n}-title">{title}</title><desc id="hse-{n}-desc">{desc}</desc>')


def counts(window_key):
    return json.load(open(HERE.parent / "output" / "mechanism_counts.json"))[window_key]


def labels():
    out = []
    for (k, name), y in zip(NAMES, YS):
        fill = "#5a6b76" if k == "other_or_unstated" else "#26323a"
        out.append(f'<text x="250" y="{y + 13}" text-anchor="end" fill="{fill}">{name}</text>')
    out.append('<line x1="20" x2="928" y1="289" y2="289" stroke="#b8c4cc" stroke-width="0.8" class="ix-deco"></line>')
    return "".join(out)


def svg_a(window_key, period):
    m = counts(window_key)
    no, nl = sum(m["other_injury"].values()), sum(m["lost_time"].values())
    assert max(max(v / no for v in m["other_injury"].values()), max(v / nl for v in m["lost_time"].values())) <= 0.30
    title = f"Figure 2a. Injury mechanisms, lost-time and other recordable incidents, offshore (US), {period}"
    desc = ("Two aligned panels on one mechanism axis: the share of lost-time incidents and the share of other recordable "
            "incidents in each mechanism.")
    s = [HEAD.format(cls=' class="ix" data-kind="panels"', n="2a", title=title, desc=desc),
         f'<g class="lg" data-band="lost_time"><rect x="268" y="24" width="17" height="12" fill="#0b3d5c"></rect><text x="292" y="34">Lost-time incidents (n = {nl})</text></g>',
         f'<g class="lg" data-band="other_injury"><rect x="600" y="24" width="17" height="12" fill="#9aa8b2"></rect><text x="624" y="34">Other recordable (n = {no})</text></g>',
         labels()]
    for x0, band, label, fill, data in ((268, "lost_time", "Lost-time incidents", "#0b3d5c", m["lost_time"]),
                                        (600, "other_injury", "Other recordable", "#9aa8b2", m["other_injury"])):
        s.append('<g class="pn" data-top="78" data-bottom="330" data-fix="1">' + axis(x0, [0, 10, 20, 30], 90, lambda t: f"{t} %")
                 + f'<text x="{x0 + 135}" y="368" text-anchor="middle" font-size="12" font-weight="700" fill="#26323a">Share of incidents</text>'
                 + bars(band, label, data, x0, 270 / 0.30, fill, period) + "</g>")
    s.append("</svg>")
    return "".join(s), title


def svg_b(window_key, period):
    m = counts(window_key)
    nd = sum(m["deaths"].values())
    assert max(m["deaths"].values()) <= 6
    title = f"Figure 2b. Work-related deaths by mechanism, offshore (US), {period}"
    desc = "Bars of the number of work-related deaths in each mechanism, from the hand review of the fatal incident summaries."
    s = [HEAD.format(cls=' class="fg-static"', n="2b", title=title, desc=desc),
         f'<g class="lg" data-band="work_related_deaths"><rect x="268" y="24" width="17" height="12" fill="#26323a"></rect><text x="292" y="34">Work-related deaths (n = {nd})</text></g>',
         labels(),
         '<g class="pn" data-top="78" data-bottom="330" data-fix="1" data-int="1">' + axis(268, [0, 2, 4, 6], 120, str)
         + '<text x="448" y="368" text-anchor="middle" font-size="12" font-weight="700" fill="#26323a">People</text>'
         + bars("work_related_deaths", "Work-related deaths", m["deaths"], 268, 60, "#26323a", period, people=True) + "</g>",
         "</svg>"]
    return "".join(s), title
