/**
 * Mock backend for building the UI before the real API exists. Every response follows the
 * contract shapes in ./types. The fixture is a deterministic synthetic year of hourly data and
 * the simulator really recomputes the bill on it, so slider changes produce coherent numbers.
 */
import { ApiError } from './client';
import type { Api, PassportQuery } from './client';
import type {
  AnalyzeRequest,
  AnalyzeResponse,
  Baseline,
  CbamCard,
  CbamInputs,
  CopilotBrief,
  CopilotChatRequest,
  CopilotChatResponse,
  ExplainResponse,
  FixCard,
  LeverSavings,
  PassportData,
  Scenario,
  ShapContribution,
  SimulateRequest,
  SimulateResponse,
  StateCode,
  TariffPreset,
  TariffsResponse,
  TodZone,
  UploadFields,
  UploadResponse,
  WasteWindow,
} from './types';

const HOUR_MS = 3_600_000;
const T0 = Date.UTC(2018, 0, 1);
const DAYS = 365;
const N = DAYS * 24;
const DAYS_PER_MONTH = 30.4375;
const MONTHS = DAYS / DAYS_PER_MONTH;
const GRID_EF = 0.675;
const DIESEL_EF = 2.68;
const DG_KWH_PER_L = 3.5;
const DIESEL_PRICE = 92;
const SOLAR_START = 10;
const SOLAR_END = 16;
const TARGET = { kwh: 80024, tonnes: 102, diesel: 912 };
const TARIFF_NOTE = 'Illustrative tariff preset, verify against the current SERC tariff order';
const GRID_SOURCE = 'CEA CO2 Baseline Database v22.0 (FY2025-26 weighted average)';
const DIESEL_SOURCE =
  'IPCC 2006 Guidelines defaults for gas/diesel oil (74.1 kg CO2/GJ, NCV 43 GJ/t, density ~0.84 kg/L)';
const DEMO_NOTES = [
  'Load profile: UCI Steel Industry Energy Consumption dataset (id 851, CC BY 4.0), 35,040 readings at 15-minute intervals from a steel plant in Gwangyang, South Korea.',
  "The Indian tariff and the CEA grid factor are an overlay: 'if this load profile ran in India'.",
  'The diesel log and production sheet are labelled synthetic samples, not measurements.',
  "The dataset's own CO2 column is ignored; emissions are computed as kWh x grid factor.",
];
const CBAM_DEFAULTS = { default_tco2_per_t: 2.6, precursor_tco2_per_t: 2.1, ets_price_eur: 75, eur_inr: 100 };
const CBAM_MARKUPS: Record<number, number> = { 2026: 10, 2027: 20, 2028: 30 };

const iso = (ms: number) => new Date(ms).toISOString().slice(0, 19);
const r0 = (n: number) => Math.round(n);
const r1 = (n: number) => Math.round(n * 10) / 10;
const r2 = (n: number) => Math.round(n * 100) / 100;
const r4 = (n: number) => Math.round(n * 10000) / 10000;
const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n));
const rs = (n: number) => `Rs ${new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 }).format(Math.round(n))}`;

function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function delay(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('Aborted', 'AbortError'));
      return;
    }
    const t = setTimeout(resolve, ms);
    signal?.addEventListener('abort', () => {
      clearTimeout(t);
      reject(new DOMException('Aborted', 'AbortError'));
    });
  });
}

// ---------------------------------------------------------------------------------------------
// Tariffs
// ---------------------------------------------------------------------------------------------

const TARIFFS: Record<StateCode, TariffPreset> = {
  MH: {
    state: 'MH',
    name: 'Maharashtra HT Industrial',
    discom: 'MSEDCL',
    billing_basis: 'kVAh',
    energy_rate_inr: 8.6,
    demand_charge_inr_per_kva: 583,
    tod: [
      { zone: 'normal', label: 'Normal', start_hour: 0, end_hour: 9, adj_pct: 0 },
      { zone: 'solar', label: 'Solar hours', start_hour: 9, end_hour: 17, adj_pct: -15 },
      { zone: 'peak', label: 'Evening peak', start_hour: 17, end_hour: 24, adj_pct: 20 },
    ],
    pf: { penalty_below: null, penalty_pct_per_point: 0, incentive_above: null, incentive_pct_per_point: 0 },
    note: TARIFF_NOTE,
  },
  TN: {
    state: 'TN',
    name: 'Tamil Nadu HT Industrial',
    discom: 'TANGEDCO',
    billing_basis: 'kWh',
    energy_rate_inr: 7.25,
    demand_charge_inr_per_kva: 608,
    tod: [
      { zone: 'night', label: 'Night', start_hour: 0, end_hour: 5, adj_pct: -5 },
      { zone: 'normal', label: 'Normal', start_hour: 5, end_hour: 6, adj_pct: 0 },
      { zone: 'peak', label: 'Morning peak', start_hour: 6, end_hour: 10, adj_pct: 20 },
      { zone: 'solar', label: 'Solar hours', start_hour: 10, end_hour: 16, adj_pct: -10 },
      { zone: 'normal', label: 'Normal', start_hour: 16, end_hour: 18, adj_pct: 0 },
      { zone: 'peak', label: 'Evening peak', start_hour: 18, end_hour: 22, adj_pct: 20 },
      { zone: 'night', label: 'Night', start_hour: 22, end_hour: 24, adj_pct: -5 },
    ],
    pf: { penalty_below: 0.9, penalty_pct_per_point: 1, incentive_above: null, incentive_pct_per_point: 0 },
    note: TARIFF_NOTE,
  },
  GJ: {
    state: 'GJ',
    name: 'Gujarat HTP-I',
    discom: 'DGVCL / MGVCL / PGVCL / UGVCL',
    billing_basis: 'kWh',
    energy_rate_inr: 7.2,
    demand_charge_inr_per_kva: 475,
    tod: [
      { zone: 'night', label: 'Night', start_hour: 0, end_hour: 6, adj_pct: -6 },
      { zone: 'normal', label: 'Normal', start_hour: 6, end_hour: 7, adj_pct: 0 },
      { zone: 'peak', label: 'Morning peak', start_hour: 7, end_hour: 11, adj_pct: 12 },
      { zone: 'solar', label: 'Solar hours', start_hour: 11, end_hour: 16, adj_pct: -10 },
      { zone: 'normal', label: 'Normal', start_hour: 16, end_hour: 18, adj_pct: 0 },
      { zone: 'peak', label: 'Evening peak', start_hour: 18, end_hour: 22, adj_pct: 12 },
      { zone: 'night', label: 'Night', start_hour: 22, end_hour: 24, adj_pct: -6 },
    ],
    pf: { penalty_below: 0.9, penalty_pct_per_point: 1, incentive_above: 0.95, incentive_pct_per_point: 0.5 },
    note: TARIFF_NOTE,
  },
};

function getTariff(state: string, overrides?: Partial<TariffPreset>): TariffPreset {
  const base = TARIFFS[(state as StateCode) in TARIFFS ? (state as StateCode) : 'MH'];
  return { ...base, ...(overrides ?? {}), state: base.state };
}

function hourTable(tariff: TariffPreset): { adj: number[]; zone: TodZone[] } {
  const adj = new Array<number>(24).fill(0);
  const zone = new Array<TodZone>(24).fill('normal');
  for (const w of tariff.tod) {
    for (let h = 0; h < 24; h++) {
      const inside = w.start_hour <= w.end_hour ? h >= w.start_hour && h < w.end_hour : h >= w.start_hour || h < w.end_hour;
      if (inside) {
        adj[h] = w.adj_pct;
        zone[h] = w.zone;
      }
    }
  }
  return { adj, zone };
}

// ---------------------------------------------------------------------------------------------
// Synthetic plant year
// ---------------------------------------------------------------------------------------------

type Kind = 'night' | 'peak' | 'weekend' | 'startup' | 'midday';

interface RawWindow {
  s: number;
  e: number;
  kind: Kind;
}

interface PlantData {
  actual: Float64Array;
  expected: Float64Array;
  kvarh: Float64Array;
  pf: Float64Array;
  diesel: Float64Array;
  loadType: Uint8Array;
  isWaste: Uint8Array;
  month: Uint8Array;
  windows: RawWindow[];
  sigma: number;
  totalTonnes: number;
}

const WEEKDAY_PROFILE = [
  28, 28, 28, 28, 28, 30, 55, 120, 185, 205, 175, 170, 120, 165, 180, 190, 235, 255, 260, 245, 200, 120, 45, 32,
];
const HOLIDAYS = new Set([0, 25, 120, 226, 274, 310, 311, 358]);
const LOAD_TYPES = ['Light', 'Medium', 'Maximum'];
const DOW_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

let plantCache: PlantData | null = null;

function getPlant(): PlantData {
  if (plantCache) return plantCache;
  const rnd = mulberry32(851);
  const gauss = () => {
    let u = 0;
    let v = 0;
    while (u === 0) u = rnd();
    while (v === 0) v = rnd();
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
  };
  const int = (n: number) => Math.floor(rnd() * n);

  const truth = new Float64Array(N);
  const actual = new Float64Array(N);
  const expected = new Float64Array(N);
  const pf = new Float64Array(N);
  const diesel = new Float64Array(N);
  const tonnes = new Float64Array(N);
  const loadType = new Uint8Array(N);
  const isWaste = new Uint8Array(N);
  const month = new Uint8Array(N);

  const isWorkday = (d: number) => d % 7 <= 4 && !HOLIDAYS.has(d);

  for (let d = 0; d < DAYS; d++) {
    const dow = d % 7; // 2018-01-01 is a Monday
    const season = 1 + 0.05 * Math.sin((d / DAYS) * 2 * Math.PI - 0.6);
    const dayFactor = clamp(1 + 0.045 * gauss(), 0.88, 1.12);
    const m = new Date(T0 + d * 24 * HOUR_MS).getUTCMonth();
    for (let h = 0; h < 24; h++) {
      const i = d * 24 + h;
      month[i] = m;
      let nominal: number;
      if (HOLIDAYS.has(d) || dow === 6) nominal = 28 + (h >= 8 && h < 18 ? 4 : 0);
      else if (dow === 5) nominal = h < 14 ? Math.max(28, WEEKDAY_PROFILE[h] * 0.62) : h === 14 ? 45 : 30;
      else nominal = WEEKDAY_PROFILE[h];
      const lt = nominal >= 185 ? 2 : nominal >= 50 ? 1 : 0;
      loadType[i] = lt;
      const p = nominal * (lt === 0 ? 1 : season * dayFactor);
      truth[i] = p;
      expected[i] = Math.max(2, p * (1 + 0.03 * gauss()));
      actual[i] = Math.max(2, p * (1 + 0.05 * gauss()));
      const basePf = lt === 2 ? 0.845 : lt === 1 ? 0.79 : 0.63;
      pf[i] = clamp(basePf + 0.03 * gauss(), 0.45, 0.97);
      if (lt >= 1) tonnes[i] = p;
    }
  }

  // Waste windows: spread through the year plus a cluster in March so one month stands out.
  const plan: { day: number; kind: Kind }[] = [];
  const pickKind = (): Kind => {
    const x = rnd();
    return x < 0.34 ? 'night' : x < 0.6 ? 'peak' : x < 0.76 ? 'weekend' : x < 0.9 ? 'startup' : 'midday';
  };
  for (let k = 0; k < 54; k++) plan.push({ day: Math.floor(((k + rnd()) * DAYS) / 54), kind: pickKind() });
  for (let k = 0; k < 10; k++) plan.push({ day: 62 + int(26), kind: rnd() < 0.6 ? 'night' : 'peak' });

  const windows: RawWindow[] = [];
  for (const item of plan) {
    let d = item.day;
    if (item.kind === 'weekend') while (d % 7 !== 6) d++;
    else while (d < DAYS && !isWorkday(d)) d++;
    if (d >= DAYS - 1) continue;
    let startH = 0;
    let dur = 0;
    let level = 0;
    let mult = 0;
    switch (item.kind) {
      case 'night':
        startH = 22 + int(2);
        dur = 5 + int(4);
        level = 55 + rnd() * 60;
        break;
      case 'peak':
        startH = 17 + int(2);
        dur = 2 + int(3);
        mult = 0.2 + rnd() * 0.14;
        break;
      case 'weekend':
        startH = 7 + int(4);
        dur = 5 + int(5);
        level = 50 + rnd() * 55;
        break;
      case 'startup':
        startH = 4 + int(2);
        dur = 2 + int(2);
        level = 70 + rnd() * 50;
        break;
      case 'midday':
        startH = 11 + int(2);
        dur = 2 + int(2);
        mult = 0.28 + rnd() * 0.17;
        break;
    }
    const s = d * 24 + startH;
    const e = s + dur;
    if (e >= N) continue;
    let clash = false;
    for (let i = Math.max(0, s - 3); i < Math.min(N, e + 3); i++) if (isWaste[i]) clash = true;
    if (clash) continue;
    for (let i = s; i < e; i++) {
      const bump = (mult > 0 ? truth[i] * mult : level) * (0.85 + 0.3 * rnd());
      actual[i] += bump;
      isWaste[i] = 1;
      pf[i] = clamp(pf[i] - 0.07, 0.4, 0.97);
    }
    windows.push({ s, e, kind: item.kind });
  }
  windows.sort((a, b) => a.s - b.s);

  // Scale energy to the demo plant's monthly totals.
  let sum = 0;
  for (let i = 0; i < N; i++) sum += actual[i];
  const f = (TARGET.kwh * MONTHS) / sum;
  for (let i = 0; i < N; i++) {
    actual[i] *= f;
    expected[i] *= f;
    truth[i] *= f;
  }

  // Calibrate the energy-weighted power factor to 0.806.
  for (let pass = 0; pass < 8; pass++) {
    let k = 0;
    let s = 0;
    for (let i = 0; i < N; i++) {
      k += actual[i];
      s += actual[i] / pf[i];
    }
    const shift = 0.806 - k / s;
    for (let i = 0; i < N; i++) pf[i] = clamp(pf[i] + shift, 0.4, 0.985);
  }
  const kvarh = new Float64Array(N);
  for (let i = 0; i < N; i++) kvarh[i] = actual[i] * Math.tan(Math.acos(pf[i]));

  // Diesel generator events during working hours.
  for (let k = 0; k < 115; k++) {
    let d = int(DAYS);
    while (d < DAYS && !isWorkday(d)) d++;
    if (d >= DAYS) continue;
    const startH = 9 + int(9);
    const dur = 2 + int(3);
    const rate = 25 + rnd() * 15;
    for (let h = startH; h < Math.min(24, startH + dur); h++) diesel[d * 24 + h] += rate;
  }
  let dSum = 0;
  let tSum = 0;
  for (let i = 0; i < N; i++) {
    dSum += diesel[i];
    tSum += tonnes[i];
  }
  const df = (TARGET.diesel * MONTHS) / dSum;
  for (let i = 0; i < N; i++) diesel[i] *= df;
  void tSum;

  let n = 0;
  let ss = 0;
  for (let i = 0; i < N; i++) {
    if (isWaste[i]) continue;
    const r = actual[i] - expected[i];
    ss += r * r;
    n++;
  }

  plantCache = {
    actual,
    expected,
    kvarh,
    pf,
    diesel,
    loadType,
    isWaste,
    month,
    windows,
    sigma: Math.sqrt(ss / Math.max(1, n)),
    totalTonnes: TARGET.tonnes * MONTHS,
  };
  return plantCache;
}

// ---------------------------------------------------------------------------------------------
// Billing, emissions and the lever simulator
// ---------------------------------------------------------------------------------------------

interface Hours {
  kwh: Float64Array;
  kvarh: Float64Array;
  diesel: Float64Array;
}

interface Levers {
  shift_pct: number;
  pf_target: number | null;
  dg_cut_pct: number;
  waste_recovery_pct: number;
}

const NO_LEVERS: Levers = { shift_pct: 0, pf_target: null, dg_cut_pct: 0, waste_recovery_pct: 0 };

function applyLevers(p: PlantData, lv: Levers): Hours {
  const kwh = Float64Array.from(p.actual);
  const kvarh = Float64Array.from(p.kvarh);
  const diesel = Float64Array.from(p.diesel);

  if (lv.waste_recovery_pct > 0) {
    const f = lv.waste_recovery_pct / 100;
    for (let i = 0; i < N; i++) {
      if (!p.isWaste[i]) continue;
      const cut = f * Math.max(p.actual[i] - p.expected[i], 0);
      const ratio = kvarh[i] / kwh[i];
      kwh[i] -= cut;
      kvarh[i] = kwh[i] * ratio;
    }
  }
  if (lv.shift_pct > 0) {
    const f = lv.shift_pct / 100;
    const slots = SOLAR_END - SOLAR_START;
    for (let d = 0; d < DAYS; d++) {
      let moved = 0;
      let movedQ = 0;
      for (let h = 0; h < 24; h++) {
        if (h >= SOLAR_START && h < SOLAR_END) continue;
        const i = d * 24 + h;
        if (p.loadType[i] !== 2) continue;
        const m = kwh[i] * f;
        const q = kvarh[i] * f;
        kwh[i] -= m;
        kvarh[i] -= q;
        moved += m;
        movedQ += q;
      }
      if (moved === 0) continue;
      for (let h = SOLAR_START; h < SOLAR_END; h++) {
        kwh[d * 24 + h] += moved / slots;
        kvarh[d * 24 + h] += movedQ / slots;
      }
    }
  }
  if (lv.dg_cut_pct > 0) {
    const f = lv.dg_cut_pct / 100;
    for (let i = 0; i < N; i++) {
      if (diesel[i] <= 0) continue;
      const avoided = diesel[i] * f;
      diesel[i] -= avoided;
      const add = avoided * DG_KWH_PER_L;
      const ratio = kwh[i] > 0 ? kvarh[i] / kwh[i] : 0.6;
      kwh[i] += add;
      kvarh[i] += add * ratio;
    }
  }
  if (lv.pf_target != null) {
    const cap = Math.tan(Math.acos(clamp(lv.pf_target, 0.5, 0.999)));
    for (let i = 0; i < N; i++) kvarh[i] = Math.min(kvarh[i], kwh[i] * cap);
  }
  return { kwh, kvarh, diesel };
}

function scenario(p: PlantData, h: Hours, tariff: TariffPreset, va: number, gridEf: number): Scenario {
  const { adj } = hourTable(tariff);
  const rate = tariff.energy_rate_inr;
  const perKvah = tariff.billing_basis === 'kVAh';
  let kwh = 0;
  let kvah = 0;
  let energy = 0;
  let tod = 0;
  let kvahExtra = 0;
  let litres = 0;
  let peak = 0;
  const monthPeak = new Float64Array(12);
  for (let i = 0; i < N; i++) {
    const k = h.kwh[i];
    const s = Math.hypot(k, h.kvarh[i]);
    kwh += k;
    kvah += s;
    litres += h.diesel[i];
    energy += k * rate;
    if (perKvah) kvahExtra += (s - k) * rate;
    tod += (perKvah ? s : k) * rate * (adj[i % 24] / 100);
    if (s > monthPeak[p.month[i]]) monthPeak[p.month[i]] = s;
    if (s > peak) peak = s;
  }
  const avgPf = kwh / kvah;
  let pfLine = kvahExtra;
  if (!perKvah) {
    pfLine = 0;
    const { penalty_below, penalty_pct_per_point, incentive_above, incentive_pct_per_point } = tariff.pf;
    if (penalty_below != null && avgPf < penalty_below) {
      pfLine = energy * (penalty_pct_per_point / 100) * Math.round((penalty_below - avgPf) * 100);
    } else if (incentive_above != null && avgPf > incentive_above) {
      pfLine = -energy * (incentive_pct_per_point / 100) * Math.round((avgPf - incentive_above) * 100);
    }
  }
  let demandKva = 0;
  for (let m = 0; m < 12; m++) demandKva += monthPeak[m] / 12;

  const breakdown = {
    energy_inr: r0(energy / MONTHS),
    tod_adjustment_inr: r0(tod / MONTHS),
    pf_or_kvah_inr: r0(pfLine / MONTHS),
    demand_inr: r0(demandKva * tariff.demand_charge_inr_per_kva),
    diesel_inr: r0((litres / MONTHS) * DIESEL_PRICE),
  };
  const scope1 = (litres * DIESEL_EF) / 1000;
  const scope2 = (kwh / 1000) * gridEf;
  const monthlyTco2 = (scope1 + scope2) / MONTHS;
  return {
    monthly_cost_inr:
      breakdown.energy_inr +
      breakdown.tod_adjustment_inr +
      breakdown.pf_or_kvah_inr +
      breakdown.demand_inr +
      breakdown.diesel_inr,
    cost_breakdown: breakdown,
    monthly_kwh: r1(kwh / MONTHS),
    monthly_kvah: r1(kvah / MONTHS),
    avg_power_factor: r4(avgPf),
    peak_kva: r1(peak),
    monthly_diesel_litres: r1(litres / MONTHS),
    kwh_per_tonne: r4((kwh + litres * DG_KWH_PER_L) / p.totalTonnes),
    scope1_tco2_per_tonne: r4(scope1 / p.totalTonnes),
    scope2_tco2_per_tonne: r4(scope2 / p.totalTonnes),
    tco2_per_tonne: r4((scope1 + scope2) / p.totalTonnes),
    monthly_scope1_tco2: r4(scope1 / MONTHS),
    monthly_scope2_tco2: r4(scope2 / MONTHS),
    monthly_tco2: r4(monthlyTco2),
    kgco2_per_lakh_va: r4((monthlyTco2 * 1000) / va),
  };
}

function baselineOf(p: PlantData, va: number): Baseline {
  const s = scenario(p, applyLevers(p, NO_LEVERS), TARIFFS.MH, va, GRID_EF);
  return {
    total_kwh: r1(s.monthly_kwh * MONTHS),
    total_tonnes: r1(p.totalTonnes),
    total_diesel_litres: r1(s.monthly_diesel_litres * MONTHS),
    monthly: {
      kwh: s.monthly_kwh,
      tonnes: r4(p.totalTonnes / MONTHS),
      diesel_litres: s.monthly_diesel_litres,
      scope1_tco2: s.monthly_scope1_tco2,
      scope2_tco2: s.monthly_scope2_tco2,
      total_tco2: s.monthly_tco2,
    },
    kwh_per_tonne: s.kwh_per_tonne,
    scope1_tco2_per_tonne: s.scope1_tco2_per_tonne,
    scope2_tco2_per_tonne: s.scope2_tco2_per_tonne,
    tco2_per_tonne: s.tco2_per_tonne,
    kgco2_per_lakh_va: s.kgco2_per_lakh_va,
    avg_power_factor: s.avg_power_factor,
  };
}

// ---------------------------------------------------------------------------------------------
// Waste windows and explanations
// ---------------------------------------------------------------------------------------------

function modeOf(values: number[]): number {
  const counts = new Map<number, number>();
  let best = values[0];
  let bestN = 0;
  for (const v of values) {
    const c = (counts.get(v) ?? 0) + 1;
    counts.set(v, c);
    if (c > bestN) {
      best = v;
      bestN = c;
    }
  }
  return best;
}

function shiftOfHour(h: number): string {
  return h >= 6 && h < 14 ? 'A' : h >= 14 && h < 22 ? 'B' : 'C';
}

function headlineOf(kind: Kind, ratio: number, pct: number, dur: number): string {
  switch (kind) {
    case 'night':
      return `Night idle load at ${r1(ratio)}x expected for ${dur} h`;
    case 'weekend':
      return `Sunday base load ${r0(pct)}% above expected for ${dur} h`;
    case 'peak':
      return `Evening peak overshoot, ${r0(pct)}% above expected`;
    case 'startup':
      return `Early start-up surge before shift A, ${r1(ratio)}x expected`;
    case 'midday':
      return `Midday overshoot at Maximum load, ${r0(pct)}% above expected`;
  }
}

function buildWindows(p: PlantData, tariff: TariffPreset, gridEf: number): WasteWindow[] {
  const { adj, zone } = hourTable(tariff);
  const perKvah = tariff.billing_basis === 'kVAh';
  return p.windows.map((w, id) => {
    let actual = 0;
    let expected = 0;
    let excess = 0;
    let money = 0;
    let peakZ = 0;
    const lts: number[] = [];
    const shifts: number[] = [];
    const zones: number[] = [];
    const zoneNames: TodZone[] = ['solar', 'peak', 'normal', 'night'];
    for (let i = w.s; i < w.e; i++) {
      const h = i % 24;
      const ex = Math.max(p.actual[i] - p.expected[i], 0);
      actual += p.actual[i];
      expected += p.expected[i];
      excess += ex;
      money += ex * tariff.energy_rate_inr * (1 + adj[h] / 100) * (perKvah ? 1 / p.pf[i] : 1);
      peakZ = Math.max(peakZ, (p.actual[i] - p.expected[i]) / p.sigma);
      lts.push(p.loadType[i]);
      shifts.push(['A', 'B', 'C'].indexOf(shiftOfHour(h)));
      zones.push(zoneNames.indexOf(zone[h]));
    }
    const dur = w.e - w.s;
    const pct = (excess / expected) * 100;
    return {
      window_id: id,
      start: iso(T0 + w.s * HOUR_MS),
      end: iso(T0 + w.e * HOUR_MS),
      duration_hours: dur,
      actual_kwh: r1(actual),
      expected_kwh: r1(expected),
      excess_kwh: r1(excess),
      excess_pct: r1(pct),
      peak_z: r2(peakZ),
      load_type: LOAD_TYPES[modeOf(lts)],
      shift: ['A', 'B', 'C'][modeOf(shifts)],
      headline: headlineOf(w.kind, actual / expected, pct, dur),
      tod_zone: zoneNames[modeOf(zones)],
      excess_inr: r0(money),
      excess_kgco2: r1(excess * gridEf),
    };
  });
}

const FEATURE_LABELS: Record<string, string> = {
  hour: 'Hour of day',
  load_type: 'Load type',
  shift: 'Shift',
  day_of_week: 'Day of week',
  kvarh_lag: 'Lagging reactive energy',
  power_factor: 'Power factor',
  kwh_lag_1h: 'Consumption in the previous hour',
  kwh_roll_24h: '24-hour rolling average load',
  other: 'All other features',
};

const EXPLAIN_TEMPLATES: Record<Kind, { down: [string, number][]; up: [string, number][] }> = {
  night: {
    down: [['hour', 0.52], ['load_type', 0.2], ['shift', 0.07]],
    up: [['kvarh_lag', 0.4], ['kwh_lag_1h', 0.32], ['kwh_roll_24h', 0.11], ['power_factor', 0.1], ['other', 0.07]],
  },
  weekend: {
    down: [['day_of_week', 0.5], ['load_type', 0.24]],
    up: [['kvarh_lag', 0.4], ['kwh_lag_1h', 0.29], ['hour', 0.14], ['power_factor', 0.1], ['other', 0.07]],
  },
  peak: {
    down: [['kwh_roll_24h', 0.06]],
    up: [['load_type', 0.3], ['hour', 0.25], ['kvarh_lag', 0.2], ['kwh_lag_1h', 0.14], ['shift', 0.06], ['other', 0.05]],
  },
  startup: {
    down: [['hour', 0.42], ['load_type', 0.2]],
    up: [['kwh_lag_1h', 0.35], ['kvarh_lag', 0.34], ['shift', 0.13], ['power_factor', 0.11], ['other', 0.07]],
  },
  midday: {
    down: [['kwh_roll_24h', 0.05]],
    up: [['load_type', 0.31], ['kvarh_lag', 0.26], ['hour', 0.2], ['kwh_lag_1h', 0.17], ['other', 0.06]],
  },
};

function buildExplain(p: PlantData, window: WasteWindow): ExplainResponse {
  const raw = p.windows[window.window_id];
  const rnd = mulberry32(9000 + window.window_id);
  const dur = raw.e - raw.s;
  const avgHourly = TARGET.kwh / (DAYS_PER_MONTH * 24);
  const base = avgHourly * dur;
  const modelled = window.actual_kwh * (0.955 + 0.03 * rnd());
  const tpl = EXPLAIN_TEMPLATES[raw.kind];

  let pfSum = 0;
  let qSum = 0;
  for (let i = raw.s; i < raw.e; i++) {
    pfSum += p.pf[i];
    qSum += p.kvarh[i];
  }
  const startH = raw.s % 24;
  const endH = raw.e % 24;
  const dow = Math.floor(raw.s / 24) % 7;
  const prevKwh = p.actual[Math.max(0, raw.s - 1)];
  let roll = 0;
  for (let i = Math.max(0, raw.s - 24); i < raw.s; i++) roll += p.actual[i];
  roll /= Math.min(24, raw.s) || 1;

  const describe = (feature: string): { value: string; typical: string } => {
    switch (feature) {
      case 'hour':
        return { value: `${String(startH).padStart(2, '0')}:00 to ${String(endH).padStart(2, '0')}:00`, typical: 'all hours' };
      case 'load_type':
        return { value: window.load_type, typical: 'Medium' };
      case 'shift':
        return { value: `Shift ${window.shift}`, typical: 'all shifts' };
      case 'day_of_week':
        return { value: DOW_NAMES[dow], typical: 'weekday' };
      case 'kvarh_lag':
        return { value: `${r1(qSum / dur)} kVArh/h`, typical: `${r1(avgHourly * 0.42)} kVArh/h` };
      case 'power_factor':
        return { value: r2(pfSum / dur).toFixed(2), typical: '0.81' };
      case 'kwh_lag_1h':
        return { value: `${r1(prevKwh)} kWh`, typical: `${r1(avgHourly)} kWh` };
      case 'kwh_roll_24h':
        return { value: `${r1(roll)} kWh/h`, typical: `${r1(avgHourly)} kWh/h` };
      default:
        return { value: '\u2013', typical: '\u2013' };
    }
  };

  const jitter = (w: number) => w * (0.82 + 0.36 * rnd());
  const downs = tpl.down.map(([f, w]) => ({ f, v: -jitter(w) * base }));
  const downTotal = downs.reduce((a, d) => a + d.v, 0);
  const upNeeded = modelled - base - downTotal;
  const upWeights = tpl.up.map(([f, w]) => ({ f, w: jitter(w) }));
  const upSum = upWeights.reduce((a, u) => a + u.w, 0);
  const ups = upWeights.map((u) => ({ f: u.f, v: (u.w / upSum) * upNeeded }));

  const contributions: ShapContribution[] = [...downs, ...ups]
    .map(({ f, v }) => {
      const d = describe(f);
      const shap = r1(v);
      return {
        feature: f,
        label: FEATURE_LABELS[f] ?? f,
        value: d.value,
        typical: d.typical,
        shap_kwh: shap,
        direction: (shap >= 0 ? 'up' : 'down') as 'up' | 'down',
      };
    })
    .sort((a, b) => Math.abs(b.shap_kwh) - Math.abs(a.shap_kwh));
  // "other" always closes the waterfall so base + sum(shap) equals modelled exactly.
  const baseR = r1(base);
  const modelledR = r1(modelled);
  const other = contributions.find((c) => c.feature === 'other');
  if (other) {
    const sumOthers = contributions.filter((c) => c !== other).reduce((a, c) => a + c.shap_kwh, 0);
    other.shap_kwh = r1(modelledR - baseR - sumOthers);
    other.direction = other.shap_kwh >= 0 ? 'up' : 'down';
  }

  const named = contributions.filter((c) => c.feature !== 'other');
  const topUp = named.filter((c) => c.shap_kwh > 0).slice(0, 2);
  const topDown = named.find((c) => c.shap_kwh < 0);
  const upText = topUp.map((c) => `${c.label.toLowerCase()} (+${r0(c.shap_kwh)} kWh)`).join(' and ');
  const summary =
    `The model attributes most of this window's load to ${upText}.` +
    (topDown
      ? ` ${topDown.label} (${topDown.value}) pulled the modelled load down by ${r0(Math.abs(topDown.shap_kwh))} kWh, which is why ${r0(window.excess_kwh)} kWh above expected stands out.`
      : ` The plant drew ${r0(window.excess_kwh)} kWh more than the expected-load model predicted.`);

  return {
    window,
    expected_kwh: window.expected_kwh,
    actual_kwh: window.actual_kwh,
    excess_kwh: window.excess_kwh,
    base_kwh: baseR,
    modelled_kwh: modelledR,
    contributions,
    summary_en: summary,
    method:
      'TreeSHAP on the XGBoost model, hourly SHAP values summed over the window; base value is the average prediction over the training period. (Mock fixture)',
    disclaimer: 'Model attribution, not proven physical cause.',
  };
}

// ---------------------------------------------------------------------------------------------
// Fix cards and CBAM
// ---------------------------------------------------------------------------------------------

const RECOMMENDED = { shift_pct: 30, pf_target: 0.99, dg_cut_pct: 50, waste_recovery_pct: 50 };

function buildCbam(ownDirect: number, ownIndirect: number, inputs?: CbamInputs): CbamCard {
  const year = inputs?.year ?? 2026;
  const def = inputs?.default_tco2_per_t ?? CBAM_DEFAULTS.default_tco2_per_t;
  const precursor = inputs?.precursor_tco2_per_t ?? CBAM_DEFAULTS.precursor_tco2_per_t;
  const price = inputs?.ets_price_eur ?? CBAM_DEFAULTS.ets_price_eur;
  const fx = inputs?.eur_inr ?? CBAM_DEFAULTS.eur_inr;
  const markup = CBAM_MARKUPS[year] ?? 10;
  const withMarkup = def * (1 + markup / 100);
  const actual = precursor + ownDirect;
  const gap = withMarkup - actual;
  return {
    label: 'Illustrative',
    year,
    markup_pct: markup,
    default_tco2_per_t: r4(def),
    default_with_markup_tco2_per_t: r4(withMarkup),
    markups: Object.entries(CBAM_MARKUPS).map(([y, pctValue]) => ({
      year: Number(y),
      pct: pctValue,
      value_tco2_per_t: r4(def * (1 + pctValue / 100)),
    })),
    actual_tco2_per_t: r4(actual),
    actual_breakdown: { precursor_tco2_per_t: r4(precursor), own_direct_tco2_per_t: r4(ownDirect) },
    own_indirect_tco2_per_t: r4(ownIndirect),
    gap_tco2_per_t: r4(gap),
    ets_price_eur: price,
    eur_inr: fx,
    illustrative_saving_inr_per_tonne: r0(Math.max(0, gap) * price * fx),
    notes: [
      'Placeholder inputs, not official EU values. Default value, mark-up, ETS price and exchange rate are all editable assumptions.',
      'For iron, steel and aluminium, CBAM counts direct emissions, so Scope 2 (purchased electricity) is shown separately and not counted. Verify against the current CBAM implementing rules before relying on it.',
      'The precursor value (emissions embedded in purchased steel) is a user input, not a measurement.',
    ],
  };
}

function buildFixCards(
  cardSavings: LeverSavings,
  settings: typeof RECOMMENDED,
  tariff: TariffPreset,
  before: Scenario,
  windows: WasteWindow[] | null,
): FixCard[] {
  const solar = tariff.tod.find((t) => t.zone === 'solar');
  const peak = tariff.tod.filter((t) => t.zone === 'peak').sort((a, b) => b.adj_pct - a.adj_pct)[0];
  const solarPct = solar ? Math.abs(solar.adj_pct) : 0;
  const peakPct = peak ? peak.adj_pct : 0;
  const pf0 = before.avg_power_factor.toFixed(2);
  const pfT = settings.pf_target.toFixed(2);
  const litres = r0((before.monthly_diesel_litres * settings.dg_cut_pct) / 100);
  const dgPerKwh = r1(DIESEL_PRICE / DG_KWH_PER_L);
  const gridPerKwh = r1((before.monthly_cost_inr - before.cost_breakdown.diesel_inr) / before.monthly_kwh);
  const top = windows && windows.length ? [...windows].sort((a, b) => b.excess_inr - a.excess_inr)[0] : null;
  const topDate = top ? new Date(Date.parse(`${top.start}Z`)).toUTCString().slice(5, 11) : '';
  const kvahCut = r0((1 - before.avg_power_factor / settings.pf_target) * 100);

  const cards: FixCard[] = [
    {
      id: 'load_shift',
      title_en: `Shift ${settings.shift_pct}% of Maximum-load hours into the solar window`,
      title_hi: `Maximum load ka ${settings.shift_pct}% kaam solar window mein shift karein`,
      body_en: `Run furnaces, hammers and other heavy loads between 10 AM and 4 PM, when the ${tariff.name} preset is ${solarPct}% cheaper, instead of peak hours that are ${peakPct}% dearer. No new equipment, only a schedule change. Estimated saving: ${rs(cardSavings.load_shift_inr)}/month.`,
      body_hi: `Furnace, hammer aur doosre heavy load 10 baje se 4 baje ke beech chalaiye, jab bijli ${solarPct}% sasti hai. Peak hours mein wahi unit ${peakPct}% mehngi padti hai. Naya equipment nahi chahiye, sirf schedule badalna hai. Anumaanit bachat: ${rs(cardSavings.load_shift_inr)}/mahina.`,
      monthly_saving_inr: cardSavings.load_shift_inr,
      monthly_tco2_saving: cardSavings.load_shift_tco2,
      effort: 'No capex',
      adeetie_eligible: false,
      adeetie_label: '',
      source_pill: 'Model estimate',
    },
    {
      id: 'pf_correction',
      title_en: `Correct power factor from ${pf0} to ${pfT}`,
      title_hi: `Power factor ko ${pf0} se ${pfT} tak sudhaariye`,
      body_en:
        tariff.billing_basis === 'kVAh'
          ? `Your average power factor is ${pf0}. On kVAh billing you pay for reactive power too. An APFC capacitor panel that holds PF at ${pfT} cuts billed kVAh by about ${kvahCut}%. Estimated saving: ${rs(cardSavings.pf_correction_inr)}/month.`
          : `Your average power factor is ${pf0}. Below 0.90 this tariff adds a penalty on energy charges. An APFC capacitor panel that holds PF at ${pfT} removes the penalty. Estimated saving: ${rs(cardSavings.pf_correction_inr)}/month.`,
      body_hi:
        tariff.billing_basis === 'kVAh'
          ? `Aapka average power factor ${pf0} hai. kVAh billing mein reactive power ka bhi bill lagta hai. APFC capacitor panel lagakar PF ${pfT} par rakhiye, billed kVAh lagbhag ${kvahCut}% kam hoga. Anumaanit bachat: ${rs(cardSavings.pf_correction_inr)}/mahina.`
          : `Aapka average power factor ${pf0} hai. 0.90 se neeche is tariff mein energy charge par penalty lagti hai. APFC capacitor panel lagakar PF ${pfT} par rakhiye, penalty hat jaayegi. Anumaanit bachat: ${rs(cardSavings.pf_correction_inr)}/mahina.`,
      monthly_saving_inr: cardSavings.pf_correction_inr,
      monthly_tco2_saving: cardSavings.pf_correction_tco2,
      effort: 'Low capex',
      adeetie_eligible: true,
      adeetie_label: 'Potentially ADEETIE-eligible (BEE interest subvention)',
      source_pill: 'Model estimate',
    },
    {
      id: 'dg_cut',
      title_en: `Cut DG runtime by ${settings.dg_cut_pct}%`,
      title_hi: `DG set ka runtime ${settings.dg_cut_pct}% kam karein`,
      body_en: `Diesel power costs about Rs ${dgPerKwh}/kWh against roughly Rs ${gridPerKwh}/kWh from the grid. Moving ${settings.dg_cut_pct}% of DG running to grid supply saves about ${litres} litres of diesel a month. Estimated saving: ${rs(cardSavings.dg_cut_inr)}/month.`,
      body_hi: `DG ki bijli lagbhag Rs ${dgPerKwh}/kWh padti hai, jabki grid ki lagbhag Rs ${gridPerKwh}/kWh. DG ka ${settings.dg_cut_pct}% load grid par le jaane se har mahine lagbhag ${litres} litre diesel bachega. Anumaanit bachat: ${rs(cardSavings.dg_cut_inr)}/mahina.`,
      monthly_saving_inr: cardSavings.dg_cut_inr,
      monthly_tco2_saving: cardSavings.dg_cut_tco2,
      effort: 'No capex',
      adeetie_eligible: false,
      adeetie_label: '',
      source_pill: 'Model estimate',
    },
  ];
  if (windows && windows.length) {
    cards.push({
      id: 'waste_window',
      title_en: `Recover ${settings.waste_recovery_pct}% of ML-flagged waste`,
      title_hi: `ML ne jo waste pakda, uska ${settings.waste_recovery_pct}% bachaiye`,
      body_en: `The model flagged ${windows.length} windows where the plant drew more than expected. The costliest was on ${topDate} (${top?.headline ?? ''}). Switching off idle compressors, blowers and furnaces in these windows recovers part of it. Estimated saving: ${rs(cardSavings.waste_recovery_inr)}/month.`,
      body_hi: `Model ne ${windows.length} aise window pakde jahan plant ne ummeed se zyada bijli li. Sabse mehnga window ${topDate} ko tha. In samay par idle compressor, blower aur furnace band karne se yeh kharcha bachega. Anumaanit bachat: ${rs(cardSavings.waste_recovery_inr)}/mahina.`,
      monthly_saving_inr: cardSavings.waste_recovery_inr,
      monthly_tco2_saving: cardSavings.waste_recovery_tco2,
      effort: 'No capex',
      adeetie_eligible: false,
      adeetie_label: '',
      source_pill: 'Model estimate',
    });
  }
  return cards.filter((c) => c.monthly_saving_inr > 0).sort((a, b) => b.monthly_saving_inr - a.monthly_saving_inr);
}

// ---------------------------------------------------------------------------------------------
// In-memory store and endpoint handlers
// ---------------------------------------------------------------------------------------------

interface StoredUpload {
  resp: UploadResponse;
  analysed: boolean;
  analysedState: string;
}

interface StoredSimulation {
  uploadId: string;
  label: string;
  resp: SimulateResponse;
}

const uploads = new Map<string, StoredUpload>();
const simulations = new Map<string, StoredSimulation>();
let counter = 0;
const newId = (prefix: string) => `${prefix}_${Date.now().toString(36)}${(counter++).toString(36)}`;

function requireUpload(id: string): StoredUpload {
  const u = uploads.get(id);
  if (!u) throw new ApiError(404, `Upload ${id} was not found.`, ['Unknown upload_id. Load the sample plant or upload a CSV again.']);
  return u;
}

function makeUpload(source: 'uci_demo' | 'csv', filename: string, fields: UploadFields | undefined): UploadResponse {
  const p = getPlant();
  const va = fields?.value_added_lakh_per_month ?? 30;
  const demo = source === 'uci_demo';
  return {
    upload_id: newId('upl'),
    source,
    filename,
    plant: {
      name: fields?.plant_name || (demo ? 'Sample Forgings Pvt Ltd (demo)' : 'My plant'),
      location: fields?.location || (demo ? 'Pune, Maharashtra' : 'India'),
      product: fields?.product || (demo ? 'Forged steel components' : 'Steel products'),
      state: fields?.state || 'MH',
    },
    rows: 35040,
    interval_minutes: 15,
    period: { start: iso(T0), end: iso(T0 + (N - 1) * HOUR_MS + 45 * 60_000), days: DAYS, months: r4(MONTHS) },
    value_added_lakh_per_month: va,
    grid_ef: { value: GRID_EF, unit: 'tCO2/MWh', source: GRID_SOURCE, pill: 'CEA v22.0' },
    diesel_ef: { value: DIESEL_EF, unit: 'kg CO2/litre', source: DIESEL_SOURCE },
    baseline: baselineOf(p, va),
    warnings: demo
      ? []
      : ['Mock mode: the file header was validated, but the numbers shown come from the built-in sample series.'],
    data_notes: demo ? DEMO_NOTES : [],
  };
}

async function validateCsv(file: File, fields: UploadFields): Promise<void> {
  const errors: string[] = [];
  if (!/\.csv$/i.test(file.name)) errors.push(`"${file.name}" is not a .csv file.`);
  const text = await file.text();
  const lines = text.split(/\r?\n/).filter((l) => l.trim().length > 0);
  const header = (lines[0] ?? '').split(',').map((c) => c.trim().toLowerCase());
  if (lines.length === 0) errors.push('The file is empty.');
  for (const col of ['timestamp', 'kwh']) {
    if (!header.includes(col)) errors.push(`Missing required column: ${col}`);
  }
  if (!header.includes('kvarh') && !header.includes('power_factor')) {
    errors.push('Provide at least one of the columns kvarh or power_factor.');
  }
  if (lines.length > 0 && lines.length - 1 < 96) {
    errors.push(`Need at least one full day of readings; found ${Math.max(0, lines.length - 1)} data rows.`);
  }
  const va = fields.value_added_lakh_per_month;
  if (va == null || !Number.isFinite(va) || va <= 0) {
    errors.push('value_added_lakh_per_month is required for CSV uploads and must be greater than 0.');
  }
  if (errors.length) throw new ApiError(422, 'The CSV could not be accepted. Fix the issues below and upload again.', errors);
}

function runSimulation(u: StoredUpload, body: SimulateRequest): SimulateResponse {
  const p = getPlant();
  const va = u.resp.value_added_lakh_per_month;
  const tariff = getTariff(body.state, body.tariff_overrides);
  const gridEf = body.grid_ef ?? GRID_EF;
  const levers: Levers = {
    shift_pct: clamp(body.shift_pct ?? 0, 0, 100),
    pf_target: body.pf_target == null ? null : clamp(body.pf_target, 0.9, 0.99),
    dg_cut_pct: clamp(body.dg_cut_pct ?? 0, 0, 100),
    waste_recovery_pct: u.analysed ? clamp(body.waste_recovery_pct ?? 0, 0, 100) : 0,
  };
  const run = (lv: Levers) => scenario(p, applyLevers(p, lv), tariff, va, gridEf);
  const before = run(NO_LEVERS);
  const after = run(levers);
  const alone = (lv: Partial<Levers>) => {
    const s = run({ ...NO_LEVERS, ...lv });
    return { inr: before.monthly_cost_inr - s.monthly_cost_inr, tco2: r4(before.monthly_tco2 - s.monthly_tco2) };
  };
  const savingsAt = (lv: Levers): LeverSavings => {
    const a = alone({ shift_pct: lv.shift_pct });
    const b = alone({ pf_target: lv.pf_target });
    const c = alone({ dg_cut_pct: lv.dg_cut_pct });
    const d = alone({ waste_recovery_pct: lv.waste_recovery_pct });
    return {
      load_shift_inr: a.inr,
      pf_correction_inr: b.inr,
      dg_cut_inr: c.inr,
      waste_recovery_inr: d.inr,
      load_shift_tco2: a.tco2,
      pf_correction_tco2: b.tco2,
      dg_cut_tco2: c.tco2,
      waste_recovery_tco2: d.tco2,
    };
  };
  const cardSettings = {
    shift_pct: levers.shift_pct > 0 ? levers.shift_pct : RECOMMENDED.shift_pct,
    pf_target: levers.pf_target ?? RECOMMENDED.pf_target,
    dg_cut_pct: levers.dg_cut_pct > 0 ? levers.dg_cut_pct : RECOMMENDED.dg_cut_pct,
    waste_recovery_pct: levers.waste_recovery_pct > 0 ? levers.waste_recovery_pct : RECOMMENDED.waste_recovery_pct,
  };
  const windows = u.analysed ? buildWindows(p, tariff, gridEf) : null;
  const cardSavings = savingsAt({ ...cardSettings, waste_recovery_pct: u.analysed ? cardSettings.waste_recovery_pct : 0 });

  const assumptions = [
    `Tariff: ${tariff.name} (${tariff.discom}), billed per ${tariff.billing_basis}. ${tariff.note}.`,
    `Grid emission factor ${gridEf} tCO2/MWh (CEA v22.0). Diesel ${DIESEL_EF} kg CO2/litre, Rs ${DIESEL_PRICE}/litre, ${DG_KWH_PER_L} kWh per litre from the DG set.`,
    'Load shift moves energy within the same day into 10:00 to 16:00; total kWh and tonnes are unchanged and the demand charge is recomputed on the new peak kVA.',
    'DG energy that is avoided is drawn from the grid in the same intervals.',
  ];
  if (!u.analysed && (body.waste_recovery_pct ?? 0) > 0) {
    assumptions.push('Waste recovery was ignored because the waste model has not run yet for this upload.');
  }

  return {
    simulation_id: null,
    params: { state: tariff.state, ...levers },
    tariff,
    before,
    after,
    delta: {
      monthly_saving_inr: before.monthly_cost_inr - after.monthly_cost_inr,
      saving_pct: r2(((before.monthly_cost_inr - after.monthly_cost_inr) / before.monthly_cost_inr) * 100),
      kwh_per_tonne: r4(after.kwh_per_tonne - before.kwh_per_tonne),
      tco2_per_tonne: r4(after.tco2_per_tonne - before.tco2_per_tonne),
      kgco2_per_lakh_va: r4(after.kgco2_per_lakh_va - before.kgco2_per_lakh_va),
      monthly_tco2: r4(after.monthly_tco2 - before.monthly_tco2),
    },
    lever_savings: savingsAt(levers),
    fix_cards: buildFixCards(cardSavings, cardSettings, tariff, before, windows),
    cbam: buildCbam(after.scope1_tco2_per_tonne, after.scope2_tco2_per_tonne, body.cbam),
    assumptions,
  };
}

// ---------------------------------------------------------------------------------------------
// Copilot: deterministic templates over figures the mock has already computed
// ---------------------------------------------------------------------------------------------

interface CopilotLever {
  text: string;
  inr: number;
  fact: string;
}

interface CopilotFacts {
  plant: string;
  before: Scenario;
  tariff: TariffPreset;
  levers: CopilotLever[];
  windows: WasteWindow[];
}

interface CopilotTexts {
  en: string;
  hi: string;
  used: string[];
}

const kwh0 = (n: number) => new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 }).format(Math.round(n));

function copilotFacts(u: StoredUpload): CopilotFacts {
  const sim = runSimulation(u, { state: u.analysedState, ...RECOMMENDED });
  const ls = sim.lever_savings;
  const levers: CopilotLever[] = [
    { text: `PF correction to ${RECOMMENDED.pf_target.toFixed(2)}`, inr: ls.pf_correction_inr, fact: 'lever_pf_inr' },
    { text: `shifting ${RECOMMENDED.shift_pct}% of load into cheap hours`, inr: ls.load_shift_inr, fact: 'lever_shift_inr' },
    { text: `cutting DG use by ${RECOMMENDED.dg_cut_pct}%`, inr: ls.dg_cut_inr, fact: 'lever_dg_inr' },
    { text: `waste recovery at ${RECOMMENDED.waste_recovery_pct}%`, inr: ls.waste_recovery_inr, fact: 'lever_waste_inr' },
  ]
    .filter((l) => Math.round(l.inr) > 0)
    .sort((a, b) => b.inr - a.inr);
  return {
    plant: u.resp.plant.name,
    before: sim.before,
    tariff: sim.tariff,
    levers,
    windows: u.analysed ? buildWindows(getPlant(), sim.tariff, GRID_EF) : [],
  };
}

function wasteTotals(f: CopilotFacts): { kwh: number; inr: number; hours: number } {
  return {
    kwh: f.windows.reduce((s, w) => s + w.excess_kwh, 0) / MONTHS,
    inr: f.windows.reduce((s, w) => s + w.excess_inr, 0) / MONTHS,
    hours: f.windows.reduce((s, w) => s + w.duration_hours, 0),
  };
}

function copilotBriefOf(f: CopilotFacts): CopilotBrief {
  const b = f.before;
  const top = f.levers.slice(0, 3);
  let en = `${f.plant} emits ${b.tco2_per_tonne} tCO2 per tonne (${b.kgco2_per_lakh_va} kg CO2 per lakh of value added) on a monthly bill of about ${rs(b.monthly_cost_inr)}. `;
  let hi = `${f.plant} ${b.tco2_per_tonne} tCO2/tonne emit karta hai (${b.kgco2_per_lakh_va} kg CO2 per lakh value added), monthly bill ~${rs(b.monthly_cost_inr)}. `;
  if (top.length > 0) {
    en += `The top fixes: ${top.map((l) => `${l.text} saves ~${rs(l.inr)}/month`).join('; ')}. `;
    hi += `Sabse bade fixes: ${top.map((l) => `${l.text} se ~${rs(l.inr)}/month bachega`).join('; ')}. `;
  }
  if (f.windows.length > 0) {
    const w = wasteTotals(f);
    en += `The model also flags ${f.windows.length} waste windows — ${kwh0(w.kwh)} kWh/month, roughly ${rs(w.inr)}. `;
    hi += `Model ne ${f.windows.length} waste windows bhi pakde hain — ${kwh0(w.kwh)} kWh/month, ~${rs(w.inr)}. `;
  }
  en += 'These are model estimates from your interval data, not certified figures.';
  hi += 'Ye model estimates hain, certified figures nahi.';
  return { brief_en: en, brief_hi: hi, llm_used: false };
}

function answerPriority(f: CopilotFacts): CopilotTexts {
  const bill = f.before.monthly_cost_inr;
  const top = f.levers.slice(0, 3);
  if (top.length === 0) {
    return {
      en: `No big lever stands out on the current data — your bill of ${rs(bill)}/month is close to the efficient level for this load.`,
      hi: `Abhi koi bada lever nahi dikhta — ${rs(bill)}/month ka bill is load ke liye lagbhag sahi hai.`,
      used: ['bill_month_inr'],
    };
  }
  const total = top.reduce((s, l) => s + l.inr, 0);
  const share = r1((total / bill) * 100);
  return {
    en: `Fix these first: ${top.map((l, i) => `${i + 1}) ${l.text} — ~${rs(l.inr)}/month`).join('; ')}. Together they are worth roughly ${rs(total)}/month, about ${share}% of your ${rs(bill)} bill. Figures are model estimates from your interval data.`,
    hi: `Ye order follow karo: ${top.map((l, i) => `${i + 1}) ${l.text} — ~${rs(l.inr)}/month bachega`).join('; ')}. Sab milake ~${rs(total)}/month, yaani ${rs(bill)} bill ka ~${share}%. Ye model estimate hai, certified nahi.`,
    used: [...top.map((l) => l.fact), 'levers_total_inr', 'bill_month_inr', 'levers_share_pct'],
  };
}

function answerBill(f: CopilotFacts): CopilotTexts {
  const b = f.before;
  const cb = b.cost_breakdown;
  const used = ['bill_month_inr', 'tariff_name', 'tariff_basis', 'bill_energy_inr', 'bill_demand_inr'];
  const diesel = Math.round(cb.diesel_inr) > 0;
  if (diesel) used.push('bill_diesel_inr');
  const best = f.levers[0];
  if (best) used.push(best.fact);
  return {
    en:
      `Your bill is about ${rs(b.monthly_cost_inr)}/month on ${f.tariff.name} (${f.tariff.billing_basis} billing). ` +
      `The main chunks are energy ${rs(cb.energy_inr)} and demand ${rs(cb.demand_inr)}${diesel ? `, plus ${rs(cb.diesel_inr)} of diesel` : ''}.` +
      (best ? ` The biggest single fix is ${best.text}: ~${rs(best.inr)}/month.` : ''),
    hi:
      `Aapka bill ~${rs(b.monthly_cost_inr)}/month hai (${f.tariff.name}, ${f.tariff.billing_basis} billing). ` +
      `Sabse bade hisse: energy ${rs(cb.energy_inr)} aur demand ${rs(cb.demand_inr)}${diesel ? `, aur ${rs(cb.diesel_inr)} diesel` : ''}.` +
      (best ? ` Sabse bada fix: ${best.text} — ~${rs(best.inr)}/month bachega.` : ''),
    used,
  };
}

function answerWaste(f: CopilotFacts): CopilotTexts {
  if (f.windows.length === 0) {
    return {
      en: `Run the analysis first and I will pinpoint exactly when power ran without output. Even before that, your power factor of ${f.before.avg_power_factor.toFixed(2)} is worth a look.`,
      hi: `Pehle analysis chalao, phir main bata dunga kab bijli bina kaam ke chali. Tab tak power factor ${f.before.avg_power_factor.toFixed(2)} dekh lo.`,
      used: ['avg_pf'],
    };
  }
  const w = wasteTotals(f);
  const top = [...f.windows].sort((a, b) => b.excess_inr - a.excess_inr)[0];
  return {
    en: `The model flagged ${f.windows.length} waste windows — ${kwh0(w.hours)} hours of power running above what production explains: ${kwh0(w.kwh)} kWh/month, roughly ${rs(w.inr)}/month. Biggest: '${top.headline}' on ${top.start.slice(0, 10)} — ${top.excess_kwh} kWh excess (${rs(top.excess_inr)}, ${top.excess_kgco2} kg CO2).`,
    hi: `Model ne ${f.windows.length} waste windows pakde — ~${kwh0(w.hours)} ghante bijli bina production ke upar chali: ${kwh0(w.kwh)} kWh/month, ~${rs(w.inr)}/month. Sabse bada: '${top.headline}' (${top.start.slice(0, 10)}) — ${top.excess_kwh} kWh extra (${rs(top.excess_inr)}).`,
    used: ['waste_windows', 'waste_hours', 'waste_kwh_month', 'waste_inr_month', 'top_window_1'],
  };
}

const COPILOT_FALLBACK: CopilotTexts = {
  en: "I did not quite catch that. I can answer things like: 'Why is my bill so high?', 'What should I fix first?' or 'Any waste in my plant?'",
  hi: "Ye samajh nahi aaya. Ye poochh sakte ho: 'Bill itna zyada kyun hai?', 'Pehle kya fix karu?', 'Waste ho raha hai kya?'",
  used: [],
};

const COPILOT_INTENTS: { keywords: string[]; answer: (f: CopilotFacts) => CopilotTexts }[] = [
  { keywords: ['fix first', 'what should', 'priority', 'recommend', 'first', 'sabse', 'pehle', 'kya karu', 'plan'], answer: answerPriority },
  { keywords: ['waste', 'spike', 'window', 'leak', 'excess', 'idle'], answer: answerWaste },
  { keywords: ['bill', 'cost', 'mehenga', 'kharch', 'itna', 'zyada', 'jyada', 'high'], answer: answerBill },
];

const HINGLISH_MARKERS = new Set([
  'kyun', 'kyu', 'kaise', 'kya', 'itna', 'zyada', 'jyada', 'bachega', 'bachat', 'kitna', 'kitni', 'mera', 'meri', 'sabse',
  'pehle', 'bijli', 'paisa', 'hai', 'hain', 'mein', 'kab', 'karo', 'karu', 'chahiye', 'nahi', 'batao', 'dikhao', 'kahan',
]);

function copilotAnswer(f: CopilotFacts, message: string, language: CopilotChatRequest['language']): CopilotChatResponse {
  const lower = message.toLowerCase();
  const words = lower.match(/[a-z]+/g) ?? [];
  let best: ((facts: CopilotFacts) => CopilotTexts) | null = null;
  let bestScore = 0;
  for (const intent of COPILOT_INTENTS) {
    let score = 0;
    for (const k of intent.keywords) {
      score += k.includes(' ') ? 2 * (lower.split(k).length - 1) : words.filter((w) => w === k).length;
    }
    if (score > bestScore) {
      best = intent.answer;
      bestScore = score;
    }
  }
  const texts = best ? best(f) : COPILOT_FALLBACK;
  const lang = language ?? (words.some((w) => HINGLISH_MARKERS.has(w)) ? 'hinglish' : 'en');
  return { answer: lang === 'hinglish' ? texts.hi : texts.en, facts_used: texts.used, llm_used: false, model: null };
}
export const mockApi: Omit<Api, 'passportPdfUrl' | 'templateUrl'> = {
  async health() {
    await delay(60);
    return { status: 'ok', demo_model_ready: true };
  },

  async getTariffs(): Promise<TariffsResponse> {
    await delay(120);
    return {
      default_state: 'MH',
      presets: [TARIFFS.MH, TARIFFS.TN, TARIFFS.GJ],
      grid_ef_options: [
        { value: 0.675, label: 'FY2025-26 weighted average', source: 'CEA v22.0' },
        { value: 0.71, label: 'FY2024-25 weighted average', source: 'CEA v22.0' },
        { value: 0.727, label: 'FY2023-24 (CCTS baseline year)', source: 'CEA v22.0' },
      ],
    };
  },

  async uploadDemo(fields) {
    await delay(350);
    const resp = makeUpload('uci_demo', 'Steel_industry_data.csv', fields);
    uploads.set(resp.upload_id, { resp, analysed: false, analysedState: resp.plant.state });
    return resp;
  },

  async uploadCsv(file, fields) {
    await delay(500);
    await validateCsv(file, fields);
    const resp = makeUpload('csv', file.name, fields);
    uploads.set(resp.upload_id, { resp, analysed: false, analysedState: resp.plant.state });
    return resp;
  },

  async getUpload(id) {
    await delay(80);
    return requireUpload(id).resp;
  },

  async analyze(id, body?: AnalyzeRequest, signal?: AbortSignal): Promise<AnalyzeResponse> {
    const u = requireUpload(id);
    const first = !u.analysed;
    const live = u.resp.source === 'csv';
    await delay(first ? (live ? 2600 : 700) : 280, signal);
    const p = getPlant();
    const state = body?.state ?? u.resp.plant.state;
    const tariff = getTariff(state);
    const va = u.resp.value_added_lakh_per_month;
    u.analysed = true;
    u.analysedState = tariff.state;

    const windows = buildWindows(p, tariff, GRID_EF);
    const before = scenario(p, applyLevers(p, NO_LEVERS), tariff, va, GRID_EF);
    const pfFixed = scenario(p, applyLevers(p, { ...NO_LEVERS, pf_target: 0.99 }), tariff, va, GRID_EF);
    const perKvah = tariff.billing_basis === 'kVAh';
    const pfCost = perKvah
      ? Math.max(0, before.monthly_cost_inr - pfFixed.monthly_cost_inr)
      : Math.max(0, before.cost_breakdown.pf_or_kvah_inr);
    const avgPf = before.avg_power_factor;
    const pfStatus = pfCost > 0 && avgPf < 0.9 ? 'penalty' : avgPf < 0.95 ? 'warning' : 'ok';

    let ssRes = 0;
    let ssTot = 0;
    let absErr = 0;
    let ape = 0;
    let apeN = 0;
    let mean = 0;
    for (let i = 0; i < N; i++) mean += p.actual[i] / N;
    for (let i = 0; i < N; i++) {
      const e = p.actual[i] - p.expected[i];
      ssRes += e * e;
      ssTot += (p.actual[i] - mean) ** 2;
      absErr += Math.abs(e);
      if (p.actual[i] > 5) {
        ape += Math.abs(e) / p.actual[i];
        apeN++;
      }
    }

    const daily: AnalyzeResponse['daily'] = [];
    for (let d = 0; d < DAYS; d++) {
      let a = 0;
      let e = 0;
      let x = 0;
      for (let h = 0; h < 24; h++) {
        const i = d * 24 + h;
        a += p.actual[i];
        e += p.expected[i];
        if (p.isWaste[i]) x += Math.max(p.actual[i] - p.expected[i], 0);
      }
      daily.push({ d: iso(T0 + d * 24 * HOUR_MS).slice(0, 10), actual: r1(a), expected: r1(e), excess: r1(x) });
    }

    const wasteKwh = windows.reduce((s, w) => s + w.excess_kwh, 0);
    const wasteInr = windows.reduce((s, w) => s + w.excess_inr, 0);
    const wasteHours = windows.reduce((s, w) => s + w.duration_hours, 0);

    return {
      upload_id: id,
      cached: !live,
      trained_live: live,
      train_seconds: live ? 2.6 : 0,
      model: {
        type: 'XGBoost',
        r2: r4(1 - ssRes / ssTot),
        mae_kwh: r2(absErr / N),
        mape_pct: r2((ape / apeN) * 100),
        n_train: 28032,
        n_test: 7008,
        features: [
          'hour',
          'day_of_week',
          'is_weekend',
          'load_type',
          'shift',
          'kvarh_lag',
          'kvarh_lead',
          'power_factor',
          'kwh_lag_1h',
          'kwh_roll_24h',
          'tonnes_produced',
        ],
        z_threshold: body?.z_threshold ?? 3,
        isolation_forest: body?.use_isolation_forest ?? false,
      },
      kpis: {
        monthly_waste_inr: r0(wasteInr / MONTHS),
        monthly_waste_kwh: r1(wasteKwh / MONTHS),
        waste_hours: wasteHours,
        waste_windows: windows.length,
        monthly_bill_inr: before.monthly_cost_inr,
        tco2_per_tonne: before.tco2_per_tonne,
        kwh_per_tonne: before.kwh_per_tonne,
        kgco2_per_lakh_va: before.kgco2_per_lakh_va,
        pf: {
          avg_power_factor: avgPf,
          status: pfStatus,
          monthly_penalty_inr: r0(pfCost),
          billing_basis: tariff.billing_basis,
          detail: perKvah
            ? `Billed per kVAh: at PF ${avgPf.toFixed(3)} you pay for ${r0((1 / avgPf - 1) * 100)}% more units than you consume. Figure shown is the extra cost versus the same load at PF 0.99.`
            : pfCost > 0
              ? `Billed per kWh: average PF ${avgPf.toFixed(3)} is below ${tariff.pf.penalty_below}, so a penalty of ${tariff.pf.penalty_pct_per_point}% of energy charges applies per 0.01 shortfall.`
              : `Billed per kWh: average PF ${avgPf.toFixed(3)} attracts no penalty on this tariff.`,
        },
      },
      series: {
        start: iso(T0),
        step_minutes: 60,
        actual: Array.from(p.actual, r1),
        expected: Array.from(p.expected, r1),
      },
      daily,
      windows,
    };
  },

  async explain(id, windowId, signal) {
    const u = requireUpload(id);
    await delay(260, signal);
    if (!u.analysed) throw new ApiError(409, 'Run the waste analysis before asking for an explanation.', []);
    const p = getPlant();
    const windows = buildWindows(p, getTariff(u.analysedState), GRID_EF);
    const w = windows.find((x) => x.window_id === windowId);
    if (!w) throw new ApiError(404, `Waste window ${windowId} was not found.`, []);
    return buildExplain(p, w);
  },

  async simulate(id, body, signal) {
    const u = requireUpload(id);
    await delay(110, signal);
    const resp = runSimulation(u, body);
    if (body.save) {
      const simId = newId('sim');
      resp.simulation_id = simId;
      simulations.set(simId, { uploadId: id, label: body.label ?? 'Saved scenario', resp });
    }
    return resp;
  },

  async getPassport(id, query?: PassportQuery, signal?: AbortSignal): Promise<PassportData> {
    const u = requireUpload(id);
    await delay(320, signal);
    const p = getPlant();
    const va = u.resp.value_added_lakh_per_month;
    let sim: StoredSimulation | null = null;
    if (query?.simulation_id) {
      sim = simulations.get(query.simulation_id) ?? null;
      if (!sim || sim.uploadId !== id) {
        throw new ApiError(404, `Simulation ${query.simulation_id} was not found for this upload.`, []);
      }
    }
    const before = sim?.resp.before ?? scenario(p, applyLevers(p, NO_LEVERS), getTariff(u.resp.plant.state), va, GRID_EF);
    const after = sim?.resp.after ?? null;
    const tonnes = r4(p.totalTonnes / MONTHS);
    const demo = u.resp.source === 'uci_demo';
    const cbamYear = query?.cbam_year ?? sim?.resp.cbam.year ?? 2026;
    const ref = after ?? before;
    return {
      passport_id: `CT-${u.resp.plant.state}-${id.slice(-6).toUpperCase()}`,
      issued_on: new Date().toISOString().slice(0, 10),
      plant: u.resp.plant,
      period: u.resp.period,
      data_source: demo
        ? 'UCI Steel Industry Energy Consumption dataset (demo preset) with Indian tariff and grid overlay'
        : `Uploaded meter export: ${u.resp.filename}`,
      data_notes: u.resp.data_notes,
      factors: {
        grid: { value: GRID_EF, unit: 'tCO2/MWh', source: GRID_SOURCE, pill: 'CEA v22.0' },
        diesel: { value: DIESEL_EF, unit: 'kg CO2/litre', source: DIESEL_SOURCE },
      },
      scope_table: [
        {
          scope: 'Scope 1',
          source: 'Diesel burned in DG sets',
          activity: `${r0(before.monthly_diesel_litres)} litres/month`,
          monthly_tco2: before.monthly_scope1_tco2,
          tco2_per_tonne: before.scope1_tco2_per_tonne,
          after_monthly_tco2: after ? after.monthly_scope1_tco2 : null,
          after_tco2_per_tonne: after ? after.scope1_tco2_per_tonne : null,
        },
        {
          scope: 'Scope 2',
          source: 'Purchased grid electricity',
          activity: `${new Intl.NumberFormat('en-IN').format(r0(before.monthly_kwh))} kWh/month`,
          monthly_tco2: before.monthly_scope2_tco2,
          tco2_per_tonne: before.scope2_tco2_per_tonne,
          after_monthly_tco2: after ? after.monthly_scope2_tco2 : null,
          after_tco2_per_tonne: after ? after.scope2_tco2_per_tonne : null,
        },
      ],
      totals: {
        before: {
          tco2_per_tonne: before.tco2_per_tonne,
          kwh_per_tonne: before.kwh_per_tonne,
          monthly_tco2: before.monthly_tco2,
          monthly_tonnes: tonnes,
        },
        after: after
          ? {
              tco2_per_tonne: after.tco2_per_tonne,
              kwh_per_tonne: after.kwh_per_tonne,
              monthly_tco2: after.monthly_tco2,
              monthly_tonnes: tonnes,
            }
          : null,
      },
      sdg: {
        target: 'SDG 9.4',
        indicator: '9.4.1 CO2 emission per unit of value added',
        value_added_lakh_per_month: va,
        before_kgco2_per_lakh_va: before.kgco2_per_lakh_va,
        after_kgco2_per_lakh_va: after ? after.kgco2_per_lakh_va : null,
      },
      simulation: sim
        ? {
            label: sim.label,
            params: { ...sim.resp.params },
            monthly_saving_inr: sim.resp.delta.monthly_saving_inr,
            tariff_name: sim.resp.tariff.name,
          }
        : null,
      cbam: buildCbam(ref.scope1_tco2_per_tonne, ref.scope2_tco2_per_tonne, { year: cbamYear }),
      methodology: [
        'Scope 2 = grid kWh x CEA grid emission factor (0.675 tCO2/MWh, CEA CO2 Baseline Database v22.0).',
        'Scope 1 = diesel litres x 2.68 kg CO2/litre (IPCC 2006 defaults). Scope 1 and Scope 2 are reported separately.',
        'Intensity = (Scope 1 + Scope 2) / tonnes produced. kWh/tonne includes DG-generated electricity.',
        'kg CO2 per lakh INR of value added = monthly kg CO2 / monthly value added in lakh INR.',
        'After-fix figures come from the CarbonTrace simulator on an illustrative state tariff preset.',
      ],
      disclaimers: [
        'Model estimates on the supplied data, not a certified or verified statement.',
        'Tariff presets and CBAM inputs are illustrative placeholders. Verify against the current SERC tariff order and EU CBAM rules.',
      ],
    };
  },

  async fetchPassportPdf() {
    await delay(200);
    throw new ApiError(
      501,
      'The PDF is rendered by the backend (GET /api/passport/{upload_id}/pdf). It is not available in mock mode.',
      [],
    );
  },

  async copilotStatus(signal) {
    await delay(60, signal);
    return { llm_configured: false, provider: null };
  },

  async copilotBrief(id, signal) {
    const u = requireUpload(id);
    await delay(180, signal);
    return copilotBriefOf(copilotFacts(u));
  },

  async copilotChat(id, body, signal) {
    const u = requireUpload(id);
    const message = body.message ?? '';
    if (message.length < 1) {
      throw new ApiError(422, 'The request is not valid.', ['message: String should have at least 1 character']);
    }
    if (message.length > 1000) {
      throw new ApiError(422, 'The request is not valid.', ['message: String should have at most 1000 characters']);
    }
    await delay(320, signal);
    return copilotAnswer(copilotFacts(u), message, body.language);
  },
};
