# TonneTrace — example consumption report

**Entirely synthetic example: not measured plant data, an actual invoice, or a verified carbon footprint.**

## Basis

- Plant label: **Synthetic Example Works (not measured)**; Pune, Maharashtra (illustrative).
- Input: [`tonnetrace_sample_upload.csv`](../backend/data/tonnetrace_sample_upload.csv), 168 hourly interval-start readings, **2 November 2026 00:00 through 8 November 2026 23:00** (seven complete days).
- Live backend validation: `POST /api/upload`, `POST /api/analyze/{upload_id}`, and `POST /api/simulate/{upload_id}` each returned **HTTP 200**. Analysis was trained live, not a cached/demo model. No upload warnings.
- Selected state: **MH**; tariff: **Maharashtra HT Industrial / MSEDCL**, kVAh billing. Monthly value added input: **30 lakh INR**.
- Values below are the backend's returned baseline and analysis values, not manually invented estimates. Monthly values normalize the seven days to **30.4375 days/month**.

## Consumption and cost

| Metric | Backend result |
| --- | ---: |
| Seven-day grid electricity | 13,381.8 kWh |
| Seven-day production | 63.044 tonnes |
| Seven-day diesel | 74.0 litres |
| Monthly grid electricity | **58,186.9 kWh** |
| Monthly production | **274.129 tonnes** |
| Monthly diesel | 321.8 litres |
| Energy intensity, including estimated DG electricity | **216.3695 kWh/tonne** |
| Monthly modelled bill, including DG diesel | **INR 654,050** |
| Average power factor | 0.9408 |

The kWh/tonne metric includes grid energy plus diesel × **3.5 kWh/litre**; it is not grid-only intensity.

| Monthly cost component | INR |
| --- | ---: |
| Energy | 491,098 |
| Time-of-day adjustment | -8,310 |
| Reactive/kVAh contribution | 30,875 |
| Demand | 108,677 |
| Diesel | 31,710 |
| **Total** | **654,050** |

The reactive/kVAh contribution is part of kVAh billing, not an additional standalone PF penalty. The separate analysis PF opportunity compares against a corrected-PF scenario and is not this cost line.

## Emissions

| Scope | Basis | Monthly tCO2 | tCO2/tonne |
| --- | --- | ---: | ---: |
| Scope 1 | Diesel, 2.68 kg CO2/litre | **0.8623** | 0.0031 |
| Scope 2 | Purchased grid, 0.675 tCO2/MWh | **39.2762** | 0.1433 |
| **Total** | Scope 1 + Scope 2 | **40.1385** | **0.1464** |

Factor labels returned by the backend: **CEA CO2 Baseline Database v22.0 (FY2025-26 weighted average)** for grid electricity and **IPCC 2006 defaults** for diesel. These are application factor assumptions, not independent verification of this example.

## Daily grid electricity

| Date | Actual input kWh | Model expected kWh |
| --- | ---: | ---: |
| 2026-11-02 | 2,164.0 | 2,172.9 |
| 2026-11-03 | 2,058.5 | 2,178.9 |
| 2026-11-04 | 2,382.0 | 2,344.3 |
| 2026-11-05 | 2,164.0 | 2,249.9 |
| 2026-11-06 | 2,058.5 | 2,043.1 |
| 2026-11-07 | 1,386.4 | 1,133.1 |
| 2026-11-08 | 1,168.4 | 1,246.4 |

“Actual” means supplied synthetic readings, not real measurements. Model-flagged excess is calculated within flagged intervals, not by subtracting daily totals.

## Analysis and limitations

The live XGBoost run returned **four candidate waste windows / eight hours**, including both inserted idle windows (4 November 02–04 and 7 November 20–22). It estimated **1,799.5 kWh/month** and **INR 18,927/month** of flagged excess. These are extrapolated review candidates, not verified or guaranteed recoverable savings; the other two flags were not deliberately inserted waste.

Model holdout metrics: **R² 0.1298**, **MAE 30.536 kWh**, **MAPE 146.98%**, with **134 training / 34 test intervals**. The short synthetic week gives weak validation performance; do not infer production-model accuracy from a successful API response.

The tariff model omits the INR 0.81/kVAh wheeling charge, uses a -15% solar rebate year-round rather than the deeper October–March rebate, and does not model contract-demand minimums. Check a current tariff order and real bills before relying on costs. The 10–16 scheduling window is not evidence of installed solar; tariff solar hours for MH are 09–17. Scope 1 here includes only DG diesel, Scope 2 is location-based electricity, and process emissions, other fuels, precursors and Scope 3 are excluded.

Re-uploading creates a new upload ID. Results can change with model settings, tariff/factor revisions or backend changes. The companion PDF example uses the **separate one-click demo**, so its numbers are not expected to match this report.
