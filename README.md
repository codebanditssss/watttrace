# emvera

[![CI](https://github.com/codebanditssss/carbontrace/actions/workflows/ci.yml/badge.svg)](https://github.com/codebanditssss/carbontrace/actions/workflows/ci.yml)

**emvera** (*emission + environment*) helps small Indian metal exporters find when a factory uses more electricity than expected, estimate what that costs in rupees, and compare changes before putting them into practice. It uses existing meter and production records. No new hardware is required.

[Quick start](#quick-start) · [Sample CSV](frontend/public/Emvera-template.csv) · [Example report (PDF)](frontend/public/Emvera-example.pdf) · [Mobile preview](docs/images/emvera-mobile.jpg) · [API](#api)

![Emvera home page with a kinetic sculpture above the lake and options to explore a sample plant or upload readings](docs/images/emvera-home.png)

## What you can do

| Workspace | What to look for |
| --- | --- |
| **Plant** | Upload 15-minute or hourly meter readings and production data, then choose a state tariff. |
| **Waste** | Compare actual and expected use. Open a ranked waste window to see its estimated cost and the factors behind the model prediction. |
| **Simulator** | Test load shifting, power factor correction, lower diesel use and waste recovery. Compare monthly bills and emissions before and after each change. |
| **Report** | Explore hourly and daily consumption, tariff-zone shares and peak hours. Download a baseline consumption PDF. |
| **Passport** | Export a one-page Carbon Passport with Scope 1 and 2 emissions per tonne, an optional saved scenario and illustrative CBAM figures. |

Use **Ask AI** after loading a plant for a brief and answers in English or Hinglish. It works without an external AI service.

Emvera reports kg CO₂ per lakh INR of value added as a proxy for SDG 9.4.1. See [how the numbers are computed](#how-the-numbers-are-computed).

> **Estimates, not certified results.** The sample plant applies Indian tariffs to South Korean meter readings with synthetic diesel and production data. Model explanations are not proof of physical causes. See [data sources and limitations](#honest-data-disclosure) before quoting results.

## Quick start

Use **Python 3.11** (the CI version) or **3.12**, **Node 22.12 or later in the 22.x line**, npm and Make. No API key is required.

```bash
git clone https://github.com/codebanditssss/carbontrace.git
cd carbontrace
nvm use                    # optional: if you use nvm
make setup
```

On macOS, if XGBoost reports a missing `libomp.dylib`, run:

```bash
bash backend/scripts/fix_xgboost_libomp.sh
```

Optionally run `make pretrain` to prepare the demo model before startup.
Then use two terminals in the project root:

```bash
make backend               # terminal 1: API at http://127.0.0.1:8010
make frontend              # terminal 2: UI at http://127.0.0.1:5173
```

Open **http://127.0.0.1:5173**. Choose one of two starting points:

- **Explore sample plant** opens the built-in 2018 demo. Select a waste window or choose **AI investigation** to compare the costliest events. **Simulator** lets you change four controls, including waste recovery. Choose **Create Carbon Passport** to save the scenario and compare it with the baseline.
- **Upload CSV** lets you use your own data or [reproduce the example report](#reproduce-the-example-report) with a shorter seven-day dataset.

If a previous analysis is available, **Open workspace** resumes it. Choose **Plant** to load different data.

### Investigate recurring waste

From **Waste → AI investigation**, Emvera compares SHAP explanations for up to three events ranked by estimated cost. It looks for factors that recur among the two strongest positive contributions per event, breaking ties by total contribution. Open an event to inspect the model evidence, then check the suggestion against plant logs. No external AI key is required.

Try **25%**, **50%** or **75%** recovery to estimate the impact across **all** flagged events under the current tariff. The preview isolates waste recovery. **Use this plan in Simulator** replaces the unsaved slider settings and leaves other changes off.

Already have the folder on your laptop? Start there instead of cloning again.
The Makefile also uses `.tools/node/bin` when that existing local runtime is present;
that runtime is not committed to Git.

## Architecture

| Layer | Technology |
| --- | --- |
| Web app | React 19, TypeScript, Vite 7, Tailwind CSS 4, [Kumo UI](https://kumo-ui.com/) and Radix UI |
| Charts and interaction | ECharts 6, Three.js, Framer Motion and [Lenis](https://lenis.darkroom.engineering/) |
| API and persistence | FastAPI, Pydantic, SQLite, local CSV storage |
| Analysis | pandas, NumPy, XGBoost, scikit-learn, SHAP |
| Reports and copilot | ReportLab PDF, offline English/Hinglish answers, optional OpenAI-compatible LLM |

```mermaid
flowchart LR
    Input["Plant CSV or public demo"] --> API["FastAPI"]
    UI["React web app"] <-->|"/api via Vite proxy"| API
    API --> Store["SQLite and local files"]
    API --> Model["XGBoost and SHAP"]
    API --> Scenarios["Tariff, carbon and what-if engine"]
    Scenarios --> Report["Consumption report and Carbon Passport PDFs"]
    Scenarios --> Copilot["Grounded plant copilot"]
```

## Honest data disclosure

Read this before quoting any number from the demo.

- **The demo load profile is not an Indian plant.** The one-click demo uses the UCI Steel Industry Energy Consumption dataset (id 851, CC BY 4.0): 35,040 readings at 15-minute intervals from a steel plant in Gwangyang, South Korea, for 2018.
- **The Indian tariff and grid factor are an overlay.** The demo answers "what if this load profile ran in India", not "what an Indian plant emits".
- **Diesel and production in the demo are synthetic samples.** The dataset has no DG log or production sheet, so both are generated with a fixed seed.
- **The dataset's own CO2 column is ignored.** Emissions are computed as kWh x grid factor and litres x diesel factor.
- **Tariffs are simplified reference presets, not live rates.** Maharashtra, Tamil Nadu, and Gujarat presets include notes on omissions such as wheeling, FPPAS, seasonal rates and demand floors. The existing [research notes](research/real_data.md) record their source orders. Verify the current SERC order and your actual bill before relying on a rupee figure.
- **CBAM remains illustrative.** Configured India defaults are 4.91 tCO2/t for CN 7326 and 4.27 for qualifying rolled/continuous-cast CN 7207; the project's [source notes](research/final_verification.md) describe the classification qualifications and dated certificate-price/FX inputs. Replace them with the user's exact CN subheading and supplier data. Nothing here is a live price feed or a compliance calculation.
- **Every "after" number is a model estimate.** Expected kWh, waste windows, SHAP attributions and simulator results are estimates on the supplied data. The Carbon Passport is not a certified or verified statement.

Emission factors: grid 0.675 tCO2/MWh (CEA CO2 Baseline Database v22.0, FY2025-26 weighted average; FY2024-25 and FY2023-24 values are selectable) and diesel 2.68 kg CO2 per litre (IPCC 2006 defaults). Operating assumptions: 3.5 kWh per litre of DG diesel, Pune retail diesel at Rs 98.55 per litre (9 Dec 2026), 30.4375 days per month. All of these live in `backend/app/config.py`.

## Repository layout

```
backend/
  app/            FastAPI app, ingest, emissions, tariff, simulator, ML, fix cards, CBAM card, passport PDF
  data/           UCI raw CSV, upload template, sample diesel log and production sheet, uploads/, SQLite file
  models/         pretrained demo artifacts (written by `python -m app.pretrain`)
  scripts/        fix_xgboost_libomp.sh
  tests/          pytest suites
frontend/
  src/            React + Vite app, workspace routes, preferences and charts
  public/         Factory illustrations, hourly CSV template and example PDF
research/         Real-data values, source links and exact quotations
docs/images/      Emvera screenshots and earlier demo captures
.github/workflows/ GitHub Actions backend-test and frontend-build jobs
Makefile          Setup, development and verification commands
CONTRACT.md       module and HTTP contract used to build the app
DEMO.md           Guided demo, questions and limitations
QA.md             Historical acceptance report and current regression status
```

## Run the backend

For manual setup instead of Make, run these commands from the repository root.
Python 3.11 is recommended.

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# macOS only, if importing XGBoost fails with a missing libomp:
bash scripts/fix_xgboost_libomp.sh

# Train the demo model once so the demo opens instantly (writes models/demo_artifacts.joblib).
.venv/bin/python -m app.pretrain

.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8010
```

The backend listens on **port 8010**. On startup it creates the SQLite tables, makes sure the sample files exist and loads the pretrained demo model. If the pretrain step was skipped, the first start trains the model itself, which takes a few seconds longer.

- API docs: http://127.0.0.1:8010/docs
- Health check: `curl http://127.0.0.1:8010/api/health`
- `CARBONTRACE_DB=/path/to/file.db` moves the SQLite file (default `backend/data/carbontrace.db`).

Three SQLite tables (`uploads`, `analysis_runs`, `simulations`) hold metadata and summaries. Uploaded CSVs are kept under `backend/data/uploads/`. The backend rebuilds its in-memory cache from local files after a restart. The local development API does not require authentication. See [configuration and privacy](#configuration-and-privacy) for hosted access.

The Carbon Passport PDF is drawn with **ReportLab**, without requiring a browser
or a system Pango installation.

## Verification

```bash
make check                 # backend suite, TypeScript check, production build
make test                  # backend only, with a temporary database
make typecheck             # frontend types only
make build                 # frontend types and production bundle
```

The backend suite covers CSV validation, emissions, tariffs, simulation, XGBoost/SHAP, PDF generation, copilot fallback and saved scenarios. `make check` does not run a browser. To check the interface manually, follow the [example report walkthrough](#reproduce-the-example-report), change the chart range and download both PDFs.

[GitHub Actions](.github/workflows/ci.yml) installs dependencies on a clean Ubuntu
runner, pretrains the demo, runs backend tests on Python 3.11, and builds the
frontend on Node 22. It runs on pushes to `main` and pull requests.

## Run the frontend

Manual alternative to `make setup-frontend` and `make frontend`, from the root:

```bash
cd frontend
npm ci
npm run dev
```

Open http://127.0.0.1:5173. The dev server proxies `/api` to the backend at `http://127.0.0.1:8010`, so start the backend first. The UI routes are `/` (landing), `/plant`, `/waste`, `/fix`, `/report`, `/passport` and `/profile`; deep links restore the current upload when the backend still has it. `npm run build` type-checks and produces a production bundle. `npm run dev:mock` enables built-in demo responses, while the default mode uses the real backend.

## CSV template

Choose **Plant** to download a template. Use one row per interval, a consistent interval length and at least seven days of data.

| Template | Coverage | Intended use |
| --- | --- | --- |
| [Hourly CSV](frontend/public/Emvera-template.csv) | 7 days · 168 rows | Five columns for a first upload. This is the input for the [example PDF](frontend/public/Emvera-example.pdf). |
| [15-minute CSV](backend/data/carbontrace_template.csv) | 14 days · 1,344 rows | Includes power factor, shift and load type. Also available at `GET /api/template.csv`. |

### Reproduce the example report

1. Download the **Hourly CSV** above and select **Upload CSV** on the home page.
2. Enter **Example Steel Works (sample data)**, **Pune, Maharashtra**, **Steel forgings**, the **MH** tariff and **40** for monthly value added in ₹ lakh.
3. Drop the CSV into the upload area and choose **Upload and analyse**. Wait for the electricity chart to appear.
4. Open **Report**, choose **1W**, then expand **Daily readings** to compare actual and expected kWh for 2–8 November 2026. Select **Download PDF** for the baseline and daily chart.

This example uses its own sample data, not the one-click demo. The report normalises monthly totals; the graphs show recorded consumption for the selected period.

### Column reference

| Column | Required | Meaning |
| --- | --- | --- |
| `timestamp` | yes | Interval start in plant local time, for example `2025-04-01 00:15`. Day-first dates such as `01/04/2025 00:15` are also read. |
| `kwh` | yes | Grid energy metered in the interval. |
| `kvarh` | one of `kvarh` / `power_factor` | Lagging reactive energy in the interval. |
| `power_factor` | one of `kvarh` / `power_factor` | 0 to 1. Used to derive `kvarh` when that column is missing. |
| `diesel_litres` | no (default 0) | DG diesel burned in the interval. |
| `tonnes_produced` | yes | Output in the interval. The total must be greater than zero. |
| `shift` | no | Your shift label. If missing: A 06-14, B 14-22, C 22-06 from the hour. |
| `load_type` | no | `Light`, `Medium` or `Maximum`. If missing: inferred from the typical schedule (median kWh of each weekday/weekend time slot, split into terciles over the producing slots; idle slots are `Light`), never from an interval's own reading. |

An optional `kvarh_lead` column (leading reactive energy) is accepted. The upload also needs the plant's monthly value added in lakh INR, which feeds the SDG 9.4.1 proxy.

The upload is rejected with a list of plain-language reasons when a required column is missing, a value is negative or not a number, a timestamp cannot be parsed, the step is not 15 or 60 minutes, more than 10% of intervals are missing, the file covers fewer than 7 days, or there is no production. Smaller problems are fixed and reported as warnings: duplicate timestamps are dropped, and short gaps are filled (kWh and kVArh by linear interpolation, diesel and production as zero).

The sample DG log and production sheet behind the demo are available from `GET /api/samples/diesel_log` and `GET /api/samples/production_sheet`.

## How the numbers are computed

- Scope 1 (tCO2) = diesel litres x 2.68 / 1000. Scope 2 (tCO2) = kWh / 1000 x grid factor.
- tCO2 per tonne = (Scope 1 + Scope 2) / tonnes. Scope 1 and Scope 2 per tonne are always shown separately.
- kWh per tonne = (grid kWh + diesel litres x 3.5) / tonnes, so replacing DG power with grid power does not look like an efficiency gain.
- kg CO2 per lakh INR of value added = monthly tCO2 x 1000 / monthly value added in lakh.
- Monthly figures are period totals divided by the number of months (days / 30.4375).
- kVAh per interval = sqrt(kWh^2 + kVArh^2). The demand charge is levied on each calendar month's highest interval kVA.
- kVAh-billed presets (Maharashtra) charge the energy rate on kVAh, so poor power factor shows up as extra billed units. kWh-billed presets (Tamil Nadu, Gujarat) charge on kWh and apply a power factor penalty or rebate, pro rata to each month's average power factor.

Simulator levers:

1. **Load shift**: each day, the chosen share of `Maximum` load outside 10:00-16:00 moves into that day's 10:00-16:00 window. Moved load is scheduled into the lowest-loaded solar-window intervals first (the lowest intervals are raised to a common kWh level until the moved energy is placed), so it is not stacked on top of the day's existing peak. Total kWh and tonnes do not change. Peak kVA is recomputed, so a large shift can still raise the demand charge; the app shows that as it is.
2. **Power factor correction**: lagging kVArh is capped at the level implied by the target power factor (0.90 to 0.99).
3. **DG cut**: diesel falls by the chosen share and the avoided DG energy is drawn from the grid in the same intervals.
4. **Waste recovery**: inside flagged waste windows, the chosen share of the excess over the model's expected kWh is removed. Available after the analysis has been run. The "monthly waste" figures on the dashboard use the same per-interval excess, priced on the energy lines of the bill, so recovering 100% saves that amount on those lines; the lever's total can differ only by the change in demand charge.

## API

All paths are under `/api`. Errors have the shape `{"detail": {"message": "...", "errors": ["..."]}}` with 404 for unknown ids, 422 for validation problems and 409 when an analysis is needed first. The JSON shapes are specified in `CONTRACT.md`, section 6.

| Method and path | Purpose |
| --- | --- |
| `GET /api/health` | Liveness and whether the demo model is loaded. |
| `GET /api/tariffs` | The three illustrative tariff presets and the selectable grid factors. |
| `GET /api/template.csv` | The upload template. |
| `GET /api/samples/{name}` | Sample files; `name` is `diesel_log`, `production_sheet` or `tonnetrace_sample`. |
| `POST /api/upload` | Multipart form: `preset=uci_demo` or a CSV in `file`, plus `plant_name`, `location`, `product`, `state` (`MH`, `TN`, `GJ`) and `value_added_lakh_per_month` (required for CSV uploads). Returns the baseline. |
| `GET /api/uploads/{upload_id}` | Fetch an upload again. |
| `POST /api/analyze/{upload_id}` | Expected-load model, waste windows, KPIs, hourly and daily series. The demo uses the pretrained model; CSV uploads train live. |
| `GET /api/explain/{upload_id}/{window_id}` | SHAP waterfall for one waste window. |
| `POST /api/simulate/{upload_id}` | Before and after scenarios, per-lever savings, fix cards and the CBAM card. `save: true` stores the scenario and returns a `simulation_id`. |
| `GET /api/passport/{upload_id}` | Carbon Passport data; optional `simulation_id` and `cbam_year`. |
| `GET /api/passport/{upload_id}/pdf` | The same passport as a one-page PDF. |
| `GET /api/report/{upload_id}/pdf?state=MH` | Consumption report with baseline, bill and emissions; daily chart after analysis. |
| `GET /api/copilot/status` | Whether an external LLM is configured. |
| `GET /api/copilot/{upload_id}/brief` | English and Hinglish plant briefs grounded in computed results. |
| `POST /api/copilot/{upload_id}/chat` | Data-grounded copilot chat; body contains `message` and optional `language`. |

Example (local API, using Python 3 to read the returned IDs):

```bash
api=http://127.0.0.1:8010/api
upload_id=$(curl -fsS -F preset=uci_demo "$api/upload" |
  python3 -c 'import json, sys; print(json.load(sys.stdin)["upload_id"])')
curl -fsS -X POST "$api/analyze/$upload_id" -o analysis.json
simulation_id=$(curl -fsS -H 'Content-Type: application/json' \
  -d '{"state": "MH", "shift_pct": 0, "pf_target": 0.99, "dg_cut_pct": 50, "save": true}' \
  "$api/simulate/$upload_id" |
  python3 -c 'import json, sys; print(json.load(sys.stdin)["simulation_id"])')
curl -fsS -o passport.pdf "$api/passport/$upload_id/pdf?simulation_id=$simulation_id"
curl -fsS -o consumption.pdf "$api/report/$upload_id/pdf?state=MH"
```

## AI copilot

The copilot works offline by default: a deterministic engine answers from the baseline, analysis and simulation facts already computed by the backend, in English or Roman-script Hinglish. It never calculates energy, tariff or carbon figures itself. To use an OpenAI-compatible LLM instead, set `CARBONTRACE_LLM_API_KEY`, optionally `CARBONTRACE_LLM_BASE_URL` (default `https://api.openai.com/v1`) and `CARBONTRACE_LLM_MODEL` (default `gpt-4o-mini`). LLM errors and timeouts fall back to the offline engine, so the demo does not depend on a network service.

### GMI Cloud

Copy `backend/.env.example` to `backend/.env`, add your own `GMI_CLOUD_API_KEY`,
then restart with `make backend`. GMI takes precedence over the generic provider.
Defaults are `https://api.gmi-serving.com/v1` and
`deepseek-ai/DeepSeek-V3.1-Terminus`; override them with `GMI_CLOUD_BASE_URL`
and `GMI_CLOUD_MODEL`. The key stays on the backend, never in the browser bundle.
`GET /api/copilot/status` reports configuration, not provider availability.
Each chat response reports `llm_used`; `false` means the offline engine answered.

Provider reference: [GMI LLM API](https://docs.gmicloud.ai/inference-engine/api-reference/llm-api-reference).

## Appearance, profile and examples

Use **Night view** on the home page to change the lake, water and sculpture reflections together. The plant setup and workspace follow the same setting. Use the sliders on the home page or the sun or moon in the workspace header for **Appearance settings**. Choose **Ember**, **Forest** or **Amber**, switch between light and dark, pick **Plain**, **Grid**, **Dots** or **Hatch**, and set the text size to **Small**, **Default** or **Large**. Changes persist in this browser. The system's reduced-motion setting disables smooth scrolling and reduces animation.

**Log in** opens an optional local profile for a name, email, plant and role. The plant name prefills new uploads. Anyone using the same browser can view the profile. **Sign out** clears the profile, not the analysis or appearance settings. This is separate from the hosted site's access password.

![Emvera consumption report in Forest dark mode with hourly actual and expected use, daily totals and tariff-zone shares](docs/images/emvera-report.jpg)

**Report** shows the baseline even after changing simulator controls. The **1W**, **1M**, **3M** and **All** controls change the graphs and daily table, not the PDF period. For a before-and-after comparison, use **Create Carbon Passport** in **Simulator**.

- [CSV/template guide](docs/SAMPLE_DATA.md)
- [Emvera example consumption PDF](frontend/public/Emvera-example.pdf)
- [Additional sample files and earlier reports](examples/README.md)

## Configuration and privacy

Emvera was previously called WattTrace, TonneTrace and CarbonTrace. The repository name, environment variables, API paths and storage keys retain their existing names for compatibility. Set environment variables in the shell that starts the relevant server.
`make backend` also loads `backend/.env` when present. This file is ignored by Git.
Direct uvicorn commands require `--env-file .env` to load it.

| Variable | Default | Purpose |
| --- | --- | --- |
| `CARBONTRACE_DB` | `backend/data/carbontrace.db` | Backend SQLite path. |
| `CARBONTRACE_API` | `http://127.0.0.1:8010` | Backend target for the Vite proxy; set before starting Vite. |
| `VITE_USE_MOCK` | unset | `1` enables UI mock mode, not real analysis. |
| `GMI_CLOUD_API_KEY` | unset | Optional backend-only GMI credential; takes precedence. |
| `GMI_CLOUD_BASE_URL` | `https://api.gmi-serving.com/v1` | GMI OpenAI-compatible base URL. |
| `GMI_CLOUD_MODEL` | `deepseek-ai/DeepSeek-V3.1-Terminus` | GMI model identifier. |
| `CARBONTRACE_LLM_API_KEY` | unset | Optional backend-only LLM credential. |
| `CARBONTRACE_LLM_BASE_URL` | `https://api.openai.com/v1` | Optional OpenAI-compatible API base. |
| `CARBONTRACE_LLM_MODEL` | `gpt-4o-mini` | Optional model name. |

- Development servers bind to loopback and have no authentication. Do not expose
  `app.main:app` directly to the internet. The deployment entry point
  `app.deploy:app` requires server-side HTTP Basic authentication over HTTPS.
  This is shared access for one trusted group, not separate user accounts or tenant isolation.
- The default offline flow processes data locally. Enabling an external LLM sends
  computed plant facts and questions to that provider; get permission first.
- Never put API keys in `VITE_*` variables: those values can enter browser bundles.
- `.gitignore` excludes credentials, virtual environments, dependencies, build
  outputs, trained models, uploaded CSVs, databases, and runtime PDFs. Only publish
  demonstration data in `frontend/public/` or `examples/`.
- Back up both the SQLite database and `backend/data/uploads/` if you need to
  preserve uploaded sessions; changing `CARBONTRACE_DB` does not move CSV storage.

## Protected free deployment

See [deployment instructions](docs/DEPLOYMENT.md). The root [Render blueprint](render.yaml) defines
one **free** Docker web service, serving both frontend and API on one origin.
Automatic deployment is off. After a push to `main`, deploy the desired commit manually in Render.
Render generates a random access password. Every page, API route and static asset
requires it; only the minimal `/healthz` probe is public. Missing credentials
prevent the deployment entry point from starting.

Free Render hosting sleeps after inactivity and loses uploads, SQLite sessions
and saved simulations on sleep/restart/redeploy. Download reports before leaving.
It is a temporary shared workspace, not durable production storage. The optional
device-local profile does not replace the server access password.

## Troubleshooting

| Problem | Check |
| --- | --- |
| `node` or `npm` not found | Install/use Node 22.12+ in the 22.x line, or use the laptop's existing runtime through Make. |
| Missing `libomp.dylib` on macOS | Run `bash backend/scripts/fix_xgboost_libomp.sh`; it uses scikit-learn's bundled OpenMP library. |
| UI cannot reach the API | Check `curl http://127.0.0.1:8010/api/health` and the `CARBONTRACE_API` proxy target. |
| Port already in use | Reuse the existing server instead of starting another copy. Defaults are 8010 and 5173. |
| First launch is slower | The ignored demo model is trained locally when no artifact exists; run `make pretrain` first. |
| Copilot says no LLM is configured | Expected: English/Hinglish offline answers need no key. |

## Data attribution and licensing

The public meter dataset is **Steel Industry Energy Consumption**, by
Sathishkumar V E, Changsun Shin, and Yongyun Cho, distributed by UCI under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
See [data attribution and transformations](backend/data/README.md) and the
[dataset DOI](https://doi.org/10.24432/C52G8C).
The dataset's license is separate from the application source; no application
software license has been selected in this repository.

## Out of scope

No individual server accounts, tenant isolation, hosted database or deep-learning models. The analysis uses gradient-boosted (XGBoost) models with a robust z-score on the residual, plus an optional isolation forest.
