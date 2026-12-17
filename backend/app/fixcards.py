"""Fix cards: deterministic bilingual templates.

This module only formats numbers that the simulator, tariff module and ML
module have already produced. It must not compute energy, tariff or carbon
figures itself.
"""
import math
from datetime import datetime
from typing import Any, List, Optional

from app import config

SOURCE_PILL = "Model estimate"
ADEETIE_LABEL = "Potentially ADEETIE-eligible (BEE interest subvention)"
NO_CAPEX_LABEL = "No-capex operational fix"


def format_indian_number(value: Any) -> str:
    """Whole number with Indian digit grouping: 12345678 -> '1,23,45,678'."""
    try:
        n = int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        n = 0
    sign = "-" if n < 0 else ""
    digits = str(abs(n))
    if len(digits) <= 3:
        return sign + digits
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return sign + ",".join(groups + [tail])


def format_inr(value: Any) -> str:
    """'Rs 1,24,500' (ASCII on purpose: the PDF fonts have no rupee glyph)."""
    text = format_indian_number(value)
    if text.startswith("-"):
        return "-Rs " + text[1:]
    return "Rs " + text


def _num(value: Any) -> Optional[float]:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def _trim(value: float, places: int = 1) -> str:
    text = ("%." + str(places) + "f") % value
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _setting(ctx: dict, key: str) -> Optional[float]:
    for source in ("card_settings", "params"):
        value = _num((ctx.get(source) or {}).get(key))
        if value is not None and value > 0:
            return value
    return None


def _hour_label(hour: int, compact: bool = False) -> str:
    hour = int(hour) % 24
    suffix = "am" if hour < 12 else "pm"
    h12 = hour % 12 or 12
    return ("%d%s" if compact else "%d %s") % (h12, suffix)


def _carbon_sentences(tco2: float) -> tuple:
    if tco2 > 0.0005:
        amount = _trim(tco2, 2)
        return (
            " Also cuts about %s tCO2/month." % amount,
            " Saath mein lagbhag %s tCO2/month carbon bhi kam hoga." % amount,
        )
    if tco2 < -0.0005:
        amount = _trim(-tco2, 2)
        return (
            " Note: emissions rise slightly, by about %s tCO2/month." % amount,
            " Dhyan rahe: carbon thoda badhega, lagbhag %s tCO2/month." % amount,
        )
    return (
        " Carbon stays about the same; this is a rupee fix.",
        " Carbon lagbhag same rahega; yeh seedha paise ki bachat hai.",
    )


def _solar_discount(tariff: dict) -> Optional[float]:
    for zone in tariff.get("tod") or []:
        if zone.get("zone") == "solar":
            adj = _num(zone.get("adj_pct"))
            if adj is not None and adj < 0:
                return -adj
    return None


def _card(card_id, title_en, title_hi, body_en, body_hi, saving, tco2, effort, equipment):
    return {
        "id": card_id,
        "title_en": title_en,
        "title_hi": title_hi,
        "body_en": body_en,
        "body_hi": body_hi,
        "monthly_saving_inr": int(round(saving)),
        "monthly_tco2_saving": round(tco2, 4),
        "effort": effort,
        "adeetie_eligible": bool(equipment),
        "adeetie_label": ADEETIE_LABEL if equipment else NO_CAPEX_LABEL,
        "source_pill": SOURCE_PILL,
    }


def _load_shift(ctx, saving, tco2):
    pct = _setting(ctx, "shift_pct")
    start, end = config.SOLAR_WINDOW_HOURS
    win_en = "%s-%s" % (_hour_label(start), _hour_label(end))
    win_hi = "%s-%s" % (_hour_label(start, True), _hour_label(end, True))
    share_en = ("%s%% of" % _trim(pct)) if pct else "more"
    share_hi = ("ka %s%% hissa" % _trim(pct)) if pct else "zyada se zyada"
    rupees = format_inr(saving)
    discount = _solar_discount(ctx.get("tariff") or {})
    rate_en = (
        "when the time-of-day rate is %s%% cheaper" % _trim(discount)
        if discount else "when the time-of-day rate is lowest"
    )
    rate_hi = (
        "jab ToD rate %s%% sasta hota hai" % _trim(discount)
        if discount else "jab ToD rate sabse sasta hota hai"
    )
    co2_en, co2_hi = _carbon_sentences(tco2)
    title_en = "Move %s Maximum-load work into the %s solar window" % (share_en, win_en)
    title_hi = "Maximum-load kaam %s %s solar window mein le jao - %s/month bachega" % (
        share_hi, win_hi, rupees)
    body_en = (
        "Run heavy batches (furnace, annealing, forging press) between %s and %s, %s. "
        "Same units and same output, lower bill: about %s/month saved. "
        "The estimate already re-checks your peak kVA demand charge.%s"
        % (_hour_label(start), _hour_label(end), rate_en, rupees, co2_en)
    )
    body_hi = (
        "Furnace, annealing ya forging press jaise heavy batch %s se %s ke beech chalao, %s. "
        "Units aur production wahi rahega, bill kam aayega: lagbhag %s/month bachega. "
        "Peak kVA demand charge is estimate mein pehle se gina hua hai.%s"
        % (_hour_label(start, True), _hour_label(end, True), rate_hi, rupees, co2_hi)
    )
    return _card("load_shift", title_en, title_hi, body_en, body_hi, saving, tco2, "No capex", False)


def _pf_correction(ctx, saving, tco2):
    target = _setting(ctx, "pf_target")
    tariff = ctx.get("tariff") or {}
    current = _num((ctx.get("before") or {}).get("avg_power_factor"))
    rupees = format_inr(saving)
    target_txt = ("%.2f" % target) if target else "the target level"
    target_txt_hi = ("%.2f" % target) if target else "target level"
    now_en = ("Your average power factor is %.2f. " % current) if current else ""
    now_hi = ("Aapka average power factor abhi %.2f hai. " % current) if current else ""
    co2_en, co2_hi = _carbon_sentences(tco2)

    if str(tariff.get("billing_basis", "")).lower() == "kvah":
        why_en = (
            "Your tariff bills on kVAh, so every bit of reactive power shows up as extra billed units. "
        )
        why_hi = (
            "Aapka bill kVAh par banta hai, isliye kharab power factor seedha billed units badhata hai. "
        )
    else:
        pf = tariff.get("pf") or {}
        below = _num(pf.get("penalty_below"))
        per_point = _num(pf.get("penalty_pct_per_point"))
        above = _num(pf.get("incentive_above"))
        if below:
            rate_en = (" (%s%% of energy charges per 0.01)" % _trim(per_point)) if per_point else ""
            rate_hi = (" (har 0.01 par energy charge ka %s%%)" % _trim(per_point)) if per_point else ""
            why_en = "Your tariff bills on kWh and adds a PF penalty below %.2f%s. " % (below, rate_en)
            why_hi = "Aapka bill kWh par banta hai aur %.2f se neeche PF penalty lagti hai%s. " % (
                below, rate_hi)
        else:
            why_en = "Your tariff bills on kWh with a power factor penalty/incentive clause. "
            why_hi = "Aapka bill kWh par banta hai aur usme PF penalty/incentive ka clause hai. "
        if above:
            why_en += "It also gives a rebate above %.2f. " % above
            why_hi += "%.2f se upar rebate bhi milta hai. " % above

    title_en = "Add a capacitor bank / APFC panel to hold power factor at %s" % target_txt
    title_hi = "Capacitor bank ya APFC panel lagao, power factor %s par rakho - %s/month bachega" % (
        target_txt_hi, rupees)
    body_en = (
        "%s%sAn automatic power factor correction (APFC) panel holding %s saves about %s/month. "
        "Get the kVAr sizing done from your load data before buying.%s"
        % (now_en, why_en, target_txt, rupees, co2_en)
    )
    body_hi = (
        "%s%sAPFC panel se power factor %s par rakhoge to lagbhag %s/month bachega. "
        "Kharidne se pehle load data se kVAr sizing zaroor karwao.%s"
        % (now_hi, why_hi, target_txt_hi, rupees, co2_hi)
    )
    return _card("pf_correction", title_en, title_hi, body_en, body_hi, saving, tco2, "Low capex", True)


def _dg_cut(ctx, saving, tco2):
    pct = _setting(ctx, "dg_cut_pct")
    rupees = format_inr(saving)
    cut_en = ("by %s%%" % _trim(pct)) if pct else "as far as possible"
    cut_hi = ("%s%% kam karo" % _trim(pct)) if pct else "jitna ho sake kam karo"
    co2_en, co2_hi = _carbon_sentences(tco2)
    title_en = "Cut DG set runtime %s and run that load on grid power" % cut_en
    title_hi = "DG set ka runtime %s, woh load grid par chalao - %s/month bachega" % (cut_hi, rupees)
    body_en = (
        "Diesel units cost more than grid units. Plan heavy jobs around scheduled outages, "
        "stop precautionary DG running and fix changeover delays. "
        "Net of the extra grid units, this saves about %s/month.%s" % (rupees, co2_en)
    )
    body_hi = (
        "Diesel ki unit grid ki unit se mehngi padti hai. Heavy kaam scheduled power cut ke hisaab se "
        "plan karo, bina zaroorat DG mat chalao aur changeover delay theek karo. "
        "Extra grid units ka kharcha ghata kar bhi lagbhag %s/month bachega.%s" % (rupees, co2_hi)
    )
    return _card("dg_cut", title_en, title_hi, body_en, body_hi, saving, tco2, "No capex", False)


_PARTS_OF_DAY = (
    (5, 12, "morning", "subah"),
    (12, 17, "afternoon", "dopahar"),
    (17, 21, "evening", "shaam"),
)


def _window_when(window: dict) -> Optional[tuple]:
    try:
        start = datetime.fromisoformat(str(window.get("start")))
    except (TypeError, ValueError):
        return None
    part_en, part_hi = "night", "raat"
    for lo, hi, en, hindi in _PARTS_OF_DAY:
        if lo <= start.hour < hi:
            part_en, part_hi = en, hindi
            break
    day = start.strftime("%A")
    stamp = "%d %s, %s" % (start.day, start.strftime("%b"), _hour_label(start.hour))
    return ("%s %s" % (day, part_en), "%s %s" % (day, part_hi), stamp)


def _waste_window(ctx, saving, tco2):
    pct = _setting(ctx, "waste_recovery_pct")
    rupees = format_inr(saving)
    window = ctx.get("top_window") or None
    when = _window_when(window) if window else None
    share_en = ("%s%% of" % _trim(pct)) if pct else "part of"
    share_hi = ("ka %s%%" % _trim(pct)) if pct else "ka kuch hissa"
    co2_en, co2_hi = _carbon_sentences(tco2)
    checks_en = "Check compressors, furnace blowers, pumps and lighting left running."
    checks_hi = "Compressor, furnace blower, pump aur lighting check karo ki chalu to nahi reh gaye."

    if window and when:
        idle = str(window.get("load_type", "")).lower() == "light"
        kind_en = "idle load" if idle else "excess load"
        kind_hi = "idle load" if idle else "extra load"
        title_en = "Switch off the %s %s" % (when[0], kind_en)
        title_hi = "%s ka %s band karo - %s/month bachega" % (when[1], kind_hi, rupees)
        facts_en = "The biggest flagged window (%s" % when[2]
        facts_hi = "Sabse bada flagged window (%s" % when[2]
        hours = _num(window.get("duration_hours"))
        if hours:
            facts_en += ", %s h" % _trim(hours)
            facts_hi += ", %s ghante" % _trim(hours)
        facts_en += ")"
        facts_hi += ")"
        excess = _num(window.get("excess_kwh"))
        excess_inr = _num(window.get("excess_inr"))
        if excess and excess > 0:
            facts_en += " used %s kWh more than the model expected" % format_indian_number(excess)
            facts_hi += " mein model ke andaze se %s kWh zyada laga" % format_indian_number(excess)
            if excess_inr and excess_inr > 0:
                facts_en += " (about %s)" % format_inr(excess_inr)
                facts_hi += " (lagbhag %s)" % format_inr(excess_inr)
        else:
            facts_en += " used more energy than the model expected"
            facts_hi += " mein model ke andaze se zyada bijli lagi"
        facts_en += ". "
        facts_hi += ". "
    else:
        title_en = "Switch off idle load in the flagged waste windows"
        title_hi = "Flagged waste windows mein idle load band karo - %s/month bachega" % rupees
        facts_en = "The model flagged periods where the plant used more energy than expected for the work done. "
        facts_hi = "Model ne aise time pakde hain jab kaam ke hisaab se bijli zyada lagi. "

    body_en = "%s%s Recovering %s the flagged waste across all windows saves about %s/month.%s" % (
        facts_en, checks_en, share_en, rupees, co2_en)
    body_hi = "%s%s Saare flagged waste %s bacha loge to lagbhag %s/month bachega.%s" % (
        facts_hi, checks_hi, share_hi, rupees, co2_hi)
    return _card("waste_window", title_en, title_hi, body_en, body_hi, saving, tco2, "No capex", False)


_BUILDERS = (
    ("load_shift", _load_shift),
    ("pf_correction", _pf_correction),
    ("dg_cut", _dg_cut),
    ("waste_recovery", _waste_window),
)


def build_fix_cards(ctx: dict) -> List[dict]:
    """Return FixCard dicts, highest monthly rupee saving first, skipping levers with no saving."""
    savings = (ctx or {}).get("lever_savings") or {}
    cards = []
    for key, builder in _BUILDERS:
        saving = _num(savings.get(key + "_inr"))
        if saving is None or round(saving) <= 0:
            continue
        tco2 = _num(savings.get(key + "_tco2")) or 0.0
        cards.append(builder(ctx, saving, tco2))
    cards.sort(key=lambda card: card["monthly_saving_inr"], reverse=True)
    return cards
