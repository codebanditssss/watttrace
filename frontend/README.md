# TonneTrace frontend

Per-tonne carbon and rupee-cost copilot for small Indian metal exporters. Zero hardware: one CSV of hourly meter data in, rupee + carbon waste windows out, with a lever simulator and a 1-page Carbon Passport PDF.

## Stack

- Vite 7 + React 19 + TypeScript, Tailwind CSS v4 (`@tailwindcss/vite`)
- shadcn/ui-style component layer in `src/components/ui/` (CVA variants + `cn()` from `src/lib/utils.ts`)
- Radix UI primitives for every interactive element: Dialog (SHAP sheet, Plant copilot), Slider, Select, Switch, Tooltip, Popover, Tabs, Collapsible
- lucide-react icons, framer-motion (route transitions, sheet slide-over, bar micro-animations, number tweening)
- echarts 5 (waste timeline), react-router-dom 7 (routes)
- Inter Variable + JetBrains Mono Variable (`@fontsource-variable/*`)

## Routes

`/` landing → `/plant` (upload) → `/waste` (KPIs + timeline + SHAP drawer) → `/fix` (savings and controls) → `/report` (consumption graphs + PDF) → `/passport` (certificate + CBAM + PDF). `/profile` provides optional device-local sign-in. Steps without an upload redirect to `/plant`; a previous upload is restored from `sessionStorage`.

## Theme

Light by default, with optional dark mode. Appearance settings offer Slate, Emerald and Amber accents, Plain/Grid/Dots textures, and Small/Default/Large text. Settings persist on this device. Semantic waste/savings colours remain distinct. No purple. Dense numbers use tabular JetBrains Mono (`.num`). Scrollbars are hidden globally.

The local profile is not server authentication. It stores the entered profile only in localStorage and does not protect API access or provide multi-user isolation.

## AI copilot

- `GET /api/copilot/status`, `GET /api/copilot/{upload_id}/brief`, `POST /api/copilot/{upload_id}/chat` (types in `src/api/types.ts`, methods in `src/api/client.ts`, deterministic mock equivalents in `src/api/mock.ts`).
- `src/components/Copilot.tsx`: the floating "Ask AI" action (shown once an upload exists, hidden on the landing page) and the fixed-size "Plant copilot" Radix dialog. Enter sends, Shift+Enter adds a line, Esc closes. Each answer is stored on the question it belongs to, so slow responses cannot land under another prompt; a repeated identical prompt is ignored while the first is in flight.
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

## Screenshots

Selected existing demo captures are published in [`../docs/images/`](../docs/images/).
The laptop's full `screenshots/` collection and generated PDFs are local-only and
excluded from Git.
