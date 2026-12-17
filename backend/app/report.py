"""Consumption report renderer; uses computed baseline/bill facts, never an LLM."""
from io import BytesIO
import unicodedata
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import config, tariff
from .brand import draw_mark

INK = colors.HexColor("#1c1c1a")
MUTED = colors.HexColor("#575750")
ACCENT = colors.HexColor("#db490c")
PALE = colors.HexColor("#f3f3ef")
WIDTH = A4[0] - 88


def _text(value, limit=320):
    """Bound untrusted labels and make built-in PDF fonts predictable."""
    text = str(value or "").replace("\u20b9", "Rs ").replace("\u2014", "-").replace("\u2013", "-")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "replace").decode("ascii")
    return text if len(text) <= limit else text[:limit - 3] + "..."


def _p(text, size=9, bold=False, color=INK):
    return Paragraph(escape(_text(text)), ParagraphStyle(
        "report", fontName="Helvetica-Bold" if bold else "Helvetica", fontSize=size,
        leading=size * 1.4, textColor=color, spaceAfter=6, splitLongWords=True))


def _table(rows, widths=None):
    cells = [[_p(cell, bold=(i == 0)) for cell in row] for i, row in enumerate(rows)]
    table = Table(cells, colWidths=widths or [WIDTH * .68, WIDTH * .32], hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PALE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), .5, colors.HexColor("#cbd5e1")),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    return table


def _chart(daily):
    """Actual grid kWh by day; last 31 days only, with an explicit range label."""
    drawing = Drawing(WIDTH, 185)
    left, bottom, height = 48, 30, 132
    width = WIDTH - left - 8
    peak = max(float(row["actual"]) for row in daily) or 1.0
    for fraction in (0, .5, 1):
        y = bottom + height * fraction
        drawing.add(Line(left, y, WIDTH, y, strokeColor=colors.HexColor("#e2e8f0")))
        drawing.add(String(left - 6, y - 3, "{:,.0f}".format(peak * fraction),
                           textAnchor="end", fontSize=8, fillColor=MUTED))
    step = width / len(daily)
    for i, row in enumerate(daily):
        drawing.add(Rect(left + i * step + step * .14, bottom, step * .72,
                         height * float(row["actual"]) / peak, fillColor=ACCENT, strokeColor=None))
        if i in (0, len(daily) // 2, len(daily) - 1):
            drawing.add(String(left + (i + .5) * step, bottom - 16, row["d"][5:],
                               textAnchor="middle", fontSize=8, fillColor=MUTED))
    drawing.add(String(0, 174, "kWh", fontSize=8, fillColor=MUTED))
    return drawing


def render_consumption_pdf(data: dict, compress: bool = True) -> bytes:
    """Return a one-page baseline or two-page analysed report as vector PDF."""
    output = BytesIO()
    document = SimpleDocTemplate(
        output, pagesize=A4, rightMargin=44, leftMargin=44, topMargin=36, bottomMargin=42,
        title="Emvera Consumption Report", author="Emvera",
        keywords="Emvera, TonneTrace, electricity consumption", pageCompression=int(compress))
    baseline, bill = data["baseline"], data["bill"]
    monthly, plant, period = baseline["monthly"], data["plant"], data["period"]
    daily = data.get("daily") or []
    story = [
        Spacer(1, 22),
        _p("Consumption report", 24, True),
        _p(plant["name"], 12, True),
        _p("%s | Tariff state: %s" % (plant.get("location", ""), data["state"]), color=MUTED),
        _p("Period: %s to %s | %g days | %s-minute readings" %
           (period["start"], period["end"], period["days"], data["interval_minutes"]), color=MUTED),
        Spacer(1, 6),
        _table([
            ["Monthly overview", "Value"],
            ["Grid electricity", "{:,.1f} kWh/month".format(monthly["kwh"])],
            ["Production", "{:,.3f} tonnes/month".format(monthly["tonnes"])],
            ["Energy intensity (grid + DG equivalent)", "{:,.4f} kWh/tonne".format(baseline["kwh_per_tonne"])],
            ["Monthly bill (grid + diesel)", tariff.format_inr(bill["monthly_cost_inr"])],
            ["Carbon intensity (Scope 1 + 2)", "{:.4f} tCO2/tonne".format(baseline["tco2_per_tonne"])],
        ]),
        Spacer(1, 12),
        _table([
            ["Monthly cost breakdown", "INR/month"],
            ["Energy", tariff.format_inr(bill["cost_breakdown"]["energy_inr"])],
            ["Time-of-day adjustment", tariff.format_inr(bill["cost_breakdown"]["tod_adjustment_inr"])],
            ["Power factor / extra kVAh", tariff.format_inr(bill["cost_breakdown"]["pf_or_kvah_inr"])],
            ["Demand", tariff.format_inr(bill["cost_breakdown"]["demand_inr"])],
            ["Diesel", tariff.format_inr(bill["cost_breakdown"]["diesel_inr"])],
        ]),
        _p("%s | %s billing. Charges are modelled, not a utility invoice." %
           (data["tariff"]["name"], data["tariff"]["billing_basis"]), 8, color=MUTED),
        Spacer(1, 6),
        _table([
            ["Emissions boundary", "tCO2/month", "tCO2/tonne"],
            ["Scope 1 - diesel combustion", "%.4f" % monthly["scope1_tco2"],
             "%.4f" % baseline["scope1_tco2_per_tonne"]],
            ["Scope 2 - purchased grid power", "%.4f" % monthly["scope2_tco2"],
             "%.4f" % baseline["scope2_tco2_per_tonne"]],
            ["Total (Scope 1 + 2 only)", "%.4f" % monthly["total_tco2"], "%.4f" % baseline["tco2_per_tonne"]],
        ], [WIDTH * .5, WIDTH * .25, WIDTH * .25]),
        Spacer(1, 9),
        _p("Basis and limitations", 10, True),
        _p("Monthly figures normalise the supplied period to %.4f days; not a calendar-month forecast. "
           "Energy intensity includes DG output at %.1f kWh/litre; grid kWh excludes that equivalent."
           % (config.DAYS_PER_MONTH, config.DG_KWH_PER_LITRE), 8, color=MUTED),
        _p("Grid factor: %.3f tCO2/MWh - %s. Diesel: %.2f kg CO2/litre - IPCC 2006 defaults. "
           "Scope 3 and upstream materials excluded; not a certified or verified statement."
           % (config.GRID_EF_TCO2_PER_MWH, config.GRID_EF_SOURCE, config.DIESEL_EF_KGCO2_PER_L),
           8, color=MUTED),
    ]
    if daily:
        recent = daily[-31:]
        story += [
            PageBreak(), Spacer(1, 22),
            _p("Daily grid consumption", 22, True),
            _p("%s to %s | Showing %d of %d days; period totals, not monthly-normalised." %
               (recent[0]["d"], recent[-1]["d"], len(recent), len(daily)), color=MUTED),
            _chart(recent), Spacer(1, 10),
            _p("Daily detail - latest 7 days", 11, True),
            _table([["Date", "Actual kWh", "Expected kWh"]] + [
                [row["d"], "{:,.1f}".format(row["actual"]), "{:,.1f}".format(row["expected"])]
                for row in recent[-7:]
            ], [WIDTH * .4, WIDTH * .3, WIDTH * .3]),
            Spacer(1, 12),
            _p("Expected consumption is the saved analysis model output, not a meter reading or "
               "a guaranteed efficient baseline. Chart bars show actual uploaded grid electricity.", 9, color=MUTED),
        ]
    else:
        story.append(_p("Baseline report - daily model comparison is available after analysis.", 8, color=MUTED))
    # Source caveats are kept visible even on the baseline path.
    for note in data.get("data_notes", []):
        story.append(_p(note, 8, color=MUTED))

    def page_branding(canvas, doc):
        canvas.saveState()
        draw_mark(canvas, 49, A4[1] - 51, 17)
        canvas.setFont("Helvetica-Bold", 14)
        canvas.setFillColor(INK)
        canvas.drawString(70, A4[1] - 48, "emvera")
        canvas.setLineWidth(.6)
        canvas.setStrokeColor(colors.HexColor("#deded8"))
        canvas.line(44, 32, A4[0] - 44, 32)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(44, 20, "Emvera | Model estimate - not certified")
        canvas.drawRightString(A4[0] - 44, 20, "Page %d" % doc.page)
        canvas.restoreState()

    document.build(story, onFirstPage=page_branding, onLaterPages=page_branding)
    return output.getvalue()
