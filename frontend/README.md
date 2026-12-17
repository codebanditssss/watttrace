# Emvera frontend

Emvera turns 15-minute or hourly meter readings into an electricity waste timeline, savings scenarios, a consumption report and a one-page Carbon Passport. See the [quick start](../README.md#quick-start) for the full app.

## Stack

- Vite 7 + React 19 + TypeScript, Tailwind CSS v4 (`@tailwindcss/vite`)
- [Kumo UI](https://kumo-ui.com/) buttons, inputs, sliders and switches, with app-specific styles in `src/design.css`
- Radix UI dialogs, selects, tooltips, popovers, tabs and collapsibles
- Lucide icons, Framer Motion transitions and Lenis scrolling. Reduced motion uses native scrolling.
- ECharts 6 for waste and consumption graphs; React Router 7 with lazy-loaded analysis pages
- Three.js sculptures with locally rendered stills for browsers without WebGL, plus an optional ambient soundtrack
- Inter Variable, Instrument Serif and JetBrains Mono Variable

## Routes

| Route | Screen |
| --- | --- |
| `/` | Home, sample plant, sample report, upload and FAQ |
| `/plant` | Plant details, state tariff, hourly and 15-minute CSV templates and upload |
| `/waste` | Cost and carbon metrics, ranked events, SHAP explanations and AI investigation (`?investigate=1`) |
| `/fix` | Savings simulator, recommended changes and scenario saving |
| `/report` | Baseline graphs, peak hour, daily readings and PDF download |
| `/passport` | Carbon Passport, optional saved scenario, illustrative CBAM comparison and PDF |
| `/profile` | Optional profile stored in this browser |

The app uses the upload ID in `sessionStorage` to restore an analysis from the API. When no upload is available, protected workspace routes redirect to `/plant`.

## Theme

The home page has a **Night view** toggle and a separate sliders button for **Appearance settings**. In the workspace, use the header's sun or moon. Choose Ember, Forest or Amber; light or dark mode; Plain, Grid, Dots or Hatch; and Small, Default or Large text. `src/app/preferences.tsx` saves choices in `localStorage` and updates root attributes. The original `slate` and `emerald` storage values map to Ember and Forest. Canvas charts refresh when appearance changes.

The night lake, night transformer and gallery are optimized WebP renders generated with GMI Cloud. They are served locally; switching modes and rotating the Three.js sculptures do not call an image service.

The local profile is not server authentication. It stores the entered profile only in localStorage and does not protect API access or provide multi-user isolation.

## AI copilot

- `GET /api/copilot/status`, `GET /api/copilot/{upload_id}/brief`, `POST /api/copilot/{upload_id}/chat` (types in `src/api/types.ts`, methods in `src/api/client.ts`, deterministic mock equivalents in `src/api/mock.ts`).
- `src/components/Copilot.tsx`: the header's **Ask AI** action appears outside the landing page once a plant is loaded. Enter sends, Shift+Enter adds a line, Esc closes. Each answer stays with its question even if responses arrive out of order.
- The backend-written plant brief is the welcome content of the copilot panel, refreshed each time the panel opens. It used to be a card on `/waste`.
- Answers and the brief are rendered exactly as returned. The UI never computes or reformats a figure, and shows an "LLM" badge only when the response says `llm_used: true`.
- English/Hinglish is one preference (`lang` in `src/app/store.tsx`) shared by the fix actions, the brief and the copilot.

## Commands

Use Node 22.12 or newer in the Node 22 release line (`nvm use` from the repository
root). Install the locked dependencies with `npm ci` before running these commands.

```bash
npm run dev      # Vite dev on :5173, proxies /api to the backend on :8010
npm run build    # tsc --noEmit + vite build
npm run preview  # serve the production build
```

## Data sources

- Real backend (default): `http://127.0.0.1:8010` via the `/api` proxy.
- Mock mode: `?mock=1` in the URL (or `VITE_USE_MOCK=1`). The mock is code-split into its own chunk and is loaded only when mock mode is enabled, including in a production build.

Timestamps from the API are naive plant-local ISO strings; always parse/format them as UTC (`parseNaive` in `src/lib/format.ts`).

## Screenshots and sample data

[Desktop](../docs/images/emvera-home.png) · [Mobile](../docs/images/emvera-mobile.jpg) · [Consumption report](../docs/images/emvera-report.jpg)

The [hourly CSV](public/Emvera-template.csv) and [matching PDF](public/Emvera-example.pdf) are served from `public/`. Use the [example walkthrough](../README.md#reproduce-the-example-report) with the real backend to test both exports. Never put private plant data in `public/`.
