// Mirrors CONTRACT.md section 6. Keep field names identical to the backend JSON.

export type StateCode = 'MH' | 'TN' | 'GJ';
export type TodZone = 'solar' | 'peak' | 'normal' | 'night';
export type BillingBasis = 'kVAh' | 'kWh';

export interface ApiErrorBody {
  detail: { message: string; errors: string[] };
}

export interface HealthResponse {
  status: 'ok';
  demo_model_ready: boolean;
}

export interface TodWindow {
  zone: TodZone;
  label: string;
  start_hour: number;
  /** exclusive, 24 = midnight */
  end_hour: number;
  adj_pct: number;
}

export interface TariffPreset {
  state: StateCode;
  name: string;
  discom: string;
  billing_basis: BillingBasis;
  /** per kVAh or per kWh, per billing_basis */
  energy_rate_inr: number;
  demand_charge_inr_per_kva: number;
  tod: TodWindow[];
  pf: {
    penalty_below: number | null;
    penalty_pct_per_point: number;
    incentive_above: number | null;
    incentive_pct_per_point: number;
  };
  note: string;
}

export interface GridEfOption {
  value: number;
  label: string;
  source: string;
}

export interface TariffsResponse {
  default_state: string;
  presets: TariffPreset[];
  grid_ef_options: GridEfOption[];
}

export interface Plant {
  name: string;
  location: string;
  product: string;
  state: string;
}

export interface Period {
  start: string;
  end: string;
  days: number;
  months: number;
}

export interface Baseline {
  total_kwh: number;
  total_tonnes: number;
  total_diesel_litres: number;
  monthly: {
    kwh: number;
    tonnes: number;
    diesel_litres: number;
    scope1_tco2: number;
    scope2_tco2: number;
    total_tco2: number;
  };
  kwh_per_tonne: number;
  scope1_tco2_per_tonne: number;
  scope2_tco2_per_tonne: number;
  tco2_per_tonne: number;
  kgco2_per_lakh_va: number;
  /** energy-weighted: sum(kwh)/sum(kvah) */
  avg_power_factor: number;
}

export interface UploadResponse {
  upload_id: string;
  source: 'uci_demo' | 'csv';
  filename: string;
  plant: Plant;
  rows: number;
  interval_minutes: number;
  period: Period;
  value_added_lakh_per_month: number;
  grid_ef: { value: number; unit: 'tCO2/MWh'; source: string; pill: string };
  diesel_ef: { value: number; unit: 'kg CO2/litre'; source: string };
  baseline: Baseline;
  warnings: string[];
  data_notes: string[];
}

export interface UploadFields {
  plant_name?: string;
  location?: string;
  product?: string;
  state?: string;
  value_added_lakh_per_month?: number;
}

export interface AnalyzeRequest {
  z_threshold?: number;
  use_isolation_forest?: boolean;
  state?: string;
  force?: boolean;
}

export interface WasteWindow {
  window_id: number;
  start: string;
  /** exclusive end */
  end: string;
  duration_hours: number;
  actual_kwh: number;
  expected_kwh: number;
  excess_kwh: number;
  excess_pct: number;
  peak_z: number;
  load_type: string;
  shift: string;
  headline: string;
  tod_zone: TodZone;
  excess_inr: number;
  excess_kgco2: number;
}

export type PfStatus = 'ok' | 'warning' | 'penalty';

export interface AnalyzeResponse {
  upload_id: string;
  cached: boolean;
  trained_live: boolean;
  train_seconds: number;
  model: {
    type: 'XGBoost';
    r2: number;
    mae_kwh: number;
    mape_pct: number;
    n_train: number;
    n_test: number;
    features: string[];
    z_threshold: number;
    isolation_forest: boolean;
  };
  kpis: {
    monthly_waste_inr: number;
    monthly_waste_kwh: number;
    waste_hours: number;
    waste_windows: number;
    monthly_bill_inr: number;
    tco2_per_tonne: number;
    kwh_per_tonne: number;
    kgco2_per_lakh_va: number;
    pf: {
      avg_power_factor: number;
      status: PfStatus;
      monthly_penalty_inr: number;
      billing_basis: BillingBasis;
      detail: string;
    };
  };
  /** hourly sums over the whole period */
  series: { start: string; step_minutes: 60; actual: number[]; expected: number[] };
  /** excess = flagged waste kWh that day */
  daily: { d: string; actual: number; expected: number; excess: number }[];
  /** ordered by start */
  windows: WasteWindow[];
}

export interface ShapContribution {
  feature: string;
  label: string;
  value: string;
  typical: string;
  shap_kwh: number;
  direction: 'up' | 'down';
}

export interface ExplainResponse {
  window: WasteWindow;
  expected_kwh: number;
  actual_kwh: number;
  excess_kwh: number;
  /** waterfall start */
  base_kwh: number;
  /** waterfall end = base_kwh + sum(contributions.shap_kwh) */
  modelled_kwh: number;
  contributions: ShapContribution[];
  summary_en: string;
  method: string;
  disclaimer: string;
}

export interface CbamInputs {
  year?: number;
  default_tco2_per_t?: number;
  precursor_tco2_per_t?: number;
  ets_price_eur?: number;
  eur_inr?: number;
}

export interface SimulateRequest {
  state: string;
  shift_pct: number;
  pf_target: number | null;
  dg_cut_pct: number;
  waste_recovery_pct?: number;
  tariff_overrides?: Partial<TariffPreset>;
  grid_ef?: number;
  cbam?: CbamInputs;
  save?: boolean;
  label?: string;
}

export interface CostBreakdown {
  energy_inr: number;
  tod_adjustment_inr: number;
  pf_or_kvah_inr: number;
  demand_inr: number;
  diesel_inr: number;
}

export interface Scenario {
  monthly_cost_inr: number;
  cost_breakdown: CostBreakdown;
  monthly_kwh: number;
  monthly_kvah: number;
  avg_power_factor: number;
  peak_kva: number;
  monthly_diesel_litres: number;
  kwh_per_tonne: number;
  scope1_tco2_per_tonne: number;
  scope2_tco2_per_tonne: number;
  tco2_per_tonne: number;
  monthly_scope1_tco2: number;
  monthly_scope2_tco2: number;
  monthly_tco2: number;
  kgco2_per_lakh_va: number;
}

export type FixCardId = 'load_shift' | 'pf_correction' | 'dg_cut' | 'waste_window';

export interface FixCard {
  id: FixCardId;
  title_en: string;
  /** Hinglish in Roman script */
  title_hi: string;
  body_en: string;
  body_hi: string;
  monthly_saving_inr: number;
  monthly_tco2_saving: number;
  effort: 'No capex' | 'Low capex' | 'Capex';
  adeetie_eligible: boolean;
  adeetie_label: string;
  source_pill: string;
}

export interface CbamCard {
  label: string;
  year: number;
  markup_pct: number;
  default_tco2_per_t: number;
  default_with_markup_tco2_per_t: number;
  markups: { year: number; pct: number; value_tco2_per_t: number }[];
  /** precursor + own direct */
  actual_tco2_per_t: number;
  actual_breakdown: { precursor_tco2_per_t: number; own_direct_tco2_per_t: number };
  /** Scope 2, shown separately, NOT counted in the CBAM comparison */
  own_indirect_tco2_per_t: number;
  /** default_with_markup - actual */
  gap_tco2_per_t: number;
  ets_price_eur: number;
  eur_inr: number;
  illustrative_saving_inr_per_tonne: number;
  notes: string[];
}

export interface SimulateParams {
  state: string;
  shift_pct: number;
  pf_target: number | null;
  dg_cut_pct: number;
  waste_recovery_pct: number;
}

export interface LeverSavings {
  load_shift_inr: number;
  pf_correction_inr: number;
  dg_cut_inr: number;
  waste_recovery_inr: number;
  load_shift_tco2: number;
  pf_correction_tco2: number;
  dg_cut_tco2: number;
  waste_recovery_tco2: number;
}

export interface SimulateResponse {
  /** set when save=true */
  simulation_id: string | null;
  params: SimulateParams;
  tariff: TariffPreset;
  before: Scenario;
  after: Scenario;
  /** saving positive = money saved; the others are after - before */
  delta: {
    monthly_saving_inr: number;
    saving_pct: number;
    kwh_per_tonne: number;
    tco2_per_tonne: number;
    kgco2_per_lakh_va: number;
    monthly_tco2: number;
  };
  lever_savings: LeverSavings;
  fix_cards: FixCard[];
  cbam: CbamCard;
  assumptions: string[];
}

export interface PassportScopeRow {
  scope: 'Scope 1' | 'Scope 2';
  source: string;
  activity: string;
  monthly_tco2: number;
  tco2_per_tonne: number;
  after_monthly_tco2: number | null;
  after_tco2_per_tonne: number | null;
}

export interface PassportTotals {
  tco2_per_tonne: number;
  kwh_per_tonne: number;
  monthly_tco2: number;
  monthly_tonnes: number;
}

export interface PassportData {
  passport_id: string;
  /** "YYYY-MM-DD" */
  issued_on: string;
  plant: Plant;
  period: Period;
  data_source: string;
  data_notes: string[];
  factors: {
    grid: { value: number; unit: string; source: string; pill: string };
    diesel: { value: number; unit: string; source: string };
  };
  scope_table: PassportScopeRow[];
  totals: { before: PassportTotals; after: PassportTotals | null };
  sdg: {
    target: string;
    indicator: string;
    value_added_lakh_per_month: number;
    before_kgco2_per_lakh_va: number;
    after_kgco2_per_lakh_va: number | null;
  };
  simulation: {
    label: string;
    params: Record<string, unknown>;
    monthly_saving_inr: number;
    tariff_name: string;
  } | null;
  cbam: CbamCard;
  methodology: string[];
  disclaimers: string[];
}

// ---- AI copilot -------------------------------------------------------------------------------

export interface CopilotStatus {
  llm_configured: boolean;
  provider: string | null;
}

export interface CopilotBrief {
  brief_en: string;
  /** Roman-script Hinglish */
  brief_hi: string;
  llm_used: boolean;
}

export type CopilotLanguage = 'en' | 'hinglish';

export interface CopilotChatRequest {
  /** 1 to 1000 characters */
  message: string;
  /** null lets the backend detect the language from the message */
  language: CopilotLanguage | null;
}

export interface CopilotChatResponse {
  answer: string;
  /** ids of the computed facts the answer was built from */
  facts_used: string[];
  llm_used: boolean;
  model: string | null;
}
