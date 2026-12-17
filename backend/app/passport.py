"""Carbon Passport: a one-page A4 PDF drawn with reportlab.

The page is drawn at fixed positions on a single canvas page rather than with
flowing text, so it can never spill onto a second page. Text that does not fit
its slot is shrunk to a minimum size and then truncated; the notes area at the
bottom absorbs whatever height is left and reports how many notes it dropped.
"""
import io
from typing import Any, Dict, List, Optional, Tuple

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas as rl_canvas

from app.brand import draw_mark
from app.fixcards import format_inr

PAGE_W, PAGE_H = A4
MARGIN = 40.0
CONTENT_W = PAGE_W - 2 * MARGIN
RIGHT = MARGIN + CONTENT_W

INK = HexColor("#0f172a")
SLATE = HexColor("#334155")
MUTED = HexColor("#64748b")
RULE = HexColor("#cbd5e1")
TINT = HexColor("#f1f5f9")
INDIGO = HexColor("#b5400e")
INDIGO_MID = HexColor("#94a3b8")
INDIGO_TINT = HexColor("#f1f5f9")

SANS = "Helvetica"
SANS_B = "Helvetica-Bold"
MONO = "Courier"
MONO_B = "Courier-Bold"

FOOTER_RULE_Y = 62.0
NOTE_SIZES = (7.5, 7.0, 6.5, 6.0)
MAX_NOTE_CHARS = 420

_REPLACEMENTS = {
    "\u20b9": "Rs ", "\u2082": "2", "\u2192": "->", "\u2011": "-", "\u2212": "-",
    "\u00a0": " ", "\u2265": ">=", "\u2264": "<=",
}


def _clean(value: Any) -> str:
    """Single-line text restricted to what the built-in fonts can draw."""
    text = "" if value is None else str(value)
    for bad, good in _REPLACEMENTS.items():
        text = text.replace(bad, good)
    text = " ".join(text.split())
    return text.encode("cp1252", "replace").decode("cp1252")


def _f(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _n(value: Any, places: int = 4) -> str:
    number = _f(value)
    if number is None:
        return "-"
    return ("{:,.%df}" % places).format(number)


def _delta_pct(before: Any, after: Any) -> str:
    b, a = _f(before), _f(after)
    if b is None or a is None or b == 0:
        return ""
    return "%+.1f%%" % ((a - b) / b * 100.0)


def _fit(text: Any, font: str, size: float, max_w: float, min_size: float = 5.5) -> Tuple[str, float]:
    text = _clean(text)
    while size > min_size and stringWidth(text, font, size) > max_w:
        size -= 0.5
    if stringWidth(text, font, size) > max_w:
        while text and stringWidth(text + "...", font, size) > max_w:
            text = text[:-1]
        text = text.rstrip() + "..."
    return text, size


def _wrap(text: Any, font: str, size: float, width: float) -> List[str]:
    lines: List[str] = []
    current = ""
    for word in _clean(text).split(" "):
        # A single token wider than the column is cut into pieces instead of overflowing.
        while stringWidth(word, font, size) > width:
            if current:
                lines.append(current)
                current = ""
            cut = len(word)
            while cut > 1 and stringWidth(word[:cut], font, size) > width:
                cut -= 1
            lines.append(word[:cut])
            word = word[cut:]
        trial = word if not current else current + " " + word
        if stringWidth(trial, font, size) <= width:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


class _Pen:
    def __init__(self, c):
        self.c = c

    def text(self, x, y, value, font=SANS, size=8.0, color=INK, align="left", max_w=None,
             min_size=5.5, char_space=0.0):
        value = _clean(value)
        if max_w is not None:
            value, size = _fit(value, font, size, max_w, min_size)
        self.c.setFillColor(color)
        self.c.setFont(font, size)
        if align == "right":
            self.c.drawRightString(x, y, value)
        elif align == "center":
            self.c.drawCentredString(x, y, value)
        else:
            self.c.drawString(x, y, value, charSpace=char_space)
        return stringWidth(value, font, size) + char_space * len(value)

    def label(self, x, y, value, align="left", max_w=None):
        return self.text(x, y, _clean(value).upper(), SANS_B, 6.0, MUTED, align, max_w, 5.0)

    def rule(self, x1, x2, y, width=0.4, color=RULE):
        self.c.setStrokeColor(color)
        self.c.setLineWidth(width)
        self.c.line(x1, y, x2, y)

    def box(self, x, y, w, h, fill=None, stroke=None, line=0.5):
        if fill is not None:
            self.c.setFillColor(fill)
        if stroke is not None:
            self.c.setStrokeColor(stroke)
            self.c.setLineWidth(line)
        self.c.rect(x, y, w, h, stroke=1 if stroke is not None else 0, fill=1 if fill is not None else 0)

    def pill(self, x, y, value, align="left"):
        value = _clean(value).upper()
        size = 5.5
        w = stringWidth(value, SANS_B, size) + 8
        left = x - w if align == "right" else x
        self.c.setFillColor(INDIGO_TINT)
        self.c.setStrokeColor(INDIGO)
        self.c.setLineWidth(0.5)
        self.c.roundRect(left, y - 2.6, w, 8.6, 2.2, stroke=1, fill=1)
        self.c.setFillColor(INDIGO)
        self.c.setFont(SANS_B, size)
        self.c.drawString(left + 4, y, value)
        return w

    def heading(self, x, y, w, title):
        self.text(x, y, title, SANS_B, 8.5, INDIGO, max_w=w)
        self.rule(x, x + w, y - 4, 0.6, INDIGO)


# ---------------------------------------------------------------- sections

def _header(pen: _Pen, data: dict) -> float:
    plant = data.get("plant") or {}
    period = data.get("period") or {}
    pen.box(0, PAGE_H - 7, PAGE_W, 7, fill=INDIGO)

    y = PAGE_H - 34
    draw_mark(pen.c, MARGIN, y - 3, 14)
    pen.text(MARGIN + 17, y, "emvera", SANS_B, 11, INK)
    pen.text(MARGIN + 65, y, "/  CARBON PASSPORT", SANS_B, 9, INDIGO, char_space=1.3)
    name = _clean(plant.get("name") or "Unnamed plant")
    name_w = CONTENT_W - 190
    if stringWidth(name, SANS_B, 14) <= name_w:
        pen.text(MARGIN, y - 25, name, SANS_B, 20, INK, max_w=name_w, min_size=14)
    else:
        # Long legal names get two smaller lines; the second is truncated if still too long.
        lines = _wrap(name, SANS_B, 11.5, name_w)
        second = " ".join(lines[1:])
        pen.text(MARGIN, y - 15, lines[0], SANS_B, 11.5, INK, max_w=name_w)
        pen.text(MARGIN, y - 28, second, SANS_B, 11.5, INK, max_w=name_w, min_size=9)
    pen.text(MARGIN, y - 39,
             "Product carbon intensity statement for export buyers. Scope 1 and Scope 2 reported separately.",
             SANS, 7.5, MUTED, max_w=CONTENT_W - 190)

    pen.label(RIGHT, y + 1, "Passport ID", align="right")
    pen.text(RIGHT, y - 10, data.get("passport_id") or "-", MONO_B, 10, INK, "right", max_w=180, min_size=6)
    pen.label(RIGHT, y - 24, "Issued on", align="right")
    pen.text(RIGHT, y - 35, data.get("issued_on") or "-", MONO_B, 10, INK, "right", max_w=180, min_size=6)

    y -= 48
    pen.rule(MARGIN, RIGHT, y, 1.4, INDIGO)
    pen.rule(MARGIN, RIGHT, y - 2.6, 0.4, INDIGO)

    y -= 16
    start = _clean(period.get("start"))[:10] or "-"
    end = _clean(period.get("end"))[:10] or "-"
    span = "%s to %s" % (start, end)
    days, months = _f(period.get("days")), _f(period.get("months"))
    extras = []
    if days is not None:
        extras.append("%s days" % _n(days, 0))
    if months is not None:
        extras.append("%s months" % _n(months, 1))
    columns = [
        ("Location", plant.get("location") or "-", 140, SANS),
        ("Product", plant.get("product") or "-", 150, SANS),
        ("State", plant.get("state") or "-", 45, SANS),
        ("Reporting period" + (" (%s)" % ", ".join(extras) if extras else ""), span, 0, MONO),
    ]
    x = MARGIN
    for title, value, width, font in columns:
        width = width or (RIGHT - x)
        pen.label(x, y, title, max_w=width - 8)
        pen.text(x, y - 11, value, font, 9, INK, max_w=width - 8, min_size=6)
        x += width

    y -= 26
    used = pen.label(MARGIN, y, "Data source")
    pen.text(MARGIN + used + 6, y, data.get("data_source") or "-", SANS, 8, SLATE,
             max_w=CONTENT_W - used - 6, min_size=6)
    y -= 8
    pen.rule(MARGIN, RIGHT, y)
    return y


def _tiles(pen: _Pen, data: dict, top: float) -> float:
    totals = data.get("totals") or {}
    before = totals.get("before") or {}
    after = totals.get("after") or None
    height, gap = 50.0, 8.0
    width = (CONTENT_W - 2 * gap) / 3
    tonnes = _f(before.get("monthly_tonnes"))
    specs = [
        ("Carbon intensity", "tco2_per_tonne", 4, "tCO2 / tonne of product"),
        ("Energy intensity", "kwh_per_tonne", 1, "kWh / tonne of product"),
        ("Monthly emissions" + (" (%s t output)" % _n(tonnes, 1) if tonnes is not None else ""),
         "monthly_tco2", 2, "tCO2 / month"),
    ]
    for i, (title, key, places, unit) in enumerate(specs):
        x = MARGIN + i * (width + gap)
        pen.box(x, top - height, width, height, fill=white, stroke=RULE)
        pen.box(x, top - height, 2.2, height, fill=INDIGO)
        pen.label(x + 10, top - 11, title, max_w=width - 16)
        used = pen.text(x + 10, top - 30, _n(before.get(key), places), MONO_B, 17, INK)
        pen.text(x + 14 + used, top - 30, unit, SANS, 7, MUTED, max_w=width - used - 20)
        if after:
            change = _delta_pct(before.get(key), after.get(key))
            used = pen.text(x + 10, top - 43, "After simulated fix", SANS, 6.5, INDIGO)
            pen.text(x + 14 + used, top - 43,
                     "%s%s" % (_n(after.get(key), places), (" (%s)" % change) if change else ""),
                     MONO_B, 8, INDIGO, max_w=width - used - 20)
        else:
            pen.text(x + 10, top - 43, "Baseline, monthly average over the period", SANS, 6.5, MUTED,
                     max_w=width - 16)
    return top - height


def _scope_table(pen: _Pen, data: dict, top: float) -> float:
    rows = list(data.get("scope_table") or [])
    totals = data.get("totals") or {}
    before = totals.get("before") or {}
    after = totals.get("after") or None
    has_after = bool(after) or any(r.get("after_monthly_tco2") is not None for r in rows)

    y = top - 12
    pen.heading(MARGIN, y, CONTENT_W, "Emissions by scope")
    pen.text(RIGHT, y, "Monthly averages over the reporting period", SANS, 6.5, MUTED, "right")

    col_w = 70.0
    n_cols = 4 if has_after else 2
    num_left = RIGHT - n_cols * col_w
    edges = [num_left + (i + 1) * col_w - 6 for i in range(n_cols)]
    text_x = MARGIN + 58
    text_w = num_left - text_x - 8
    body_top = y - 4 - 22
    body_bottom = body_top - 22 * max(len(rows), 1) - 16
    if has_after:
        pen.box(num_left + 2 * col_w, body_bottom, 2 * col_w, y - 4 - body_bottom, fill=INDIGO_TINT)

    pen.label(edges[1], y - 13, "Baseline", align="right")
    if has_after:
        pen.c.setFillColor(INDIGO)
        pen.c.setFont(SANS_B, 6.0)
        pen.c.drawRightString(edges[3] - 0, y - 13, "AFTER SIMULATED FIX")
        pen.pill(num_left + 2 * col_w + 5, y - 13, "Model estimate")
    pen.label(MARGIN + 4, y - 21, "Scope")
    pen.label(text_x, y - 21, "Emission source and activity")
    for i in range(n_cols):
        pen.label(edges[i], y - 21, "tCO2 / month" if i % 2 == 0 else "tCO2 / tonne", align="right")
    pen.rule(MARGIN, RIGHT, body_top, 0.6, SLATE)

    row_y = body_top
    for row in rows:
        pen.text(MARGIN + 4, row_y - 10, row.get("scope") or "-", SANS_B, 9, INK, max_w=50)
        pen.text(text_x, row_y - 9.5, row.get("source") or "-", SANS_B, 8, INK, max_w=text_w, min_size=6)
        pen.text(text_x, row_y - 18, row.get("activity") or "", SANS, 6.5, MUTED, max_w=text_w, min_size=5)
        values = [(row.get("monthly_tco2"), 4), (row.get("tco2_per_tonne"), 4)]
        if has_after:
            values += [(row.get("after_monthly_tco2"), 4), (row.get("after_tco2_per_tonne"), 4)]
        for i, (value, places) in enumerate(values):
            pen.text(edges[i], row_y - 13, _n(value, places), MONO, 9, INDIGO if i >= 2 else INK, "right")
        row_y -= 22
        pen.rule(MARGIN, RIGHT, row_y)

    pen.box(MARGIN, row_y - 16, num_left - MARGIN + 2 * col_w, 16, fill=TINT)
    pen.text(MARGIN + 4, row_y - 11, "Total", SANS_B, 9, INK)
    pen.text(text_x, row_y - 11, "Scope 1 + Scope 2 (Scope 3 not assessed)", SANS, 7, SLATE, max_w=text_w)
    total_values = [before.get("monthly_tco2"), before.get("tco2_per_tonne")]
    if has_after:
        total_values += [(after or {}).get("monthly_tco2"), (after or {}).get("tco2_per_tonne")]
    for i, value in enumerate(total_values):
        pen.text(edges[i], row_y - 11, _n(value, 4), MONO_B, 9, INDIGO if i >= 2 else INK, "right")
    row_y -= 16
    pen.rule(MARGIN, RIGHT, row_y, 0.6, SLATE)
    return row_y


def _sdg_block(pen: _Pen, data: dict, x: float, top: float, w: float) -> float:
    sdg = data.get("sdg") or {}
    y = top - 12
    pen.heading(x, y, w, "SDG 9.4.1 proxy")
    pen.text(x + w, y, sdg.get("target") or "SDG 9.4", SANS_B, 6.5, MUTED, "right")
    y -= 14
    indicator = sdg.get("indicator") or "CO2 emission per unit of value added"
    for line in _wrap(indicator, SANS, 6.5, w)[:2]:
        pen.text(x, y, line, SANS, 6.5, MUTED, max_w=w)
        y -= 8
    y -= 7
    unit = "kg CO2 / lakh INR"
    unit_w = stringWidth(unit, SANS, 6.5)
    value_right = x + w - unit_w - 4
    rows = [("Baseline", sdg.get("before_kgco2_per_lakh_va"), INK)]
    if sdg.get("after_kgco2_per_lakh_va") is not None:
        rows.append(("After simulated fix", sdg.get("after_kgco2_per_lakh_va"), INDIGO))
    for title, value, color in rows:
        pen.text(x, y, title, SANS, 7.5, color)
        pen.text(value_right, y, _n(value, 1), MONO_B, 11, color, "right")
        pen.text(x + w, y, unit, SANS, 6.5, MUTED, "right")
        y -= 14
    va = _f(sdg.get("value_added_lakh_per_month"))
    pen.rule(x, x + w, y + 6)
    y -= 4
    pen.text(x, y, "Value added input (supplied by the plant)", SANS, 6.5, MUTED, max_w=w - 92)
    pen.text(x + w, y, "INR %s lakh/month" % _n(va, 2), MONO_B, 7.5, INK, "right", max_w=90)
    return y - 6


def _cbam_block(pen: _Pen, data: dict, x: float, top: float, w: float) -> float:
    cbam = data.get("cbam") or {}
    breakdown = cbam.get("actual_breakdown") or {}
    default = _f(cbam.get("default_tco2_per_t")) or 0.0
    marked = _f(cbam.get("default_with_markup_tco2_per_t")) or 0.0
    precursor = max(_f(breakdown.get("precursor_tco2_per_t")) or 0.0, 0.0)
    own_direct = max(_f(breakdown.get("own_direct_tco2_per_t")) or 0.0, 0.0)
    actual = _f(cbam.get("actual_tco2_per_t"))
    if actual is None:
        actual = precursor + own_direct

    y = top - 12
    pen.heading(x, y, w, "CBAM default value vs actual value")
    pen.pill(x + w, y, "Illustrative CBAM", align="right")

    label_w, value_w = 104.0, 62.0
    bar_x = x + label_w
    bar_w = w - label_w - value_w
    scale = bar_w / max(marked, default, actual, 1e-9)
    c = pen.c

    y -= 18
    pen.text(x, y, "Default value + %s%% mark-up" % _n(cbam.get("markup_pct"), 0), SANS, 7, INK,
             max_w=label_w - 4)
    pen.text(x, y - 7.5, "year %s" % _clean(cbam.get("year")), SANS, 6, MUTED, max_w=label_w - 4)
    pen.box(bar_x, y - 3.5, max(default, 0) * scale, 9, fill=MUTED)
    if marked > default:
        pen.box(bar_x + default * scale, y - 3.5, (marked - default) * scale, 9, fill=RULE)
    pen.text(x + w, y - 1, _n(marked, 4), MONO_B, 8.5, INK, "right")
    pen.text(x + w, y - 8.5, "tCO2 / tonne", SANS, 5.5, MUTED, "right")

    y -= 20
    pen.text(x, y, "Actual value", SANS_B, 7, INDIGO, max_w=label_w - 4)
    pen.text(x, y - 7.5, "precursor + own direct", SANS, 6, MUTED, max_w=label_w - 4)
    pen.box(bar_x, y - 3.5, precursor * scale, 9, fill=INDIGO_MID)
    pen.box(bar_x + precursor * scale, y - 3.5, max(own_direct * scale, 1.2), 9, fill=INDIGO)
    pen.text(x + w, y - 1, _n(actual, 4), MONO_B, 8.5, INDIGO, "right")
    pen.text(x + w, y - 8.5, "tCO2 / tonne", SANS, 5.5, MUTED, "right")

    y -= 19
    legend = [
        (MUTED, "default %s" % _n(default, 2)),
        (RULE, "mark-up"),
        (INDIGO_MID, "precursor %s (user input)" % _n(precursor, 2)),
        (INDIGO, "own direct, Scope 1 %s" % _n(own_direct, 4)),
    ]
    lx = x
    for color, title in legend:
        c.setFillColor(color)
        c.rect(lx, y - 0.5, 5, 5, stroke=0, fill=1)
        lx += 7
        lx += pen.text(lx, y, title, SANS, 5.8, SLATE) + 7

    y -= 11
    gap = _f(cbam.get("gap_tco2_per_t"))
    if gap is not None and gap > 0:
        line = "Gap %s tCO2/t x EUR %s x Rs %s/EUR = %s per tonne (illustrative)" % (
            _n(gap, 4), _n(cbam.get("ets_price_eur"), 0), _n(cbam.get("eur_inr"), 0),
            format_inr(cbam.get("illustrative_saving_inr_per_tonne")))
    else:
        line = "Actual value is not below the marked-up default with these inputs: no illustrative saving."
    pen.text(x, y, line, MONO_B, 7, INK, max_w=w, min_size=5.5)

    y -= 9
    note = ("Own Scope 2 (%s tCO2/t) is shown separately and is not counted here. Shipped default: EU value "
            "for India (CN 7326, Reg. (EU) 2025/2621); replace it with the value for your CN code."
            % _n(cbam.get("own_indirect_tco2_per_t"), 4))
    for line in _wrap(note, SANS, 6.2, w)[:2]:
        pen.text(x, y, line, SANS, 6.2, MUTED, max_w=w)
        y -= 7.5
    return y


def _factors(pen: _Pen, data: dict, top: float) -> float:
    factors = data.get("factors") or {}
    y = top - 12
    pen.heading(MARGIN, y, CONTENT_W, "Emission factors and sources")
    y -= 15
    for title, key in (("Grid electricity", "grid"), ("DG set diesel", "diesel")):
        factor = factors.get(key) or {}
        pen.text(MARGIN, y, title, SANS_B, 7.5, INK, max_w=76)
        value = _f(factor.get("value"))
        shown = ("%g" % value) if value is not None else "-"
        used = pen.text(MARGIN + 80, y, "%s %s" % (shown, _clean(factor.get("unit"))), MONO_B, 8, INK,
                        max_w=118, min_size=6)
        if factor.get("pill"):
            pen.pill(MARGIN + 80 + used + 5, y, factor.get("pill"))
        pen.text(MARGIN + 208, y, factor.get("source") or "-", SANS, 7, SLATE,
                 max_w=CONTENT_W - 208, min_size=5.5)
        y -= 12
    return y + 4


def _simulation_text(simulation: dict) -> str:
    params = simulation.get("params") or {}
    parts = []
    for key, template in (
        ("shift_pct", "load shift %s%%"),
        ("pf_target", "PF target %s"),
        ("dg_cut_pct", "DG cut %s%%"),
        ("waste_recovery_pct", "waste recovery %s%%"),
    ):
        value = _f(params.get(key))
        if value:
            parts.append(template % (("%.2f" % value) if key == "pf_target" else ("%g" % value)))
    text = "Sliders: " + (", ".join(parts) if parts else "no levers changed")
    if simulation.get("tariff_name"):
        text += ". Tariff: %s (illustrative preset)" % _clean(simulation.get("tariff_name"))
    return text


def _simulation(pen: _Pen, data: dict, top: float) -> float:
    simulation = data.get("simulation") or None
    if not simulation:
        return top
    height = 30.0
    box_top = top - 8
    pen.box(MARGIN, box_top - height, CONTENT_W, height, fill=INDIGO_TINT)
    pen.box(MARGIN, box_top - height, 2.2, height, fill=INDIGO)
    saving = "%s/month saved" % format_inr(simulation.get("monthly_saving_inr"))
    saving_w = pen.text(RIGHT - 8, box_top - 13, saving, MONO_B, 10.5, INDIGO, "right", max_w=190)
    pen.pill(RIGHT - 8, box_top - 24, "Model estimate", align="right")
    left_w = CONTENT_W - saving_w - 30
    used = pen.text(MARGIN + 10, box_top - 12, "Simulated fix:", SANS_B, 7.5, INDIGO)
    pen.text(MARGIN + 14 + used, box_top - 12, simulation.get("label") or "Untitled scenario", SANS_B, 7.5,
             INK, max_w=left_w - used - 4)
    pen.text(MARGIN + 10, box_top - 23, _simulation_text(simulation), SANS, 7, SLATE, max_w=left_w,
             min_size=5.5)
    return box_top - height


def _note_entries(groups, width: float, size: float):
    """Flatten note groups into drawable entries: (kind, text, item_id)."""
    entries = []
    item_id = 0
    for title, items in groups:
        if not items:
            continue
        if entries:
            entries.append(("gap", "", -1))
        entries.append(("head", title, -1))
        for item in items:
            text = _clean(item)
            if len(text) > MAX_NOTE_CHARS:
                text = text[:MAX_NOTE_CHARS].rstrip() + "..."
            for i, line in enumerate(_wrap(text, SANS, size, width - 8)):
                entries.append(("first" if i == 0 else "line", line, item_id))
            item_id += 1
    return entries, item_id


def _entry_height(kind: str, size: float) -> float:
    if kind == "gap":
        return 4.0
    if kind == "head":
        return size * 1.25 + 2.5
    return size * 1.25


def _notes_column(pen: _Pen, groups, x: float, top: float, bottom: float, width: float) -> Dict[str, float]:
    """Draw note groups in a column, shrinking and then dropping notes so nothing passes `bottom`."""
    available = top - bottom
    omitted = 0
    size = NOTE_SIZES[-1]
    entries: list = []
    for size in NOTE_SIZES:
        entries, total_items = _note_entries(groups, width, size)
        if sum(_entry_height(kind, size) for kind, _, _ in entries) <= available:
            break
    else:
        budget = available - _entry_height("line", size)
        kept, used = [], 0.0
        for entry in entries:
            used += _entry_height(entry[0], size)
            if used > budget:
                break
            kept.append(entry)
        while kept and kept[-1][0] in ("gap", "head"):
            kept.pop()
        dropped = entries[len(kept):]
        cut_ids = set(e[2] for e in dropped if e[2] >= 0)
        omitted = len(cut_ids)
        # A note cut part-way is removed entirely so no sentence is left hanging.
        kept = [e for e in kept if e[2] not in cut_ids]
        while kept and kept[-1][0] in ("gap", "head"):
            kept.pop()
        entries = kept + [("omit", "+ %d further note%s omitted for space; see the online record."
                           % (omitted, "" if omitted == 1 else "s"), -1)]

    y = top
    for kind, text, _ in entries:
        y -= _entry_height(kind, size)
        if kind == "head":
            pen.text(x, y + 2.5, text, SANS_B, size + 0.5, INDIGO, max_w=width)
        elif kind == "omit":
            pen.text(x, y, text, SANS_B, size, MUTED, max_w=width)
        elif kind in ("first", "line"):
            if kind == "first":
                pen.c.setFillColor(INDIGO)
                pen.c.rect(x + 0.5, y + size * 0.28, 2.2, 2.2, stroke=0, fill=1)
            pen.text(x + 8, y, text, SANS, size, SLATE)
    return {"bottom": y, "omitted": omitted, "size": size}


def _footer(pen: _Pen, data: dict) -> None:
    pen.rule(MARGIN, RIGHT, FOOTER_RULE_Y, 0.6, INDIGO)
    pen.text(MARGIN, FOOTER_RULE_Y - 11,
             "Model estimates on the supplied data. Not a certified or verified statement.",
             SANS_B, 7, INK)
    pen.text(MARGIN, FOOTER_RULE_Y - 21,
             "Emvera | Carbon Passport | %s" % _clean(data.get("passport_id")), SANS, 6.5, MUTED,
             max_w=CONTENT_W - 60)
    pen.text(RIGHT, FOOTER_RULE_Y - 21, "Page 1 of 1", SANS, 6.5, MUTED, "right")


def _build(data: dict, compress: bool = True) -> Tuple[bytes, Dict[str, Any]]:
    data = data or {}
    buffer = io.BytesIO()
    c = rl_canvas.Canvas(buffer, pagesize=A4, pageCompression=1 if compress else 0)
    plant_name = _clean((data.get("plant") or {}).get("name") or "plant")
    c.setTitle("Carbon Passport - %s" % plant_name)
    c.setAuthor("Emvera")
    c.setKeywords("Emvera, TonneTrace Carbon Passport, carbon intensity")
    c.setSubject("Per-tonne Scope 1 and Scope 2 carbon intensity (model estimate)")
    pen = _Pen(c)

    y = _header(pen, data)
    y = _tiles(pen, data, y - 8)
    y = _scope_table(pen, data, y - 6)

    block_top = y - 6
    sdg_w = 196.0
    sdg_bottom = _sdg_block(pen, data, MARGIN, block_top, sdg_w)
    cbam_bottom = _cbam_block(pen, data, MARGIN + sdg_w + 18, block_top, CONTENT_W - sdg_w - 18)
    y = min(sdg_bottom, cbam_bottom)

    y = _factors(pen, data, y - 2)
    y = _simulation(pen, data, y)

    notes_top = y - 12
    notes_bottom = FOOTER_RULE_Y + 8
    col_w = (CONTENT_W - 18) / 2
    left = _notes_column(pen, [
        ("Methodology", data.get("methodology") or []),
        ("Data notes", data.get("data_notes") or []),
    ], MARGIN, notes_top, notes_bottom, col_w)
    right = _notes_column(pen, [
        ("Disclaimers", data.get("disclaimers") or []),
        ("CBAM comparison notes (illustrative)", (data.get("cbam") or {}).get("notes") or []),
    ], MARGIN + col_w + 18, notes_top, notes_bottom, col_w)
    _footer(pen, data)

    c.showPage()
    c.save()
    info = {
        "pages": 1,
        "notes_top": notes_top,
        "notes_floor": notes_bottom,
        "notes_bottom": min(left["bottom"], right["bottom"]),
        "notes_omitted": int(left["omitted"] + right["omitted"]),
        "notes_font_size": min(left["size"], right["size"]),
    }
    return buffer.getvalue(), info


def render_passport_pdf(data: dict, compress: bool = True) -> bytes:
    """Render the Carbon Passport (PassportData dict) as a one-page A4 PDF."""
    return _build(data, compress=compress)[0]
