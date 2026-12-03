"""Server-rendered SVG for chips and charts (ported from the Phase 1 prototype)."""

import math

from django import template
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe

from dashboard.demo import BY_KEY, COLLECTIONS

register = template.Library()

EMBLEMS = {
    "crown": '<path d="M37 45 L39.5 31 L45 38 L50 28.5 L55 38 L60.5 31 L63 45 Z"/><rect x="37" y="46.5" width="26" height="3" rx="1"/>',
    "diamond": '<path d="M41 34 L45 29 L55 29 L59 34 L50 47 Z"/><path d="M41 34 H59 M45 29 L50 34 L55 29 M50 34 V47" stroke="{cut}" stroke-width=".7" fill="none"/>',
    "bars": '<rect x="39" y="41" width="22" height="6" rx="1"/><rect x="41.5" y="34" width="17" height="6" rx="1"/><rect x="44" y="27" width="12" height="6" rx="1"/>',
    "hex": '<path d="M50 28 L60 33.5 L60 44.5 L50 50 L40 44.5 L40 33.5 Z" fill="none" stroke-width="2.4"/><circle cx="50" cy="39" r="3.4"/><path d="M50 28 V35.6 M60 44.5 L53 41 M40 44.5 L47 41" fill="none" stroke-width="1.4"/>',
    "column": '<rect x="39" y="28" width="22" height="3.2" rx=".8"/><rect x="41.5" y="32" width="3.4" height="11.5"/><rect x="48.3" y="32" width="3.4" height="11.5"/><rect x="55.1" y="32" width="3.4" height="11.5"/><rect x="38" y="44.3" width="24" height="3.4" rx=".8"/>',
}


@register.simple_tag
def chip_defs():
    """Gradients shared by every chip on the page. Include once per page."""

    def grad(gid, colors, diagonal):
        a, b = colors
        return f'<linearGradient id="{gid}" x1="0" y1="0" x2="{1 if diagonal else 0}" y2="1"><stop offset="0" stop-color="{a}"/><stop offset="1" stop-color="{b}"/></linearGradient>'

    defs = "".join(grad("b-" + c.key, c.base, True) + grad("i-" + c.key, c.ins, False) + grad("c-" + c.key, c.center, True) for c in COLLECTIONS)
    defs += '<radialGradient id="sheen" cx=".32" cy=".25" r=".7"><stop offset="0" stop-color="#fff" stop-opacity=".28"/><stop offset=".5" stop-color="#fff" stop-opacity="0"/></radialGradient>'
    return mark_safe(f'<svg width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false"><defs>{defs}</defs></svg>')


@register.simple_tag
def chip_svg(collection_key, denom, size=120, css_class="chip"):
    c = BY_KEY.get(collection_key, COLLECTIONS[0])
    denom = int(denom)
    inlays = "".join(
        f'<rect x="45.5" y="2.4" width="9" height="12.5" rx="1.6" fill="url(#i-{c.key})" transform="rotate({i * 45 + 22.5} 50 50)"/>' for i in range(8)
    )
    label = "1K" if denom >= 1000 else str(denom)
    fs = 17 if len(label) <= 1 else 15.5 if len(label) == 2 else 13
    emblem = EMBLEMS[c.emblem].replace("{cut}", c.base[1])
    return mark_safe(
        f'<svg class="{escape(css_class)}" width="{int(size)}" height="{int(size)}" viewBox="0 0 100 100" role="img" aria-label="{escape(c.name)} chip, {denom} units">'
        f'<circle cx="50" cy="50" r="48.5" fill="url(#b-{c.key})"/>'
        f'<circle cx="50" cy="50" r="48.5" fill="none" stroke="{c.ins[0]}" stroke-opacity=".35" stroke-width=".8"/>{inlays}'
        f'<circle cx="50" cy="50" r="36" fill="none" stroke="{c.ins[0]}" stroke-width="1" stroke-dasharray="1.6 2.1" opacity=".8"/>'
        f'<circle cx="50" cy="50" r="31.5" fill="url(#c-{c.key})" stroke="{c.ins[1]}" stroke-width="1.2"/>'
        f'<g fill="{c.ink}" stroke="{c.ink}" stroke-width="0">{emblem}</g>'
        f'<text x="50" y="66" text-anchor="middle" fill="{c.ink}" font-size="{fs}" font-weight="600">{label}</text>'
        f'<text x="50" y="73.5" text-anchor="middle" fill="{c.ink}" font-size="4.2" letter-spacing="1.6" opacity=".8" class="chip-units">UNITS</text>'
        f'<circle cx="50" cy="50" r="48.5" fill="url(#sheen)"/></svg>'
    )


def _nice_max(v):
    if v <= 0:
        return 1
    p = 10 ** math.floor(math.log10(v))
    n = v / p
    step = 1 if n <= 1 else 2 if n <= 2 else 2.5 if n <= 2.5 else 5 if n <= 5 else 10
    return step * p


def _fmt(v, unit=""):
    s = f"{v:,.0f}"
    return f"{s} {unit}".strip()


@register.simple_tag
def line_chart(points, chart_id="lc", unit="", color="var(--gold)", w=640, h=230):
    """Area/line chart. points = [(label, value)]. Hover targets carry data for the tooltip script."""
    L, R, T, B = 52, 14, 14, 26
    iw, ih = w - L - R, h - T - B
    top = _nice_max(max(v for _, v in points) * 1.08)
    n = len(points)

    def X(i):
        return L + (iw / 2 if n == 1 else i * iw / (n - 1))

    def Y(v):
        return T + ih - v / top * ih

    grid = "".join(
        f'<line class="grid-l" x1="{L}" x2="{w - R}" y1="{Y(top * k / 4):.1f}" y2="{Y(top * k / 4):.1f}"/>'
        f'<text x="{L - 8}" y="{Y(top * k / 4) + 4:.1f}" text-anchor="end">{_fmt(top * k / 4)}</text>'
        for k in range(5)
    )
    d = " ".join(f'{"L" if i else "M"}{X(i):.1f} {Y(v):.1f}' for i, (_, v) in enumerate(points))
    area = f"{d} L{X(n - 1):.1f} {T + ih} L{X(0):.1f} {T + ih} Z"
    xl = "".join(f'<text x="{X(i):.1f}" y="{h - 6}" text-anchor="middle">{escape(lbl)}</text>' for i, (lbl, _) in enumerate(points))
    band = iw / n
    hits = "".join(
        f'<g class="hit"><circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="3" fill="{color}" opacity="{0 if i == n - 1 else .55}"/>'
        f'<rect x="{X(i) - band / 2:.1f}" y="{T}" width="{band:.1f}" height="{ih}" fill="transparent" data-tip="{escape(lbl)}: {escape(_fmt(v, unit))}"><title>{escape(lbl)}: {escape(_fmt(v, unit))}</title></rect></g>'
        for i, (lbl, v) in enumerate(points)
    )
    last_x, last_y = X(n - 1), Y(points[-1][1])
    return mark_safe(
        f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-label="Line chart">'
        f'<defs><linearGradient id="{escape(chart_id)}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{color}" stop-opacity=".32"/><stop offset="1" stop-color="{color}" stop-opacity="0"/></linearGradient></defs>'
        f'{grid}<path d="{area}" fill="url(#{escape(chart_id)})"/>'
        f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>'
        f'{hits}<circle cx="{last_x:.1f}" cy="{last_y:.1f}" r="5" fill="{color}" stroke="#09090b" stroke-width="2"/>{xl}</svg>'
    )


@register.simple_tag
def bar_chart(points, unit="", color="var(--violet)", w=640, h=200):
    L, R, T, B = 34, 8, 12, 26
    iw, ih = w - L - R, h - T - B
    top = _nice_max(max([1] + [v for _, v in points]))
    bw = iw / len(points)

    def Y(v):
        return T + ih - v / top * ih

    grid = "".join(
        f'<line class="grid-l" x1="{L}" x2="{w - R}" y1="{Y(top * k / 4):.1f}" y2="{Y(top * k / 4):.1f}"/>'
        f'<text x="{L - 6}" y="{Y(top * k / 4) + 4:.1f}" text-anchor="end">{_fmt(top * k / 4)}</text>'
        for k in (0, 2, 4)
    )
    last = len(points) - 1
    bars = "".join(
        f'<rect x="{L + i * bw + bw * .2:.1f}" y="{Y(v):.1f}" width="{bw * .6:.1f}" height="{max(0, T + ih - Y(v)):.1f}" rx="3" '
        f'fill="{"var(--gold)" if i == last else color}" opacity="{1 if i == last else .75}" data-tip="{escape(lbl)}: {escape(_fmt(v, unit))}">'
        f'<title>{escape(lbl)}: {escape(_fmt(v, unit))}</title></rect>'
        f'<text x="{L + i * bw + bw / 2:.1f}" y="{h - 6}" text-anchor="middle">{escape(lbl)}</text>'
        for i, (lbl, v) in enumerate(points)
    )
    return mark_safe(f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-label="Bar chart">{grid}{bars}</svg>')


@register.filter
def money(v):
    try:
        return f"{float(v):,.2f}"
    except (TypeError, ValueError):
        return v


@register.filter
def initials(tag):
    return (tag or "").lstrip("@")[:2].upper()


@register.simple_tag
def guess(text):
    return format_html('<span class="guess" title="{}">guess</span>', text)
