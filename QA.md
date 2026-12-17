# TonneTrace acceptance QA

## Feature release verification — 17 December 2026

- Final `make check`: **192 backend tests passed in 36.85 seconds**; TypeScript
  and Vite production build passed. Existing large-bundle warning remains
  (main JavaScript 1,306 kB uncompressed).
- New sample: 168 continuous hourly intervals over seven days; live upload,
  analysis and simulation returned 200. Both inserted waste windows detected.
  PF reconciliation maximum error 4.765e-7. Values are synthetic; weak held-out
  R² (0.1298) is disclosed in the example report.
- Live consumption PDFs returned 200, PDF signatures and two pages for MH, TN
  and GJ. Unknown upload returned 404. Template and sample downloads returned 200.
  The real report download button completed without a page error.
- Report rendered three canvas graphs. Browser interactions exercised appearance
  labels and verified persistence after reload (Amber/Dark/Dots/Small).
  Local profile save/reload/sign-out and guarded report navigation passed.
  Worker checks covered profile overflow across 162 appearance/viewport combinations
  at 390/1024/1440 px, and report layout at all three widths.
- GMI provider status returned `gmi-cloud`; live completion returned **HTTP 522**.
  Actual chat returned `llm_used: false` with a grounded offline answer. Successful
  GMI generation is not verified. Mocked success/error/timeout tests passed.
- The temporary credential is in ignored `backend/.env`, never a frontend variable
  or tracked file. No credential appears in this report.
- Embedded browser pane was hidden. DOM interactions and computed styles were
  verified; current visible screenshots and native pointer/keyboard visual review
  remain unverified. No browser runtime errors were reported.

## Publication regression check — 17 December 2026

The report below is retained as historical acceptance evidence, not a fresh
browser run. Before GitHub publication, the existing local suite passed
**180 tests in 39.49 seconds**, and the TypeScript/Vite production build passed.
Tests used a temporary SQLite path, not the running app's database.

The historical P2/P3 findings below already have fixes and regression coverage in
`tests/test_copilot.py`: saved custom tariff/settings grounding and load-shifting
intent variants. Those tests passed in the publication run. No new manual browser
verification was performed during publication. The frontend build reports a
non-blocking large-chunk warning.

The first Ubuntu/Python 3.11 CI run installed Pandas 3 and exposed two additional
failures in existing tests: canonical timestamps defaulted to microseconds, and
tied categorical modes could change with input row order. The application now
normalizes parsed timestamps to nanoseconds and breaks categorical-mode ties
lexicographically. Existing test assertions were not weakened or modified.

## Historical report

## Verdict and isolation

Required API acceptance cases passed; two additional copilot bugs were reproduced (P2 and P3). No application code changed. Neither server was stopped/restarted. Live `http://127.0.0.1:8010/api/health` returned HTTP 200, `status=ok`, `demo_model_ready=true`.

All mutating requests exercised the actual FastAPI application through TestClient, with `CARBONTRACE_DB=/tmp/carbontrace-qa.xpq8CD/acceptance.sqlite` set before imports and `config.UPLOADS_DIR` redirected to `/tmp/carbontrace-qa.xpq8CD/uploads`. Production SQLite was not accessed by these requests. Timings below are end-to-end TestClient timings, not network/server benchmarks.

## Steps and observed results

1. **Demo flow:** POST `/api/upload` with `preset=uci_demo` → POST `/api/analyze/{id}` → GET explanations → POST simulation → save → GET passport JSON/PDF. Upload returned 35,040 rows at 15-minute intervals in **8.70 ms**. Analyze took **68.56 ms**, `cached=true`, `trained_live=false`: **85 windows**, 199 waste hours, 3,185.5 waste kWh/month, Rs 32,039 waste/month; R² 0.7198.
   - Explained windows **0, 2, 84**. Waterfalls summed correctly: **572.3 + 408.6 = 980.9**, **643.2 + 1,438.0 = 2,081.2**, **271.0 + 227.7 = 498.7 kWh**. Each had eight contributions and the required non-causal disclaimer. `modelled_kwh` is the diagnostic result, not necessarily `expected_kwh`; that difference is not a contract failure.
   - All-lever settings: `{"state":"MH","shift_pct":30,"pf_target":0.99,"dg_cut_pct":50,"waste_recovery_pct":50}`. Monthly bill **Rs 1,254,619 → 1,082,144**, saving **Rs 172,475 (13.75%)**. Intensity **0.5534 → 0.5415 tCO2/t**; energy **815.7201 → 800.1076 kWh/t**. Monthly Scope 1 **2.4445 → 1.2222 tCO2**, Scope 2 **54.0165 → 54.0189 tCO2**.
   - Independent lever savings/month: shift **Rs 6,447**, PF **Rs 129,641**, DG **Rs 22,379**, waste **Rs 20,478**. These standalone savings are not assumed additive.
   - `save=true` returned a simulation ID; saved passport after-values matched simulation. PDF returned HTTP 200, `application/pdf`, **8,396 bytes**, **one page**, A4 MediaBox **595.2756 × 841.8898 points**; generation **60.96 ms**.
2. **Real CSV:** Uploaded `/Users/khushi.d/carbontrace/backend/data/carbontrace_template.csv` with state GJ and value added 30 lakh/month. HTTP 200, **1,344 rows**, 15-minute intervals, no warnings, **22.03 ms**. Live analysis: **1,247.52 ms**, training **1.226 s**, `cached=false`, `trained_live=true`, **five windows**, R² **0.422**, MAPE **72.94%** (weak fit, disclosed rather than hidden). Baseline **0.7742 tCO2/t**. All-lever simulation/save succeeded, saving **Rs 76,146/month (11.54%)**; PDF HTTP 200, **7,975 bytes**, one page.
   - Invalid CSV body `timestamp,kwh\n2018-01-01T00:00:00,-1\n` returned **422**, message **“The CSV does not match the CarbonTrace template.”** Errors explicitly named missing `tonnes_produced` and missing `kvarh`/`power_factor`, and listed expected columns.
3. **Performance/determinism:** Thirty consecutive unsaved simulations on the analyzed 35,040-row demo, using the all-lever settings above: **median 3.413 ms, p95 3.645 ms, max 3.883 ms**. p95 uses NumPy's default interpolated percentile. All 30 returned identical response bytes/SHA-256; no concurrent test suite ran during measurement.
4. **Edges:** Unknown upload IDs returned **404** for fetch/analyze/simulate/explain/passport/copilot brief/chat; unknown window and saved simulation IDs also **404**. Invalid state `XX` returned **422** for upload/analyze/simulate. Slider values −1/101 for shift/DG/waste and PF 0.89/1.00 returned **422**. Errors followed `detail.message` + `detail.errors`.
   - Before analysis: simulation **200**, waste recovery normalized to zero with explicit ignored-until-analysis note; explanation **409**; copilot brief/chat **200**, grounded in baseline, `llm_used=false`.
   - Passport without simulation **200**, `simulation=null`, after totals/scope fields null.
   - GJ `tariff_overrides={"demand_charge_inr_per_kva":0}` genuinely removed demand: default before **Rs 111,969/month**, overridden before/after **Rs 0**.
5. **Honesty:** Scope 1/2 remained separate in baseline/simulator/passport. Grid factor **0.675 tCO2/MWh**, source **CEA CO2 Baseline Database v22.0**, pill **CEA v22.0**. Demo notes disclosed **Gwangyang, South Korea**, Indian tariff/grid overlay, and **synthetic diesel and production**. CBAM label **Illustrative**, notes say not a compliance calculation and exclude Scope 2 from comparison. Passport disclaims certification/verification; simulation assumptions say **Model estimate**.
6. **Existing suite:** Executed once with `CARBONTRACE_DB=/tmp/carbontrace-qa.xpq8CD/suite.sqlite`: **169 passed in 41.41 s**.

## Historical reproduced failures — now covered by passing regressions

**P2 — Copilot mixes saved scenario amounts with default settings and stale tariff facts.**

After demo upload/analyze, POST `/api/simulate/{id}`:

```json
{"state":"GJ","shift_pct":10,"pf_target":0.95,"dg_cut_pct":20,"waste_recovery_pct":10,"tariff_overrides":{"energy_rate_inr":1,"demand_charge_inr_per_kva":0},"save":true,"label":"Custom QA grounding"}
```

Observed simulation: rate **Rs 1/unit**, before bill **Rs 173,717/month**, DG saving **Rs 17,348 at 20%**, PF saving **Rs 1,874 at 0.95**, waste saving **Rs 338 at 10%**, shift saving **Rs 156 at 10%**.

Then GET `/api/copilot/{id}/brief` and POST `/api/copilot/{id}/chat` with `language=en`:
- “What is my electricity tariff and monthly bill?” reports **Rs 4.2/unit** and **30% shift for Rs 156**, ignoring saved overrides/settings.
- “How much can I save by cutting diesel?” reports **50% for Rs 17,348**, although that amount was computed at **20%**.
- “What does PF correction save?” reports **0.99 for Rs 1,874** and stale **MH kVAh** analysis details despite latest saved **GJ kWh** tariff.
- Brief reports bill **Rs 553,945**, DG **50%**, PF **0.99**, waste **50%**, paired with the custom-scenario savings above.

Lead should align `/Users/khushi.d/carbontrace/backend/app/main.py` `_copilot_facts` tariff/settings/analysis context with the saved scenario. These are misleading factual pairings, not rounding differences.

**P3 — Common load-shifting question falls through offline intent matching.**

POST `/api/copilot/{id}/chat` with `{"message":"How much can I save by shifting load?","language":"en"}` after analysis/save returns **200**, generic “I did not quite catch that” response, `facts_used=[]`. The tariff question above can return the shift saving, so facts are available. `/Users/khushi.d/carbontrace/backend/app/copilot.py` matches whole-word `shift` but not `shifting`; lead should broaden this intent.

## Evidence

Historical runner: `/tmp/carbontrace-qa.xpq8CD/acceptance.py`; raw responses: `/tmp/carbontrace-qa.xpq8CD/results.json`; reviewed checks/findings: `/tmp/carbontrace-qa.xpq8CD/reviewed-results.json`; PDF: `/tmp/carbontrace-qa.xpq8CD/demo-passport.pdf`; suite log: `/tmp/carbontrace-qa.xpq8CD/pytest.log`. That run reported **44/44 required-case checks passed** and two exploratory copilot failures; no fixes were applied during that historical run. Temporary evidence paths may no longer exist. See the publication regression status above for the current disposition.
