"""Figure 2 chart markup (mechanism panels) for one window of mechanism counts, keeping the r2.0 geometry: two share panels at 190 px per 30 %, one people panel at 30 px per person."""
from html import escape
NAMES = [("fall_slip_trip", "Fall, slip, trip or into water"), ("struck_by", "Struck by object or load"),
         ("caught_between", "Caught or crushed between"), ("overexertion", "Strain or overexertion"),
         ("burn_exposure", "Burn, exposure or energy release"), ("transport", "Personnel transfer or transport"),
         ("other_or_unstated", "Other or not stated")]
YS = [86, 120, 154, 188, 222, 256, 304]
def c2(v):
    t = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if t in ("-0", "") else t
def pct(n, d): return round(100 * n / d)
def bars(sr_band, label, counts, x0, scale, fill, period, people=False):
    total = sum(counts.values()); out = [f'<g class="sr" data-band="{sr_band}">']
    for (k, name), y in zip(NAMES, YS):
        n = counts[k]
        w = n * scale if people else n / total * scale
        op = ' fill-opacity="0.45"' if k == "other_or_unstated" else ""
        if people:
            t = f"{label}, {name.lower()}: {n} {'person' if n == 1 else 'people'} of {total}, {period}"; lab = f"{n}"
        else:
            t = f"{label}, {name.lower()}: {n} incidents of {total} ({pct(n, total)} %), {period}"; lab = f"{pct(n, total)} % ({n})"
        out.append(f'<rect x="{x0}" y="{y}" width="{c2(w)}" height="18" fill="{fill}"{op}><title>{escape(t)}</title></rect>'
                   f'<text x="{c2(x0 + w + 5)}" y="{y + 13.5}" font-size="11.5">{lab}</text>')
    out.append("</g>"); return "".join(out)
def axis(x0, ticks, step_px, fmt):
    parts = ['<g class="ax">']
    for i, t in enumerate(ticks):
        x = c2(x0 + i * step_px)
        parts.append(f'<line x1="{x}" x2="{x}" y1="72" y2="330" stroke="#d7dde1" stroke-width="0.7"></line>'
                     f'<text x="{x}" y="346" text-anchor="middle" font-size="12">{fmt(t)}</text>')
    parts.append("</g>"); return "".join(parts)
def svg(m, period, number="2"):
    """m: {"other_injury": {...}, "lost_time": {...}, "deaths": {...}} counts by mechanism."""
    no, nl, nd = (sum(m[k].values()) for k in ("other_injury", "lost_time", "deaths"))
    maxshare = max(max(v / no for v in m["other_injury"].values()), max(v / nl for v in m["lost_time"].values()))
    assert maxshare <= 0.30 and max(m["deaths"].values()) <= 6
    title = f"Figure {number}. Injury and death mechanisms, offshore (US), {period}"
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" class="ix" data-kind="panels" viewBox="0 0 960 392" role="group" aria-labelledby="hse-2-title" aria-describedby="hse-2-desc" style="display:block;width:100%;min-width:640px;height:auto;background:white" font-family="\'Segoe UI\',Helvetica,Arial,sans-serif" font-size="13" fill="#26323a">',
         f'<title id="hse-2-title">{title}</title><desc id="hse-2-desc">Three aligned panels on one mechanism axis: share of other recordable and of lost-time injury incidents in each mechanism, and the number of work-related deaths in each.</desc>',
         f'<g class="lg" data-band="other_injury"><rect x="268" y="24" width="17" height="12" fill="#9aa8b2"></rect><text x="292" y="34">Other recordable (n = {no})</text></g>',
         f'<g class="lg" data-band="lost_time"><rect x="508" y="24" width="17" height="12" fill="#0b3d5c"></rect><text x="532" y="34">Lost-time incidents (n = {nl})</text></g>',
         f'<g class="lg" data-band="work_related_deaths"><rect x="748" y="24" width="17" height="12" fill="#26323a"></rect><text x="772" y="34">Work-related deaths (n = {nd})</text></g>']
    for (k, name), y in zip(NAMES, YS):
        fill = "#5a6b76" if k == "other_or_unstated" else "#26323a"
        s.append(f'<text x="250" y="{y + 13}" text-anchor="end" fill="{fill}">{name}</text>')
    s.append('<line x1="20" x2="928" y1="289" y2="289" stroke="#b8c4cc" stroke-width="0.8" class="ix-deco"></line>')
    for x0, band, label, fill, data in ((268, "other_injury", "Other recordable", "#9aa8b2", m["other_injury"]),
                                        (508, "lost_time", "Lost-time incidents", "#0b3d5c", m["lost_time"])):
        s.append('<g class="pn" data-top="78" data-bottom="330" data-fix="1">' + axis(x0, [0, 10, 20, 30], 190 / 3, lambda t: f"{t} %")
                 + f'<text x="{x0 + 95}.0" y="368" text-anchor="middle" font-size="12" font-weight="700" fill="#26323a">Share of incidents</text>'
                 + bars(band, label, data, x0, 190 / 0.30, fill, period) + "</g>")
    s.append('<g class="pn" data-top="78" data-bottom="330" data-fix="1">' + axis(748, [0, 2, 4, 6], 60, str)
             + '<text x="838.0" y="368" text-anchor="middle" font-size="12" font-weight="700" fill="#26323a">People</text>'
             + bars("work_related_deaths", "Work-related deaths", m["deaths"], 748, 30, "#26323a", period, people=True) + "</g>")
    s.append("</svg>")
    return "".join(s), title
