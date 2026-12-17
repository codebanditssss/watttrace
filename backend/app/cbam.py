"""Illustrative CBAM default-versus-actual card.

The shipped defaults are primary-verified EU default values for India (Implementing Regulation
(EU) 2025/2621 as corrected by (EU) 2026/1740; see research/final_verification.md), the Q3 2026
CBAM certificate price from the European Commission and the ECB reference rate. Every input stays
user-editable, and this remains a what-if comparison, not a compliance calculation.
"""
from typing import List, Optional

from app import config

LABEL = "Illustrative"


def markup_pct_for_year(year: int) -> int:
    """Mark-up on the default value: 10% in 2026, 20% in 2027, 30% from 2028."""
    years = sorted(config.CBAM_MARKUPS)
    if year <= years[0]:
        return config.CBAM_MARKUPS[years[0]]
    if year >= years[-1]:
        return config.CBAM_MARKUPS[years[-1]]
    if year in config.CBAM_MARKUPS:
        return config.CBAM_MARKUPS[year]
    return config.CBAM_MARKUPS[max(y for y in years if y <= year)]


def _pick(value: Optional[float], key: str) -> float:
    if value is None:
        return float(config.CBAM_ILLUSTRATIVE[key])
    return float(value)


def build_cbam_card(
    *,
    own_direct_tco2_per_t: float,
    own_indirect_tco2_per_t: float,
    year: int = 2026,
    default_tco2_per_t: Optional[float] = None,
    precursor_tco2_per_t: Optional[float] = None,
    ets_price_eur: Optional[float] = None,
    eur_inr: Optional[float] = None
) -> dict:
    year = int(year) if year is not None else 2026
    default = _pick(default_tco2_per_t, "default_tco2_per_t")
    precursor = _pick(precursor_tco2_per_t, "precursor_tco2_per_t")
    price = _pick(ets_price_eur, "ets_price_eur")
    fx = _pick(eur_inr, "eur_inr")
    own_direct = float(own_direct_tco2_per_t or 0.0)
    own_indirect = float(own_indirect_tco2_per_t or 0.0)

    pct = markup_pct_for_year(year)
    default_marked = default * (1 + pct / 100.0)
    actual = precursor + own_direct
    gap = default_marked - actual
    saving = max(gap, 0.0) * price * fx

    first_year, last_year = min(config.CBAM_MARKUPS), max(config.CBAM_MARKUPS)
    notes: List[str] = [
        "Illustrative only. The default value is the EU default for goods from India under "
        "Implementing Regulation (EU) 2025/2621 as corrected by (EU) 2026/1740 (shipped value: "
        "CN 7326, other articles of iron or steel), primary-verified against EUR-Lex. Replace it "
        "with the published value for your exact CN code and subheading, and for your country of origin, before using it.",
        "For iron, steel and aluminium, CBAM counts direct emissions for the CN 7207 and CN 7326 goods shown here, so your "
        "Scope 2 (grid electricity) figure is shown separately and is not counted in this comparison. "
        "Precursor embedded emissions remain included; sintered ore is an exception to the direct-only "
        "rule for iron and steel. Verify the treatment for your exact product before relying on it.",
        "The precursor (purchased steel) figure is a user input; the shipped value is the India "
        "default for qualifying rolled/continuous-cast CN 7207 semi-finished steel from the same "
        "regulation. Forged CN 7207 variants use 4.32. Confirm your exact subheading and use the "
        "embedded-emissions value from your steel supplier when you have it.",
        "The carbon price is the published CBAM certificate price for Q3 2026 (European Commission, "
        "DG TAXUD) and the exchange rate is the ECB euro reference rate of 16 Dec 2026. The mark-up "
        "on default values is taken as %s. This is not a compliance calculation and not "
        "a statement of CBAM liability."
        % ", ".join(
            "%d%% %s %d" % (p, "from" if y == last_year else "in", y)
            for y, p in sorted(config.CBAM_MARKUPS.items())
        ),
    ]
    if year < first_year:
        notes.append(
            "Year %d is before the first mark-up year; the %d mark-up of %d%% is shown instead."
            % (year, first_year, pct)
        )
    if gap < 0:
        notes.append(
            "With these inputs the actual value is above the marked-up default, so no saving is shown."
        )

    return {
        "label": LABEL,
        "year": year,
        "markup_pct": pct,
        "default_tco2_per_t": round(default, 4),
        "default_with_markup_tco2_per_t": round(default_marked, 4),
        "markups": [
            {"year": y, "pct": p, "value_tco2_per_t": round(default * (1 + p / 100.0), 4)}
            for y, p in sorted(config.CBAM_MARKUPS.items())
        ],
        "actual_tco2_per_t": round(actual, 4),
        "actual_breakdown": {
            "precursor_tco2_per_t": round(precursor, 4),
            "own_direct_tco2_per_t": round(own_direct, 4),
        },
        "own_indirect_tco2_per_t": round(own_indirect, 4),
        "gap_tco2_per_t": round(gap, 4),
        "ets_price_eur": price,
        "eur_inr": fx,
        "illustrative_saving_inr_per_tonne": int(round(saving)),
        "notes": notes,
    }
