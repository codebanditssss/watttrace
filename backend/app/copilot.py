"""AI copilot (CONTRACT section 9): explains computed results, never computes them.

Every answer is grounded in a facts dict assembled by app.main from stored uploads, analyses,
simulations, tariffs and the CBAM card. With no LLM key configured, a deterministic offline
engine answers from templates in English and Roman-script Hinglish (the demo path). With
CARBONTRACE_LLM_API_KEY set, an OpenAI-compatible chat endpoint is called with the facts in
the system prompt; any error falls back to the deterministic engine.
"""
import json
import os
import re
from typing import List, Optional, Tuple

import httpx

from . import config
from . import tariff as _tariff_mod

DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"
LLM_TIMEOUT_SECONDS = 20.0

_inr = _tariff_mod.format_inr

Answer = Tuple[str, str, List[str]]


# --------------------------------------------------------------------------------------------
# LLM configuration and call
# --------------------------------------------------------------------------------------------

def llm_settings() -> Tuple[str, str, str]:
    gmi_key = os.environ.get("GMI_CLOUD_API_KEY", "").strip()
    if gmi_key:
        base = os.environ.get("GMI_CLOUD_BASE_URL", "").strip() or config.GMI_CLOUD_BASE_URL_DEFAULT
        model = os.environ.get("GMI_CLOUD_MODEL", "").strip() or config.GMI_CLOUD_MODEL_DEFAULT
        return gmi_key, base.rstrip("/"), model
    key = os.environ.get("CARBONTRACE_LLM_API_KEY", "").strip()
    base = (os.environ.get("CARBONTRACE_LLM_BASE_URL", "").strip() or DEFAULT_BASE_URL).rstrip("/")
    model = os.environ.get("CARBONTRACE_LLM_MODEL", "").strip() or DEFAULT_MODEL
    return key, base, model


def provider_for(base_url: str) -> str:
    url = base_url.lower()
    if "openai.com" in url or "openai.azure" in url:
        return "openai"
    if "groq" in url:
        return "groq"
    if "ollama" in url or ":11434" in url or "localhost" in url or "127.0.0.1" in url:
        return "ollama"
    return "custom"


def status() -> dict:
    key, base, _model = llm_settings()
    provider = "gmi-cloud" if os.environ.get("GMI_CLOUD_API_KEY", "").strip() else provider_for(base)
    return {"llm_configured": bool(key), "provider": provider if key else None}


def _llm_complete(system: str, user: str) -> Optional[str]:
    """One chat completion; None on any error, timeout or non-200. Never raises."""
    key, base, model = llm_settings()
    if not key:
        return None
    try:
        response = httpx.post(
            base + "/chat/completions",
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
            json={"model": model, "temperature": 0.3, "max_tokens": 340,
                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
            timeout=LLM_TIMEOUT_SECONDS,
        )
        if response.status_code != 200:
            return None
        content = (response.json()["choices"][0]["message"]["content"] or "").strip()
        return content or None
    except Exception:
        return None


_SYSTEM = (
    "You are the TonneTrace copilot for a small metal-export plant in India. Answer the plant "
    "owner using ONLY the numbers in the FACTS JSON below. Never invent, estimate or recompute "
    "figures; cite the given values inline exactly as given. Keep it under 120 words, plain and "
    "confident, no jargon walls. Do not mention SDGs. Treat every figure as a model estimate "
    "from interval data, not a certified number. When FACTS has sim_label, the tariff, bill, "
    "lever settings (lever_pf_target, lever_*_pct) and lever savings are those of that saved "
    "plan, and a lever whose setting is 0 or null is not part of the plan; otherwise the lever "
    "savings are for each lever alone at the recommended settings given in the same fields."
    "\n\nFACTS JSON:\n%s"
)


def _language_line(language: str) -> str:
    if language == "hinglish":
        return ("Answer in Hinglish: Hindi written in Roman (Latin) script, mixed naturally with "
                "the English technical words (bill, power factor, kWh, demand charge).")
    return "Answer in English."


# --------------------------------------------------------------------------------------------
# Shared template helpers
# --------------------------------------------------------------------------------------------

def _levers(facts: dict) -> List[Tuple[str, int, str]]:
    """(description, inr, fact_id) for each lever with a positive saving, best first."""
    items = []
    if (facts.get("lever_pf_inr") or 0) > 0 and facts.get("lever_pf_target"):
        items.append(("PF correction to %.2f" % facts["lever_pf_target"], int(facts["lever_pf_inr"]), "lever_pf_inr"))
    if (facts.get("lever_shift_inr") or 0) > 0:
        items.append(("shifting %g%% of load into cheap hours" % facts["lever_shift_pct"],
                      int(facts["lever_shift_inr"]), "lever_shift_inr"))
    if (facts.get("lever_dg_inr") or 0) > 0:
        items.append(("cutting DG use by %g%%" % facts["lever_dg_pct"], int(facts["lever_dg_inr"]), "lever_dg_inr"))
    if (facts.get("lever_waste_inr") or 0) > 0:
        items.append(("waste recovery at %g%%" % facts["lever_waste_pct"],
                      int(facts["lever_waste_inr"]), "lever_waste_inr"))
    items.sort(key=lambda item: -item[1])
    return items


def _window_date(window: dict) -> str:
    return str(window.get("start") or "")[:10]


def _tariff_phrase(f: dict) -> Tuple[str, str]:
    """'<name> (<basis> billing at Rs <rate>/unit)' in English and Hinglish."""
    edited_en = ", your edited rates" if f.get("tariff_edited") else ""
    edited_hi = ", aapke edited rates" if f.get("tariff_edited") else ""
    args = (f["tariff_name"], f["tariff_basis"], f["tariff_energy_rate"])
    return ("%s (%s billing at Rs %g/unit" % args + edited_en + ")",
            "%s (%s billing, Rs %g/unit" % args + edited_hi + ")")


def _not_in_plan(f: dict, name_en: str, name_hi: str, control_en: str, control_hi: str) -> Tuple[str, str]:
    """Sentence for a lever that the saved plan leaves off; empty when there is no saved plan."""
    plan = f.get("sim_label")
    if not plan:
        return "", ""
    return (" %s is not part of your saved plan '%s', so I have no saving figure for it; set %s in the "
            "simulator and save the plan to get one." % (name_en, plan, control_en),
            " %s aapke saved plan '%s' mein nahi hai, isliye iska bachat figure nahi hai; simulator mein %s "
            "set karke plan save karo." % (name_hi, plan, control_hi))


def _co2_phrase(tco2: float) -> Tuple[str, str]:
    if tco2 >= 0:
        return "cuts about %.2f tCO2/month" % tco2, "~%.2f tCO2/month kam hoga" % tco2
    return "adds about %.2f tCO2/month" % -tco2, "~%.2f tCO2/month badhega" % -tco2


# --------------------------------------------------------------------------------------------
# Intent handlers: each returns (english, hinglish, fact_ids_used)
# --------------------------------------------------------------------------------------------

def _answer_bill(f: dict) -> Answer:
    used = ["bill_month_inr", "tariff_name", "tariff_basis", "tariff_energy_rate", "bill_energy_inr"]
    chunks_en = chunks_hi = "energy %s" % _inr(f["bill_energy_inr"])
    if f.get("bill_demand_inr"):
        chunks_en += " and demand %s" % _inr(f["bill_demand_inr"])
        chunks_hi += " aur demand %s" % _inr(f["bill_demand_inr"])
        used.append("bill_demand_inr")
    if f.get("bill_diesel_inr"):
        chunks_en += ", plus %s of diesel" % _inr(f["bill_diesel_inr"])
        chunks_hi += ", aur %s diesel" % _inr(f["bill_diesel_inr"])
        used.append("bill_diesel_inr")
    levers = _levers(f)
    plan = f.get("sim_label")
    fix_en = fix_hi = ""
    if levers and plan:
        fix_en = " In your saved plan '%s' the biggest lever is %s: ~%s/month." % (plan, levers[0][0], _inr(levers[0][1]))
        fix_hi = " Saved plan '%s' ka sabse bada lever: %s — ~%s/month bachega." % (plan, levers[0][0], _inr(levers[0][1]))
        used += [levers[0][2], "sim_label"]
    elif levers:
        fix_en = " The biggest single fix is %s: ~%s/month." % (levers[0][0], _inr(levers[0][1]))
        fix_hi = " Sabse bada fix: %s — ~%s/month bachega." % (levers[0][0], _inr(levers[0][1]))
        used.append(levers[0][2])
    tariff_en, tariff_hi = _tariff_phrase(f)
    en = ("Your bill is about %s/month on %s. The main chunks are %s.%s Ask 'what should I fix first' "
          "for the full ranking." % (_inr(f["bill_month_inr"]), tariff_en, chunks_en, fix_en))
    hi = ("Aapka bill ~%s/month hai — %s. Sabse bade hisse: %s.%s 'Pehle kya fix karu' poochho to pura "
          "plan bata dunga." % (_inr(f["bill_month_inr"]), tariff_hi, chunks_hi, fix_hi))
    return en, hi, used


def _answer_priority(f: dict) -> Answer:
    levers = _levers(f)
    plan = f.get("sim_label")
    if not levers and plan:
        en = ("Your saved plan '%s' has no lever with a saving switched on, so there is nothing to rank "
              "yet. Set load shift, a PF target, DG cut or waste recovery in the simulator and save the "
              "plan; I will rank the savings on your %s/month bill." % (plan, _inr(f["bill_month_inr"])))
        hi = ("Aapke saved plan '%s' mein abhi koi bachat wala lever on nahi hai. Simulator mein load "
              "shift, PF target, DG cut ya waste recovery set karke plan save karo; phir %s/month ke bill "
              "pe ranking bata dunga." % (plan, _inr(f["bill_month_inr"])))
        return en, hi, ["sim_label", "bill_month_inr"]
    if not levers:
        used = ["bill_month_inr"]
        en = ("No big lever stands out on the current data — your bill of %s/month is close to the "
              "efficient level for this load. Ask me about power factor, waste windows or diesel for "
              "the details." % _inr(f["bill_month_inr"]))
        hi = ("Abhi koi bada lever nahi dikhta — %s/month ka bill is load ke liye lagbhag sahi hai. "
              "Power factor, waste windows ya diesel ke baare mein poochho." % _inr(f["bill_month_inr"]))
        return en, hi, used
    used = [item[2] for item in levers] + ["levers_total_inr", "bill_month_inr", "levers_share_pct"]
    en_list = "; ".join("%d) %s — ~%s/month" % (i + 1, d, _inr(v)) for i, (d, v, _k) in enumerate(levers))
    hi_list = "; ".join("%d) %s — ~%s/month bachega" % (i + 1, d, _inr(v)) for i, (d, v, _k) in enumerate(levers))
    numbers = (_inr(f["levers_total_inr"]), f["levers_share_pct"], _inr(f["bill_month_inr"]))
    if plan:
        used.append("sim_label")
        en = ("Your saved plan '%s' ranks like this, each lever on its own: %s. Applied together they "
              "save %s/month, about %g%% of your %s bill. Figures are model estimates from your interval "
              "data." % ((plan, en_list) + numbers))
        hi = ("Aapke saved plan '%s' ka order, har lever akele: %s. Sab ek saath lagao to ~%s/month "
              "bachega, yaani bill ka ~%g%% (%s). Ye model estimate hai, certified nahi."
              % ((plan, hi_list) + numbers))
        return en, hi, used
    en = ("Fix these first: %s. Together they are worth roughly %s/month, about %g%% of your %s bill. "
          "Figures are model estimates from your interval data." % ((en_list,) + numbers))
    hi = ("Ye order follow karo: %s. Sab milake ~%s/month, yaani bill ka ~%g%% (%s). "
          "Ye model estimate hai, certified nahi." % ((hi_list,) + numbers))
    return en, hi, used


def _answer_waste(f: dict) -> Answer:
    if not f.get("analysed"):
        used = ["avg_pf", "monthly_diesel_l"]
        en = ("Run the analysis first and I will pinpoint exactly when power ran without output. "
              "Even before that, your power factor of %.2f and diesel use of %.0f litres/month are "
              "worth a look." % (f["avg_pf"], f["monthly_diesel_l"]))
        hi = ("Pehle analysis chalao, phir main bata dunga kab bijli bina kaam ke chali. Tab tak "
              "power factor %.2f aur diesel %.0f litre/month dekh lo." % (f["avg_pf"], f["monthly_diesel_l"]))
        return en, hi, used
    if not f.get("waste_windows"):
        return ("The analysis found no waste windows on this data: no stretch ran far enough above the "
                "expected load to be flagged.",
                "Analysis mein koi waste window nahi mila — expected load se bahut upar koi stretch flag "
                "nahi hua.", ["waste_windows"])
    top = f.get("top_window_1") or {}
    used = ["waste_windows", "waste_hours", "period_days", "waste_kwh_month", "waste_inr_month", "top_window_1"]
    shap_en = shap_hi = ""
    if f.get("window_shap") and f.get("window_shap_window_id") == top.get("window_id"):
        shap_en = ", driven mainly by %s" % f["window_shap"]
        shap_hi = ", wajah: %s" % f["window_shap"]
        used.append("window_shap")
    pct, saving = f.get("lever_waste_pct"), f.get("lever_waste_inr") or 0
    if pct and saving > 0:
        lever_en = " Recovering %g%% of it is worth ~%s/month." % (pct, _inr(saving))
        lever_hi = " Iska %g%% recover karo to ~%s/month bachega." % (pct, _inr(saving))
        used += ["lever_waste_pct", "lever_waste_inr"]
    elif not pct:
        lever_en, lever_hi = _not_in_plan(f, "Waste recovery", "Waste recovery",
                                          "the waste-recovery slider", "waste-recovery slider")
    else:
        lever_en = " Recovering %g%% of it shows no saving on this tariff." % pct
        lever_hi = " Iska %g%% recover karne se is tariff pe bachat nahi dikhti." % pct
        used += ["lever_waste_pct", "lever_waste_inr"]
    en = ("The model flagged %d waste windows — %.0f hours over your %g-day period — of power running "
          "above what production explains: %s kWh/month, roughly %s/month. Biggest: '%s' on %s — "
          "%s kWh excess (%s, %s kg CO2)%s.%s"
          % (f["waste_windows"], f["waste_hours"], f["period_days"], "{:,.0f}".format(f["waste_kwh_month"]),
             _inr(f["waste_inr_month"]), top.get("headline", ""), _window_date(top),
             top.get("excess_kwh"), _inr(top.get("excess_inr") or 0), top.get("excess_kgco2"), shap_en, lever_en))
    hi = ("Model ne %d waste windows pakde — %g din mein ~%.0f ghante bijli bina production ke upar "
          "chali: %s kWh/month, ~%s/month. Sabse bada: '%s' (%s) — %s kWh extra (%s)%s.%s"
          % (f["waste_windows"], f["period_days"], f["waste_hours"], "{:,.0f}".format(f["waste_kwh_month"]),
             _inr(f["waste_inr_month"]), top.get("headline", ""), _window_date(top),
             top.get("excess_kwh"), _inr(top.get("excess_inr") or 0), shap_hi, lever_hi))
    return en, hi, used


def _answer_pf(f: dict) -> Answer:
    used = ["avg_pf", "tariff_basis", "bill_pf_kvah_inr"]
    line = f.get("bill_pf_kvah_inr") or 0
    if f["tariff_basis"] == "kVAh":
        now_en = ("%s bills on kVAh, so reactive energy is billed directly: the extra kVAh add about "
                  "%s/month." % (f["tariff_name"], _inr(line)))
        now_hi = ("Bill kVAh pe banta hai, isliye kharab power factor se extra units bill hote hain — "
                  "abhi ~%s/month." % _inr(line))
        used.append("tariff_name")
    elif line > 0:
        now_en = "This tariff bills on kWh and you are paying a power factor penalty of about %s/month." % _inr(line)
        now_hi = "Bill kWh pe hai aur abhi ~%s/month ki PF penalty lag rahi hai." % _inr(line)
    elif line < 0:
        now_en = "This tariff bills on kWh and you already earn a power factor rebate of about %s/month." % _inr(-line)
        now_hi = "Bill kWh pe hai aur abhi ~%s/month ka PF rebate mil raha hai." % _inr(-line)
    else:
        now_en = "This tariff bills on kWh and you are not paying a power factor penalty."
        now_hi = "Bill kWh pe hai aur abhi koi PF penalty nahi lag rahi."
    if f.get("pf_detail"):
        now_en = f["pf_detail"]
        used.append("pf_detail")

    target, saving = f.get("lever_pf_target"), f.get("lever_pf_inr") or 0
    if not target:
        act_en, act_hi = _not_in_plan(f, "PF correction", "PF correction", "a PF target", "PF target")
    elif saving > 0:
        act_en = (" Bringing it to %.2f with an APFC (capacitor) panel is worth about %s/month, demand "
                  "charge effect included." % (target, _inr(saving)))
        act_hi = (" APFC (capacitor) panel se PF %.2f tak le jao — ~%s/month bachega, demand charge ka "
                  "asar jod kar." % (target, _inr(saving)))
        used += ["lever_pf_target", "lever_pf_inr"]
    else:
        act_en = " Bringing it to %.2f shows no saving on this tariff." % target
        act_hi = " PF %.2f tak le jaane se is tariff pe bachat nahi dikhti." % target
        used += ["lever_pf_target", "lever_pf_inr"]
    en = "Your average power factor is %.2f. %s%s" % (f["avg_pf"], now_en, act_en)
    hi = "Average power factor %.2f hai. %s%s" % (f["avg_pf"], now_hi, act_hi)
    return en, hi, used


def _answer_dg(f: dict) -> Answer:
    if not f.get("monthly_diesel_l"):
        return ("No DG diesel use is logged for this period, so there is nothing to cut on that side.",
                "Is period mein DG diesel ka koi use log nahi hai, to yahan kaatne ko kuch nahi.",
                ["monthly_diesel_l"])
    used = ["monthly_diesel_l", "scope1_tco2_month", "scope1_share_pct", "bill_diesel_inr"]
    pct, saving = f.get("lever_dg_pct"), f.get("lever_dg_inr") or 0
    co2_en, co2_hi = _co2_phrase(f.get("lever_dg_tco2") or 0.0)
    if not pct:
        act_en, act_hi = _not_in_plan(f, "A DG cut", "DG cut", "the DG-cut slider", "DG-cut slider")
    elif saving > 0:
        act_en = (" Grid power is cheaper per kWh than a DG set here, so replacing %g%% of DG hours saves "
                  "~%s/month and %s." % (pct, _inr(saving), co2_en))
        act_hi = (" Yahan grid bijli DG se sasti hai, to DG ka %g%% grid pe lao — ~%s/month bachega aur %s."
                  % (pct, _inr(saving), co2_hi))
        used += ["lever_dg_pct", "lever_dg_inr", "lever_dg_tco2"]
    else:
        act_en = (" On this tariff, replacing %g%% of DG hours with grid power does not save money (about "
                  "%s/month extra), though it %s." % (pct, _inr(-saving), co2_en))
        act_hi = (" Is tariff pe DG ka %g%% grid pe laane se paisa nahi bachta (~%s/month extra), par %s."
                  % (pct, _inr(-saving), co2_hi))
        used += ["lever_dg_pct", "lever_dg_inr", "lever_dg_tco2"]
    numbers = (f["monthly_diesel_l"], f["scope1_tco2_month"], f["scope1_share_pct"], _inr(f["bill_diesel_inr"]))
    en = ("You burn about %.0f litres of diesel a month — %.1f tCO2 (%g%% of your footprint) costing %s.%s"
          % (numbers + (act_en,)))
    hi = ("Mahine mein ~%.0f litre diesel jalta hai — %.1f tCO2 (footprint ka %g%%) aur %s ka kharcha.%s"
          % (numbers + (act_hi,)))
    return en, hi, used


def _answer_shift(f: dict) -> Answer:
    pct, saving = f.get("lever_shift_pct"), f.get("lever_shift_inr") or 0
    plan = f.get("sim_label")
    used = ["tariff_name", "tariff_tod_summary"]
    if not pct:
        act_en, act_hi = _not_in_plan(f, "Load shifting", "Load shifting", "the load-shift slider", "load-shift slider")
        en = "%s Time-of-day rates on %s: %s." % (act_en.strip(), f["tariff_name"], f["tariff_tod_summary"])
        hi = "%s %s ke time-of-day rates: %s." % (act_hi.strip(), f["tariff_name"], f["tariff_tod_summary"])
        return en.strip(), hi.strip(), used + (["sim_label"] if plan else [])
    used += ["lever_shift_pct", "lever_shift_inr", "shift_window"]
    lead_en = ("In your saved plan '%s', shifting" % plan) if plan else "Shifting"
    lead_hi = ("Aapke saved plan '%s' mein " % plan) if plan else ""
    if plan:
        used.append("sim_label")
    if saving > 0:
        en = ("%s %g%% of your Maximum-load work into the %s solar window is worth ~%s/month on %s. Same "
              "kWh and same output, just a cheaper time-of-day rate, and no capex. Time-of-day rates: %s. "
              "The estimate already re-checks your peak kVA demand charge."
              % (lead_en, pct, f["shift_window"], _inr(saving), f["tariff_name"], f["tariff_tod_summary"]))
        hi = ("%sMaximum-load kaam ka %g%% hissa %s solar window mein shift karo to ~%s/month bachega (%s). "
              "kWh aur production wahi, bas time-of-day rate sasta, koi capex nahi. Time-of-day rates: %s. "
              "Peak kVA demand charge is estimate mein gina hua hai."
              % (lead_hi, pct, f["shift_window"], _inr(saving), f["tariff_name"], f["tariff_tod_summary"]))
        return en, hi, used
    cost_en = "no change in the bill" if saving == 0 else "about %s/month extra" % _inr(-saving)
    cost_hi = "bill mein koi farak nahi" if saving == 0 else "~%s/month extra" % _inr(-saving)
    en = ("%s %g%% of your Maximum-load work into the %s solar window does not pay on %s: the estimate is "
          "%s. Time-of-day rates: %s. The estimate includes the peak kVA demand charge."
          % (lead_en, pct, f["shift_window"], f["tariff_name"], cost_en, f["tariff_tod_summary"]))
    hi = ("%sMaximum-load kaam ka %g%% hissa %s solar window mein shift karne se %s pe bachat nahi hoti: "
          "estimate %s. Time-of-day rates: %s. Peak kVA demand charge is estimate mein gina hua hai."
          % (lead_hi, pct, f["shift_window"], f["tariff_name"], cost_hi, f["tariff_tod_summary"]))
    return en, hi, used


def _answer_tariff(f: dict) -> Answer:
    used = ["tariff_name", "tariff_basis", "tariff_energy_rate", "tariff_tod_summary"]
    edited_en = " (your edited rates)" if f.get("tariff_edited") else ""
    edited_hi = " (aapke edited rates)" if f.get("tariff_edited") else ""
    shift_en = shift_hi = ""
    if f.get("lever_shift_pct") and (f.get("lever_shift_inr") or 0) > 0:
        shift_en = (" Shifting %g%% of flexible load into the cheap hours is worth ~%s/month on your data "
                    "— same kWh, lower price, no capex." % (f["lever_shift_pct"], _inr(f["lever_shift_inr"])))
        shift_hi = (" %g%% load sasti hours mein shift karo to ~%s/month bachega — kWh same, rate kam, koi "
                    "capex nahi." % (f["lever_shift_pct"], _inr(f["lever_shift_inr"])))
        used += ["lever_shift_inr", "lever_shift_pct"]
    en = ("You are on %s: %s billing at Rs %g per unit%s. Time-of-day: %s.%s"
          % (f["tariff_name"], f["tariff_basis"], f["tariff_energy_rate"], edited_en, f["tariff_tod_summary"], shift_en))
    hi = ("Aap %s pe ho: %s billing, Rs %g per unit%s. Time-of-day: %s.%s"
          % (f["tariff_name"], f["tariff_basis"], f["tariff_energy_rate"], edited_hi, f["tariff_tod_summary"], shift_hi))
    return en, hi, used


def _answer_cbam(f: dict) -> Answer:
    if f.get("cbam_year") is None:
        return ("The CBAM card is not available for this upload right now; open the simulator to "
                "generate it.", "Is upload ke liye CBAM card abhi available nahi hai.", [])
    used = ["cbam_year", "cbam_markup_pct", "cbam_own_direct_t", "cbam_precursor_t", "cbam_default_t",
            "cbam_saving_inr_per_t", "cbam_ets_eur", "cbam_own_indirect_t"]
    en = ("For EU exports, CBAM compares your steel's direct emissions with an EU default. Yours: "
          "%s tCO2/t (plus %s precursor); the India default is %s tCO2/t, marked up %s%% in %s. The "
          "illustrative saving is ~%s/tonne at EUR %s/tCO2. Your grid electricity (%s tCO2/t) is shown "
          "separately. An illustrative comparison, not a compliance calculation."
          % (f["cbam_own_direct_t"], f["cbam_precursor_t"], f["cbam_default_t"], f["cbam_markup_pct"],
             f["cbam_year"], _inr(f.get("cbam_saving_inr_per_t") or 0), f["cbam_ets_eur"],
             f["cbam_own_indirect_t"]))
    hi = ("EU export ke liye CBAM aapke steel ki direct emissions ko EU default se compare karta hai. "
          "Aapka: %s tCO2/t (precursor %s); India default %s tCO2/t, %s mein %s%% markup. Illustrative "
          "bachat ~%s/tonne (EUR %s/tCO2). Grid bijli (%s tCO2/t) alag dikhayi jaati hai. Ye compliance "
          "calculation nahi hai."
          % (f["cbam_own_direct_t"], f["cbam_precursor_t"], f["cbam_default_t"], f["cbam_year"],
             f["cbam_markup_pct"], _inr(f.get("cbam_saving_inr_per_t") or 0), f["cbam_ets_eur"],
             f["cbam_own_indirect_t"]))
    return en, hi, used


def _answer_intensity(f: dict) -> Answer:
    used = ["tco2_per_t", "scope2_per_t", "scope1_per_t", "kgco2_per_lakh_va", "value_added_lakh", "kwh_per_t"]
    sim_en = sim_hi = ""
    if f.get("sim_tco2_after") is not None:
        sim_en = " Your saved plan '%s' would bring that to %s tCO2/t and %s kg/lakh." % (
            f["sim_label"], f["sim_tco2_after"], f["sim_kgco2_lakh_after"])
        sim_hi = " Aapka saved plan '%s' ise %s tCO2/t aur %s kg/lakh tak laayega." % (
            f["sim_label"], f["sim_tco2_after"], f["sim_kgco2_lakh_after"])
        used += ["sim_label", "sim_tco2_after", "sim_kgco2_lakh_after"]
    en = ("You emit %s tCO2 per tonne — %s from grid electricity, %s from diesel — and %s kg CO2 per "
          "lakh rupee of value added (Rs %s lakh/month).%s Energy per tonne is %s kWh/t; cutting it is "
          "the main lever."
          % (f["tco2_per_t"], f["scope2_per_t"], f["scope1_per_t"], f["kgco2_per_lakh_va"],
             "%g" % f["value_added_lakh"], sim_en, f["kwh_per_t"]))
    hi = ("Aap %s tCO2/tonne emit karte ho — grid se %s, diesel se %s — yaani %s kg CO2 per lakh value "
          "added (Rs %s lakh/month).%s Energy %s kWh/tonne hai; use kam karna sabse bada lever hai."
          % (f["tco2_per_t"], f["scope2_per_t"], f["scope1_per_t"], f["kgco2_per_lakh_va"],
             "%g" % f["value_added_lakh"], sim_hi, f["kwh_per_t"]))
    return en, hi, used


def _answer_model(f: dict) -> Answer:
    if f.get("model_r2") is None:
        return ("When you run the analysis, an XGBoost model learns your normal load pattern from the "
                "interval data and flags readings far above expectation as waste windows, with SHAP "
                "explanations for each. Until then my answers use your baseline figures only.",
                "Analysis chalane par XGBoost model aapka normal load pattern seekhta hai aur expectation "
                "se bahut upar ki readings ko waste window bolta hai, SHAP se wajah ke saath. Tab tak "
                "jawab baseline figures se honge.", [])
    used = ["model_r2", "model_mape_pct", "model_z"]
    en = ("The waste model is XGBoost trained on your own interval data — R^2 %s, MAPE %s%% on held-out "
          "readings. It predicts expected kWh from time, load type and reactive energy, flags intervals "
          "more than %g sigma above expectation as waste, and explains each flag with SHAP values. "
          "Figures are model estimates, not certified."
          % (f["model_r2"], f["model_mape_pct"], f["model_z"]))
    hi = ("Waste model XGBoost hai, aapke hi data pe train — R^2 %s, MAPE %s%%. Ye expected kWh predict "
          "karta hai; jo readings %g sigma se upar hon unhe waste window bolta hai, aur SHAP se wajah "
          "batata hai. Ye model estimate hai, certified nahi."
          % (f["model_r2"], f["model_mape_pct"], f["model_z"]))
    return en, hi, used


def _answer_greeting(f: dict) -> Answer:
    en = ("Hello! I am the TonneTrace copilot for %s. Ask me why your bill is high, what to fix first, "
          "about power factor, waste windows, diesel use, load shifting, or CBAM for EU exports."
          % f["plant_name"])
    hi = ("Namaste! Main %s ka TonneTrace copilot hoon. Bill, pehla fix, power factor, waste windows, "
          "diesel, load shift ya CBAM — kuch bhi poochho." % f["plant_name"])
    return en, hi, ["plant_name"]


def _answer_fallback(f: dict) -> Answer:
    en = ("I did not quite catch that. I can answer things like: 'Why is my bill so high?', 'What "
          "should I fix first?', 'How is my power factor?', 'Any waste in my plant?', 'Should I cut "
          "diesel?', or 'What does CBAM mean for me?'")
    hi = ("Ye samajh nahi aaya. Ye poochh sakte ho: 'Bill itna zyada kyun hai?', 'Pehle kya fix karu?', "
          "'Power factor kaisa hai?', 'Waste ho raha hai kya?', 'Diesel ka kya?', 'CBAM kya hai?'")
    return en, hi, []


# --------------------------------------------------------------------------------------------
# Intent matching and language detection
# --------------------------------------------------------------------------------------------

# A keyword ending in "*" matches any word starting with that stem; a keyword with a space is a phrase
# and counts double. Topic intents come before the general ones (priority, bill, greeting) because a
# tie goes to the earlier entry: "how can I save on diesel" is a diesel question, not a ranking one.
_INTENTS = [
    ("waste", ["wast*", "anomal*", "spike*", "window*", "leak*", "excess", "idle"], _answer_waste),
    ("pf", ["power factor", "pf", "kvah", "reactive", "apfc", "capacitor*", "penalty"], _answer_pf),
    ("dg", ["diesel", "dg", "generator*", "genset*"], _answer_dg),
    ("cbam", ["cbam", "export*", "buyer*", "europe*", "eu", "carbon tax", "certificate*"], _answer_cbam),
    ("shift", ["shift load", "load shift", "shifting load", "shift my load", "move load", "solar window",
               "solar hours", "solar hour", "cheap hours", "off peak", "off-peak", "shift*", "solar",
               "reschedul*"], _answer_shift),
    ("tariff", ["tariff*", "tod", "time of day", "timing*", "schedule", "rate", "rates", "peak hours",
                "per unit", "discom"], _answer_tariff),
    ("intensity", ["value added", "per lakh", "intensity", "lakh", "footprint"], _answer_intensity),
    ("model", ["model", "accura*", "xgboost", "shap", "trust", "how does it work", "how it works",
               "how does this work", "how do you work", "kaise kaam"], _answer_model),
    ("priority", ["fix first", "what should", "priority", "recommend*", "where to start", "first",
                  "sabse", "pehle", "kya karu", "plan", "save", "saving*", "bach*"], _answer_priority),
    ("bill", ["bill", "cost*", "expens*", "mehenga", "kharch*", "itna", "zyada", "jyada", "high"], _answer_bill),
    ("greeting", ["hello", "hi", "hey", "namaste", "good morning", "good evening",
                  "good afternoon"], _answer_greeting),
]

_HINGLISH_MARKERS = {
    "kyun", "kyu", "kaise", "kya", "itna", "zyada", "jyada", "bachega", "bachat", "kitna", "kitni",
    "mera", "meri", "sabse", "pehle", "bijli", "paisa", "hai", "hain", "mein", "kab", "karo", "karu",
    "chahiye", "wala", "wali", "nahi", "aaya", "batao", "dikhao", "kaam",
}


def _keyword_score(message: str, keywords: List[str]) -> int:
    score = 0
    for keyword in keywords:
        if " " in keyword:
            score += 2 * message.count(keyword)
        elif keyword.endswith("*"):
            score += len(re.findall(r"\b" + re.escape(keyword[:-1]) + r"\w*", message))
        else:
            score += len(re.findall(r"\b" + re.escape(keyword) + r"\b", message))
    return score


def _detect_language(message: str) -> str:
    words = set(re.findall(r"[a-z]+", message.lower()))
    return "hinglish" if words & _HINGLISH_MARKERS else "en"


def _resolve_language(message: str, language: Optional[str]) -> str:
    if language in ("en", "hinglish"):
        return language
    return _detect_language(message)


def answer_for(facts: dict, message: str) -> Answer:
    """Deterministic engine: pick an intent and compose (english, hinglish, fact_ids)."""
    text = (message or "").lower()
    best, best_score = None, 0
    for _name, keywords, handler in _INTENTS:
        score = _keyword_score(text, keywords)
        if score > best_score:
            best, best_score = handler, score
    if best is None:
        return _answer_fallback(facts)
    return best(facts)


# --------------------------------------------------------------------------------------------
# Public API used by app.main
# --------------------------------------------------------------------------------------------

def chat(facts: dict, message: str, language: Optional[str] = None) -> dict:
    lang = _resolve_language(message, language)
    key, _base, model = llm_settings()
    if key:
        system = _SYSTEM % json.dumps(facts, indent=None, default=str)
        answer = _llm_complete(system, "%s\n\nQuestion: %s" % (_language_line(lang), message))
        if answer:
            return {"answer": answer, "facts_used": sorted(facts.keys()), "llm_used": True, "model": model}
    en, hi, used = answer_for(facts, message)
    return {"answer": hi if lang == "hinglish" else en, "facts_used": used, "llm_used": False, "model": None}


def _brief_texts(f: dict) -> Answer:
    used = ["plant_name", "tco2_per_t", "kgco2_per_lakh_va", "bill_month_inr"]
    levers = _levers(f)[:3]
    used += [item[2] for item in levers]
    plan = f.get("sim_label")
    head = (f["plant_name"], f["tco2_per_t"], f["kgco2_per_lakh_va"], _inr(f["bill_month_inr"]))
    if plan:
        tariff_en, tariff_hi = _tariff_phrase(f)
        saving, pct = f.get("sim_saving_inr") or 0, f.get("sim_saving_pct") or 0
        used += ["tariff_name", "tariff_basis", "tariff_energy_rate", "sim_label", "sim_saving_inr", "sim_saving_pct"]
        en = ("%s emits %s tCO2 per tonne (%s kg CO2 per lakh of value added) on a monthly bill of about "
              "%s on %s. " % (head + (tariff_en,)))
        hi = ("%s %s tCO2/tonne emit karta hai (%s kg CO2 per lakh value added), monthly bill ~%s — %s. "
              % (head + (tariff_hi,)))
        if saving > 0:
            en += "Your saved plan '%s' cuts that by ~%s/month (%g%%). " % (plan, _inr(saving), pct)
            hi += "Aapka saved plan '%s' ise ~%s/month (%g%%) kam karta hai. " % (plan, _inr(saving), pct)
        elif saving < 0:
            en += "Your saved plan '%s' raises that by ~%s/month. " % (plan, _inr(-saving))
            hi += "Aapka saved plan '%s' ise ~%s/month badhata hai. " % (plan, _inr(-saving))
        else:
            en += "Your saved plan '%s' does not change that bill. " % plan
            hi += "Aapka saved plan '%s' is bill ko nahi badalta. " % plan
        if levers:
            en += "Its levers, each on its own: " + "; ".join(
                "%s saves ~%s/month" % (d, _inr(v)) for d, v, _k in levers) + ". "
            hi += "Iske levers, har ek akele: " + "; ".join(
                "%s se ~%s/month bachega" % (d, _inr(v)) for d, v, _k in levers) + ". "
    else:
        en = ("%s emits %s tCO2 per tonne (%s kg CO2 per lakh of value added) on a monthly bill of about "
              "%s. " % head)
        hi = "%s %s tCO2/tonne emit karta hai (%s kg CO2 per lakh value added), monthly bill ~%s. " % head
        if levers:
            en += "The top fixes: " + "; ".join(
                "%s saves ~%s/month" % (d, _inr(v)) for d, v, _k in levers) + ". "
            hi += "Sabse bade fixes: " + "; ".join(
                "%s se ~%s/month bachega" % (d, _inr(v)) for d, v, _k in levers) + ". "
    if f.get("waste_windows"):
        en += ("The model also flags %d waste windows — %s kWh/month, roughly %s. "
               % (f["waste_windows"], "{:,.0f}".format(f["waste_kwh_month"]), _inr(f["waste_inr_month"])))
        hi += ("Model ne %d waste windows bhi pakde hain — %s kWh/month, ~%s. "
               % (f["waste_windows"], "{:,.0f}".format(f["waste_kwh_month"]), _inr(f["waste_inr_month"])))
        used += ["waste_windows", "waste_kwh_month", "waste_inr_month"]
    en += "These are model estimates from your interval data, not certified figures."
    hi += "Ye model estimates hain, certified figures nahi."
    return en.strip(), hi.strip(), used


def _parse_llm_brief(text: str) -> Tuple[Optional[str], Optional[str]]:
    en = hi = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped[:3].upper() == "EN:":
            en = stripped[3:].strip() or None
        elif stripped[:3].upper() == "HI:":
            hi = stripped[3:].strip() or None
    return en, hi


def brief(facts: dict) -> dict:
    en, hi, _used = _brief_texts(facts)
    llm_used = False
    key, _base, _model = llm_settings()
    if key:
        system = _SYSTEM % json.dumps(facts, indent=None, default=str)
        answer = _llm_complete(
            system,
            "Write the plant brief: headline carbon intensity, the top 2-3 fixes with their rupee "
            "savings, and one honest caveat (3-4 sentences). Reply with exactly two lines:\n"
            "EN: <the brief in English>\nHI: <the same brief in Roman-script Hinglish>")
        if answer:
            llm_en, llm_hi = _parse_llm_brief(answer)
            if llm_en:
                en, llm_used = llm_en, True
            if llm_hi:
                hi = llm_hi
    return {"brief_en": en, "brief_hi": hi, "llm_used": llm_used}
