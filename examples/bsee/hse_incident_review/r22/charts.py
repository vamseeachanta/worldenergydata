"""r2.2: stack() takes an explicit tick step and marks integer panels data-int="1".
Stacked-bar and line chart markup in the r2.0 ix_toggle v2.2 form (viewBox 960 x 410, plot 130 to 940 x 70 to 340).
Geometry and number formats follow worldenergydata examples/bsee/hse_incident_review/build.py (c2, nice, stack_rects)."""
import math
from html import escape
L, R, T, B = 130, 940, 70, 340
DI = ' data-int="1"'
def c2(value):
    t = value * 1000
    if t == int(t) and abs(int(t)) % 10 == 5:
        h = math.floor(t / 10)
        if h % 2: h += 1
        text = f"{h / 100:.2f}"
    else:
        text = f"{value:.2f}"
    if "." in text: text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text
def nice(vmax, integer=False):
    k = math.floor(math.log10(vmax))
    for p in range(k - 1, k + 2):
        for c in (1, 2, 2.5, 5):
            step = c * 10.0 ** p; m = math.ceil(vmax / step - 1e-9)
            if m <= 5:
                if integer and step < 1: return float(max(1, math.ceil(vmax))), 1.0
                return m * step, step
def tick_fmt(step):
    """Integers print bare; a fractional step (2.5) prints each tick with its own fewest decimals (2.5, 5, 7.5)."""
    if step >= 1 and float(step).is_integer():
        return lambda v: f"{v:.0f}"
    d = max(1, -math.floor(math.log10(step)) + (0 if (step * 10 ** -math.floor(math.log10(step))).is_integer() else 1))
    return lambda v: (f"{v:.{d}f}".rstrip("0").rstrip(".") if v else "0")
def head(num, title, desc, kind):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" class="ix" data-kind="{kind}" viewBox="0 0 960 410" role="group" '
            f'aria-labelledby="hse-{num}-title" aria-describedby="hse-{num}-desc" style="display:block;width:100%;min-width:640px;height:auto;background:white" '
            f'font-family="\'Segoe UI\',Helvetica,Arial,sans-serif" font-size="13" fill="#26323a"><title id="hse-{num}-title">{escape(title)}</title>'
            f'<desc id="hse-{num}-desc">{escape(desc)}</desc>')
def axis(ymax, step, label, fmt):
    s = ['<g class="ax">']
    for i in range(round(ymax / step) + 1):
        v = i * step; y = B - (B - T) * v / ymax
        s.append(f'<line x1="{L}" y1="{c2(y)}" x2="{R}" y2="{c2(y)}" stroke="#d7dde1" stroke-width="0.7"></line>'
                 f'<text x="{L - 8}" y="{c2(y + 3.5)}" font-size="12" text-anchor="end">{fmt(v)}</text>')
    s.append('</g>')
    s.append(f'<text x="0" y="0" text-anchor="middle" transform="translate(86 {(T + B) / 2}) rotate(-90)" font-weight="700">{escape(label)}</text>')
    return "".join(s)
def legend(items, xs, line=False):
    s = []
    for (band, name, fill, *rest), x in zip(items, xs):
        if line:
            dash = ' stroke-dasharray="5 3"' if rest and rest[0] else ""
            s.append(f'<g class="lg" data-band="{band}"><line x1="{x}" x2="{x + 17}" y1="30" y2="30" stroke="{fill}" stroke-width="2.5"{dash}></line><text x="{x + 24}" y="34">{escape(name)}</text></g>')
        else:
            s.append(f'<g class="lg" data-band="{band}"><rect x="{x}" y="24" width="17" height="12" fill="{fill}"></rect><text x="{x + 24}" y="34">{escape(name)}</text></g>')
    return "".join(s)
def stack(num, title, desc, years, bands, values, tips, ylabel, legend_x, tot_fmt, integer=False, years_before_tot=True,
          hide_zero_tot=False, ymax=None, breaks=(), step=None):
    """bands: (key, name, fill); values[year] -> list per band; tips[(year, band)] -> hover text.
    breaks: (index_before_which, label) dashed vertical rules marking a definition break."""
    if ymax is None:
        ymax, step = nice(max(sum(v) for v in values.values()), integer)
    elif step is None:
        step = nice(ymax, integer)[1]
    fmt = tick_fmt(step)
    s = [head(num, title, desc, "stack"), legend(bands, legend_x),
         f'<g class="pn" data-top="{T}" data-bottom="{B}" data-ymax="{c2(ymax)}"{DI if integer else ""}>', axis(ymax, step, ylabel, fmt)]
    slot = (R - L) / len(years)
    def y_of(v): return B - (B - T) * v / ymax
    for k, (band, name, fill) in enumerate(bands):
        s.append(f'<g class="sr" data-band="{band}">')
        for i, yr in enumerate(years):
            base = sum(float(f"{v:.4f}") for v in values[yr][:k]); v_text = f"{values[yr][k]:.4f}"; v = float(v_text)
            x = L + slot * (i + 0.5)
            s.append(f'<rect class="b" data-i="{i}" data-v="{v_text}" x="{c2(x - slot * 0.36)}" y="{c2(y_of(base + v))}" '
                     f'width="{c2(slot * 0.72)}" height="{c2(y_of(base) - y_of(base + v))}" fill="{fill}"><title>{escape(tips[(yr, band)])}</title></rect>')
        s.append('</g>')
    labels = "".join(f'<text x="{c2(L + slot * (i + 0.5))}" y="358" text-anchor="middle" font-size="12">{yr}</text>' for i, yr in enumerate(years))
    tots = []
    for i, yr in enumerate(years):
        total = sum(float(f"{v:.4f}") for v in values[yr])
        hide = ' style="display:none"' if hide_zero_tot and total == 0 else ""
        tots.append(f'<text class="tot" data-i="{i}" x="{c2(L + slot * (i + 0.5))}" y="{c2(y_of(total) - 4)}" text-anchor="middle" '
                    f'font-size="11.5" stroke="white" stroke-width="5" paint-order="stroke"{hide}>{tot_fmt(total)}</text>')
    s.append(labels + "".join(tots) if years_before_tot else "".join(tots) + labels)
    s.append('</g>')
    s.append(deco(breaks, slot))
    s.append(f'<text x="{(L + R) / 2}" y="394" text-anchor="middle" font-weight="700">Calendar year</text></svg>')
    return "".join(s)
def deco(breaks, slot):
    out = []
    for idx, lab in breaks:
        x = c2(L + slot * idx)
        out.append(f'<line class="ix-deco" x1="{x}" x2="{x}" y1="{T - 4}" y2="{B}" stroke="#5a6b76" stroke-width="1.2" stroke-dasharray="4 3"></line>'
                   f'<text class="ix-deco" x="{c2(L + slot * idx + 6)}" y="{T + 8}" font-size="11.5" fill="#5a6b76">{escape(lab)}</text>')
    return "".join(out)
def lines(num, title, desc, years, series, ylabel, legend_x, ymax, step, fmt="{:.2f}", tips=None, breaks=()):
    """series: (band, name, color, dashed, {year: value}, tip_template). Only years present are drawn."""
    s = [head(num, title, desc, "line"), legend([(b, n, c, d) for b, n, c, d, *_ in series], legend_x, line=True),
         f'<g class="pn" data-top="{T}" data-bottom="{B}" data-ymax="{c2(ymax)}">',
         axis(ymax, step, ylabel, (lambda v: f"{v:.0f}") if step >= 1 else (lambda v: f"{v:.{max(0, -math.floor(math.log10(step)))}f}"))]
    slot = (R - L) / len(years)
    def y_of(v): return B - (B - T) * v / ymax
    for band, name, color, dashed, data, tip in series:
        dash = ' stroke-dasharray="5 3"' if dashed else ""
        pts = [(L + slot * (years.index(y) + 0.5), y_of(v), y, v) for y, v in sorted(data.items())]
        cuts = sorted(years[i] for i, _ in breaks)
        segs, cur = [], []
        for p in pts:
            if cur and any(cur[-1][2] < c <= p[2] for c in cuts):
                segs.append(cur); cur = []
            cur.append(p)
        segs.append(cur)
        s.append(f'<g class="sr" data-band="{band}">' + "".join(
            f'<polyline points="{" ".join(f"{x:.2f},{yy:.2f}" for x, yy, _, _ in seg)}" fill="none" stroke="{color}" stroke-width="2.5"{dash}></polyline>'
            for seg in segs if len(seg) > 1))
        for x, yy, yr, v in pts:
            s.append(f'<circle cx="{x:.2f}" cy="{yy:.2f}" r="3.5" fill="{color}"><title>{escape(tip.format(year=yr, v=v))}</title></circle>')
        x, yy, _, v = pts[-1]
        s.append(f'<text x="{x + 14:.2f}" y="{yy + 4:.2f}" font-size="11.5" font-weight="600">{fmt.format(v)}</text></g>')
    s.append("".join(f'<text x="{c2(L + slot * (i + 0.5))}" y="358" text-anchor="middle" font-size="12">{yr}</text>' for i, yr in enumerate(years)))
    s.append('</g>')
    s.append(deco(breaks, slot))
    s.append(f'<text x="{(L + R) / 2}" y="394" text-anchor="middle" font-weight="700">Calendar year</text></svg>')
    return "".join(s)
