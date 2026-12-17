# TonneTrace

[![CI](https://github.com/codebanditssss/carbontrace/actions/workflows/ci.yml/badge.svg)](https://github.com/codebanditssss/carbontrace/actions/workflows/ci.yml)

**Find electricity waste. Compare rupee and carbon savings. Export a Carbon Passport.**

TonneTrace (formerly CarbonTrace) is a zero-hardware carbon and rupee-cost copilot for small Indian metal exporters. A plant uploads the interval data it already has (15-minute or hourly kWh, kVArh or power factor, DG diesel litres, tonnes produced) and gets:

- its tCO2 per tonne, split into Scope 1 (DG diesel) and Scope 2 (grid electricity), and its monthly energy bill under an editable state tariff;
- waste windows found by an XGBoost expected-load model, each priced in rupees and explained with SHAP ("Model attribution, not proven physical cause");
- a live what-if simulator with four levers (load shift into solar hours, power factor correction, DG cut, waste recovery) and bilingual fix cards;
- an illustrative CBAM default-versus-actual card using published India defaults and certificate-price inputs;
- a data-grounded AI plant copilot with an English/Hinglish brief and chat;
- a one-page Carbon Passport PDF and a separate consumption report with graphs and PDF export;
- three colour themes, light/dark mode, subtle textures and adjustable text size;
- an optional device-local profile, with no account required to use the app.

The project targets one goal only: SDG 9, Target 9.4, indicator 9.4.1 (CO2 emission per unit of value added). The app reports it as kg CO2 per lakh INR of value added.

> A local-first demonstration and decision-support tool, not a certified carbon
> accounting product, utility billing engine, or CBAM compliance service.

[Quick start](#quick-start) · [Data disclosure](#honest-data-disclosure) ·
[CSV format](#csv-template) · [Methodology](#how-the-numbers-are-computed) ·
[API](#api) · [Demo guide](DEMO.md)

## Preview

![CarbonTrace demo dashboard with electricity-use timeline and ranked waste windows](docs/images/dashboard.png)

*Existing project demo capture. Meter readings are from South Korea; Indian
tariffs are an overlay, and diesel and production are synthetic. These are model
estimates, not verified plant savings.*

## Quick start

You need **Python 3.11 recommended** (the local suite also passes on Python 3.9),
**Node 22.12+ within the Node 22 release line**, npm, and Make.
No API key, paid service, or new metering hardware is required.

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

Open **http://127.0.0.1:5173** and click **Load sample plant**. Follow
**Waste → Fix → Report → Passport** to inspect waste, adjust the four levers, and download
the report. The copilot works without an LLM key. See [DEMO.md](DEMO.md) for a
three-minute walkthrough.

Already have the folder on your laptop? Start there instead of cloning again.
The Makefile also uses `.tools/node/bin` when that existing local runtime is present;
that runtime is not committed to Git.

## Architecture

| Layer | Technology |
| --- | --- |
| Web app | React 19, TypeScript, Vite 7, Tailwind CSS 4, Radix UI |
| Charts and interaction | ECharts, Framer Motion |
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
    Scenarios --> Report["Carbon Passport PDF"]
    Scenarios --> Copilot["Grounded plant copilot"]
```

## Honest data disclosure

Read this before quoting any number from the demo.

- **The demo load profile is not an Indian plant.** The one-click demo uses the UCI Steel Industry Energy Consumption dataset (id 851, CC BY 4.0): 35,040 readings at 15-minute intervals from a steel plant in Gwangyang, South Korea, for 2018.
- **The Indian tariff and grid factor are an overlay.** The demo answers "what if this load profile ran in India", not "what an Indian plant emits".
- **Diesel and production in the demo are synthetic samples.** The dataset has no DG log and no production sheet, so both are generated with a fixed seed and labelled `SYNTHETIC SAMPLE` in the sample files and `Synthetic sample` in the UI.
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
frontend/         React + Vite routed app (landing, plant, waste, fix, passport)
research/         Real-data values, source links and exact quotations
docs/images/      Selected existing demo screenshots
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

Storage is deliberately small: three SQLite tables (`uploads`, `analysis_runs`, `simulations`) hold metadata and summaries, uploaded CSVs are kept under `backend/data/uploads/`, and interval frames and model artifacts live in an in-memory cache that is rebuilt from those files after a restart. There is no login and no external service is required.

The Carbon Passport PDF is drawn with **ReportLab**, without requiring a browser
or a system Pango installation.

## Verification

```bash
make check                 # backend suite, TypeScript check, production build
make test                  # backend only, with a temporary database
make typecheck             # frontend types only
make build                 # frontend types and production bundle
```

The local publication check on 17 December 2026 passed **180 backend tests** and
the frontend production build on this Mac (Python 3.9.6, Node 22.24.0).
The suite covers ingestion and invalid input, emissions, tariffs, simulation,
XGBoost/SHAP, PDF generation, copilot fallback, and saved-scenario grounding.
It includes real-module demo and CSV-upload API flows; it is not a browser test.
Vite currently reports a non-blocking large-bundle warning.

The first Ubuntu CI run exposed two Pandas 3 compatibility issues: timestamp
precision and row-order-dependent ties in load labels. Ingestion now explicitly
normalizes timestamps to nanoseconds, and categorical modes use a stable
lexicographic tie-breaker. The existing regression tests are unchanged.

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

Download it from the app or from `GET /api/template.csv` (`backend/data/carbontrace_template.csv`, 14 days of sample rows). One row per interval, at a regular 15-minute or 60-minute step, with at least 7 days of data.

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

Example:

```bash
curl -s -X POST -F preset=uci_demo http://127.0.0.1:8010/api/upload
curl -s -X POST http://127.0.0.1:8010/api/analyze/<upload_id>
curl -s -X POST -H 'Content-Type: application/json' \
  -d '{"state": "MH", "shift_pct": 0, "pf_target": 0.99, "dg_cut_pct": 50, "save": true}' \
  http://127.0.0.1:8010/api/simulate/<upload_id>
curl -s -o passport.pdf "http://127.0.0.1:8010/api/passport/<upload_id>/pdf?simulation_id=<simulation_id>"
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

Use **Appearance settings** in the bottom navigation for Slate, Emerald or Amber,
light/dark mode, Plain/Grid/Dots textures, and three text sizes. Preferences persist
on the device. **Local demo sign-in** saves a name, email and optional plant/role
on this device only. It is not secure authentication, cloud sync or API access control.

The separate **Report** page shows hourly, daily and tariff-zone consumption
graphs with range controls, plus a downloadable PDF. The Carbon Passport remains
a separate buyer-facing summary. Both exports are estimates, not certified reports.

- [CSV/template guide](docs/SAMPLE_DATA.md)
- [Sample pack and example reports](examples/README.md)
- [Example consumption PDF](examples/TonneTrace_Consumption_Report.pdf)

## Configuration and privacy

Set environment variables in the shell that starts the relevant server.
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
  outputs, trained models, uploaded CSVs, databases, and runtime PDFs. The deliberately
  published example report in `examples/` contains only disclosed demonstration data.
- Back up both the SQLite database and `backend/data/uploads/` if you need to
  preserve uploaded sessions; changing `CARBONTRACE_DB` does not move CSV storage.

## Protected free deployment

See [deployment instructions](docs/DEPLOYMENT.md). The root `render.yaml` defines
one **free** Docker web service, serving both frontend and API on one origin.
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

### Known dependency advisory

`npm audit` reports one moderate ECharts advisory,
[GHSA-fgmj-fm8m-jvvx](https://github.com/advisories/GHSA-fgmj-fm8m-jvvx).
It affects the **Lines** series' default tooltip formatter. TonneTrace registers
the distinct **Line** chart and supplies its own tooltip formatter, so it does not
use the reported vulnerable path. The dependency remains flagged; moving to
ECharts 6.1+ requires a major-version upgrade and chart regression verification.
Do not run `npm audit fix --force` blindly.

## Data attribution and licensing

The public meter dataset is **Steel Industry Energy Consumption**, by
Sathishkumar V E, Changsun Shin, and Yongyun Cho, distributed by UCI under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
See [data attribution and transformations](backend/data/README.md) and the
[dataset DOI](https://doi.org/10.24432/C52G8C).
The dataset's license is separate from the application source; no application
software license has been selected in this repository.

## Out of scope

No login or multi-tenant accounts, no hosted database and no deep-learning models. The analysis uses gradient-boosted (XGBoost) models with a robust z-score on the residual, plus an optional isolation forest.
