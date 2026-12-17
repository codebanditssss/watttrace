# CarbonTrace demo and judge guide

## Three-minute live demo

**0:00–0:25 | Start at `/`**

- Say: “I’ll use the one-click steel sample. Its load curve is public meter data; the Indian tariff is an overlay, and production and diesel are synthetic.”
- Click **Load sample plant**. This loads the sample and opens `/waste`. To show `/plant`, click **Upload your data** first, then **Load the sample plant** there.

**0:25–1:00 | Show `/waste`**

- Say: “For this load profile under the Maharashtra HT Industrial preset, the estimated monthly bill is ₹12,54,619 and intensity is 0.5534 tCO₂ per tonne. The model flagged 85 windows over 199 hours in the sample year; estimated excess is 3,186 kWh and ₹32,039 per month.”
- Point to the actual-versus-expected timeline and the top waste windows. Click the top row in **Top waste windows** (sorted by rupee excess), or a red band, to open the SHAP inspector.

**1:00–1:25 | Explain the SHAP drawer**

- Say: “This shows which inputs moved the model’s estimate of excess load for this window. It gives us a shop-floor lead to check—not proof of a physical cause.”
- Point to the attribution bars and caveat, then close the drawer.

**1:25–1:55 | Ask AI**

- Click **Ask AI** at the lower right. With **English** selected, ask: **“How is my power factor?”**
- Switch the answer language to **Hinglish** and ask: **“Bill itna zyada kyun hai?”**
- Say: “These answers use the already-computed figures; the copilot doesn’t calculate the bill or emissions.”

**1:55–2:35 | Show `/fix`**

- Click **Fix** in the bottom navigation. Keep Maharashtra selected and click **Recommended**. Open **More options** and set **Recover ML-flagged waste** to **50%**; the other recommended settings are 30% load shift, PF target 0.99 and 50% DG cut.
- Say: “The current isolated estimates are about ₹6,447/month for load shift, ₹1,29,641 for PF correction, ₹22,379 for DG cut and ₹20,478 for waste recovery. With these four settings together, the current combined estimate is about ₹1,72,475/month. These are scenario estimates, not a promise; the combined result is recalculated as settings change.”

**2:35–3:00 | Show `/passport`**

- Click **Passport** in the bottom navigation. Point out the separate Scope 1 diesel and Scope 2 grid figures, plus the methodology and disclaimers.
- Say: “This is a one-page model-estimate report, not a certified statement.” Click **Download PDF** to finish.

## MH figures checked live

Checked against the running backend at `http://127.0.0.1:8010` using the `uci_demo` upload, analysis and MH simulation. The combined ₹1,72,475/month scenario uses 30% shift, PF 0.99, 50% DG cut and 50% waste recovery; another saved scenario or different sliders will change it. The 3,186 kWh/month and ₹32,039/month waste numbers are scaled monthly estimates; 85 windows and 199 hours cover the sample year.

## Likely judge questions

1. **Why XGBoost, not deep learning?** The inputs are structured meter intervals, not images or language, and the demo prioritizes a quick, lightweight, inspectable baseline. We have not shown that deep learning performs worse; this is a practical choice, not a claim of superiority.
2. **What does SHAP prove?** It allocates a model prediction across input features. It does not prove causality or identify a failed machine; several inputs (including reactive energy and power factor) are measured from the same interval and can move together. Treat it as a lead to investigate.
3. **Why use a Korean UCI dataset?** UCI Steel Industry Energy Consumption (id 851, CC BY 4.0) supplies 35,040 real 15-minute steel-plant readings from Gwangyang, South Korea, for 2018. We found no open Indian metals dataset combining interval energy, production and diesel. It anchors a demo load shape, not an Indian plant claim.
4. **What is synthetic?** The sample’s production-tonnage series and diesel-generator log are generated examples, not measurements. The sample plant identity is illustrative too. The load readings are the Korean UCI trace; the Maharashtra tariff and Indian grid factor are overlays.
5. **Where do tariffs come from, and what is simplified?** Presets follow MERC Case 75 of 2025 for Maharashtra, TNERC Order 7 of 2026 for Tamil Nadu and the 2026 GERC HTP-I schedule for Gujarat. The MH preset omits the ₹0.81/kVAh wheeling charge and uses the April–September solar rebate for all months. It is not a utility bill; verify the current order and plant-specific charges.
6. **How does CBAM treat direct versus indirect emissions?** The illustrative steel comparison uses direct emissions and shows grid Scope 2 separately; the current card does not count Scope 2 in that comparison. Its shipped defaults are for example CN codes, not the exporter’s confirmed code and supplier values.
7. **What does the copilot do without an API key?** It runs locally with deterministic templates and keyword-based question routing over computed plant facts, in English or Roman-script Hinglish. It is not an LLM and does not calculate energy, tariff or carbon figures. An LLM key is optional; errors fall back to the offline answers.
8. **How would a real plant onboard?** Upload a regular 15-minute or hourly CSV with timestamps, kWh, production tonnes and either kVArh or power factor; diesel litres are optional. At least seven days are accepted, but a full year and validated meter, production and DG logs are better. Enter the plant/state tariff and monthly value added, then review data quality, assumptions and actual bills with the plant before acting.

## Five things never to overclaim

- Savings are modelled scenarios, not guaranteed savings.
- The Carbon Passport is not certified or independently verified.
- SHAP attribution is not physical root-cause proof.
- The CBAM card is not an official compliance calculation or liability.
- The demo has no verified real production-tonnage or diesel measurements.

## Pre-demo checklist

- **Servers:** backend responds at `http://127.0.0.1:8010/api/health` with `status: ok` and `demo_model_ready: true`; frontend is open at `http://127.0.0.1:5173`.
- **Real path:** use the normal frontend, not `npm run dev:mock`; open the URL without `?mock=1` (and ensure `VITE_USE_MOCK` is not set to `1`).
- **Sample:** click **Load sample plant**, wait for analysis, confirm MH is selected and 85 windows appear. No CSV is needed for the live demo.
- **PDF:** test **Download PDF** from `/passport` and confirm the browser allows the download.
- **Offline copilot:** `/api/copilot/status` may report `llm_configured: false`; that is expected. Keep the local servers running and test an Ask AI question without relying on an API key or external LLM.
