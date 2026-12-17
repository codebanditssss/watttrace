import { useMemo } from 'react';
import type { ReactNode } from 'react';
import { motion } from 'framer-motion';
import { ArrowRight, Check, LoaderCircle } from 'lucide-react';
import type { FixCard, Scenario, SimulateResponse, TariffPreset, TodZone } from '../api/types';
import { fmtHourSpan, inr, num, signedInr, signedNum } from '../lib/format';
import { useAnimatedNumber } from '../lib/hooks';
import { Card } from './ui/card';
import { Button } from './ui/button';
import Sculpture from './Sculpture';
import { Badge } from './ui/badge';
import { Skeleton } from './ui/skeleton';
import { Slider } from '@cloudflare/kumo/components/slider';
import { Switch } from '@cloudflare/kumo/components/switch';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from './ui/select';
import { Disclosure, ErrorState, Segmented } from './shared';
import { useStore, type LeverState, RECOMMENDED_LEVERS } from '../app/store';
import { cn } from '../lib/utils';

const FALLBACK_STATES = [
  { state: 'MH', name: 'Maharashtra' },
  { state: 'TN', name: 'Tamil Nadu' },
  { state: 'GJ', name: 'Gujarat' },
];

const TOP_ACTIONS = 3;

const ZONE_BG: Record<TodZone, string> = {
  solar: 'bg-emerald-500',
  peak: 'bg-red-500',
  night: 'bg-slate-500',
  normal: 'bg-slate-300',
};

function zoneAt(tariff: TariffPreset, hour: number): { zone: TodZone; adj: number; label: string } {
  for (const w of tariff.tod) {
    const inside =
      w.start_hour <= w.end_hour ? hour >= w.start_hour && hour < w.end_hour : hour >= w.start_hour || hour < w.end_hour;
    if (inside) return { zone: w.zone, adj: w.adj_pct, label: w.label };
  }
  return { zone: 'normal', adj: 0, label: 'Normal' };
}

function TariffSummary({ tariff }: { tariff: TariffPreset }) {
  const hours = Array.from({ length: 24 }, (_, h) => zoneAt(tariff, h));
  const legend = useMemo(() => {
    const groups = new Map<string, { zone: TodZone; label: string; adj: number; spans: string[] }>();
    for (const w of tariff.tod) {
      const key = `${w.zone}|${w.adj_pct}`;
      const g = groups.get(key) ?? { zone: w.zone, label: w.label, adj: w.adj_pct, spans: [] };
      g.spans.push(fmtHourSpan(w.start_hour, w.end_hour));
      groups.set(key, g);
    }
    const order: TodZone[] = ['solar', 'peak', 'night', 'normal'];
    return [...groups.values()].sort((a, b) => order.indexOf(a.zone) - order.indexOf(b.zone));
  }, [tariff]);
  const pf = tariff.pf;

  return (
    <div>
      <dl className="grid grid-cols-3 gap-2 text-xs">
        {[
          { t: 'Billing basis', v: tariff.billing_basis, s: '' },
          { t: 'Energy', v: `₹${num(tariff.energy_rate_inr, 2)}`, s: `/${tariff.billing_basis}` },
          { t: 'Demand', v: `₹${num(tariff.demand_charge_inr_per_kva)}`, s: '/kVA' },
        ].map((c) => (
          <div key={c.t} className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5">
            <dt className="text-[11px] text-slate-500">{c.t}</dt>
            <dd className="num mt-0.5 font-semibold text-slate-900">
              {c.v}
              <span className="font-normal text-slate-500">{c.s}</span>
            </dd>
          </div>
        ))}
      </dl>

      <div className="mt-4">
        <p className="text-xs font-medium text-slate-700">Time-of-day rates</p>
        <div className="mt-2 flex h-3.5 gap-px overflow-hidden rounded-sm">
          {hours.map((z, h) => (
            <span
              key={h}
              className={cn('flex-1', ZONE_BG[z.zone])}
              title={`${String(h).padStart(2, '0')}:00 · ${z.label} · ${signedNum(z.adj)}%`}
            />
          ))}
        </div>
        <div className="num mt-1 flex justify-between text-[10px] text-slate-500">
          <span>00</span>
          <span>06</span>
          <span>12</span>
          <span>18</span>
          <span>24</span>
        </div>
        <ul className="mt-2 space-y-1 text-xs">
          {legend.map((g) => (
            <li key={`${g.zone}-${g.adj}`} className="flex items-center gap-2">
              <span className={cn('size-2 shrink-0 rounded-sm', ZONE_BG[g.zone])} aria-hidden />
              <span className="shrink-0 text-slate-700">{g.label}</span>
              <span className="num min-w-0 flex-1 truncate text-slate-500">{g.spans.join(', ')}</span>
              <span
                className={cn(
                  'num shrink-0 font-semibold',
                  g.adj < 0 ? 'text-emerald-700' : g.adj > 0 ? 'text-red-700' : 'text-slate-500',
                )}
              >
                {signedNum(g.adj)}%
              </span>
            </li>
          ))}
        </ul>
      </div>

      <p className="mt-3 text-xs leading-relaxed text-slate-500">
        {tariff.billing_basis === 'kVAh'
          ? 'Power factor is priced through kVAh billing: every unit of reactive power is billed.'
          : [
              pf.penalty_below != null
                ? `PF penalty ${num(pf.penalty_pct_per_point, 1)}% of energy charges per 0.01 below ${num(pf.penalty_below, 2)}.`
                : 'No PF penalty in this preset.',
              pf.incentive_above != null
                ? `Rebate ${num(pf.incentive_pct_per_point, 1)}% per 0.01 above ${num(pf.incentive_above, 2)}.`
                : '',
            ]
              .filter(Boolean)
              .join(' ')}{' '}
        {tariff.note.replace(/^Illustrative tariff preset,?\s*/i, '').replace(/^./, (c) => c.toUpperCase())}
      </p>
    </div>
  );
}

function Lever({
  label,
  leading,
  valueLabel,
  hint,
  value,
  min,
  max,
  step,
  onChange,
  disabled,
  alone,
  active,
}: {
  label: string;
  leading?: ReactNode;
  valueLabel: string;
  hint?: string;
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (v: number) => void;
  disabled?: boolean;
  alone?: number | null;
  active: boolean;
}) {
  const effect = active && alone != null ? alone : null;
  return (
    <div>
      <div className="flex items-center justify-between gap-3">
        <span className="flex min-w-0 items-center gap-2.5 text-[13px] leading-snug font-medium text-slate-900">
          {leading}
          {label}
        </span>
        <span className={cn('num shrink-0 text-[13px] font-semibold', disabled ? 'text-slate-400' : 'text-slate-900')}>
          {valueLabel}
        </span>
      </div>
      <Slider
        className="plan-slider mt-2"
        getAriaLabel={() => label}
        value={value}
        min={min}
        max={max}
        step={step}
        disabled={disabled}
        onValueChange={onChange}
      />
      <p
        className={cn(
          'num mt-2 text-xs',
          effect == null ? 'text-slate-500' : effect >= 0 ? 'text-emerald-700' : 'text-amber-700',
        )}
      >
        {effect == null ? 'Off' : effect >= 0 ? `Saves ${inr(effect)} / month` : `Adds ${inr(-effect)} / month`}
      </p>
      {hint ? <p className="mt-1 text-xs leading-snug text-slate-500">{hint}</p> : null}
    </div>
  );
}

function AnimatedInr({ value, className }: { value: number; className?: string }) {
  const v = useAnimatedNumber(value, true);
  return <span className={className}>{inr(v)}</span>;
}

function lakh(n: number): string {
  const abs = Math.abs(n);
  return abs >= 100000 ? `₹${num(n / 100000, 1)} lakh` : inr(n);
}

function Savings({ sim, loading }: { sim: SimulateResponse; loading: boolean }) {
  const { before, after, delta } = sim;
  const saving = delta.monthly_saving_inr;
  const billMax = Math.max(before.monthly_cost_inr, after.monthly_cost_inr, 1e-9);
  const billLower = after.monthly_cost_inr < before.monthly_cost_inr;
  const billSame = Math.abs(after.monthly_cost_inr - before.monthly_cost_inr) < 0.5;
  const carbonChange = before.tco2_per_tonne !== 0 ? ((after.tco2_per_tonne - before.tco2_per_tonne) / before.tco2_per_tonne) * 100 : 0;
  const carbonSame = Math.abs(carbonChange) < 0.05;
  const carbonLower = after.tco2_per_tonne < before.tco2_per_tonne;

  return (
    <Card className="savings-stage p-5 sm:p-6">
      <div className="balance">
      <div>
      <p className="flex items-center gap-2 text-[13px] font-medium text-slate-600">
        Monthly savings
        <LoaderCircle
          className={cn('size-3.5 animate-spin text-slate-500 transition-opacity', loading ? 'opacity-100' : 'opacity-0')}
          aria-hidden
        />
      </p>
      <p className="mt-1 flex flex-wrap items-baseline gap-x-2">
        <AnimatedInr
          value={saving}
          className={cn(
            'text-[40px] leading-[48px] font-semibold tracking-[-0.03em] tabular-nums sm:text-[52px] sm:leading-[60px]',
            saving > 0 ? 'text-emerald-700' : saving < 0 ? 'text-red-600' : 'text-slate-900',
          )}
        />
      </p>
      <p className="mt-1 text-[13px] text-slate-600">
        <span className="font-medium text-slate-900 tabular-nums">{num(delta.saving_pct, 1)}%</span> of your monthly bill ·{' '}
        <span className="font-medium text-slate-900 tabular-nums">{lakh(saving * 12)}</span> a year
      </p>

      </div>
      <Sculpture form="stack" value={Math.min(1, Math.max(0, delta.saving_pct / 20))} />
      </div>
      <div className="mt-5 border-t border-slate-200 pt-4">
        <h3 className="text-[13px] font-semibold text-slate-900">Monthly bill</h3>
        <div className="mt-2.5 space-y-2">
          {[
            { label: 'Before', value: before.monthly_cost_inr, color: 'bg-slate-300' },
            {
              label: 'After',
              value: after.monthly_cost_inr,
              color: billSame ? 'bg-slate-300' : billLower ? 'bg-emerald-500' : 'bg-red-500',
            },
          ].map((r) => (
            <div key={r.label} className="grid grid-cols-[46px_minmax(0,1fr)_auto] items-center gap-3">
              <span className="text-[13px] text-slate-600">{r.label}</span>
              <span className="h-6 overflow-hidden rounded-md bg-slate-100">
                <motion.span
                  className={cn('block h-full rounded-md', r.color)}
                  initial={false}
                  animate={{ scaleX: r.value / billMax }}
                  style={{ transformOrigin: 'left' }}
                  transition={{ duration: 0.5, ease: 'easeOut' }}
                />
              </span>
              <span className="num min-w-[92px] text-right text-[13px] font-semibold text-slate-900">{inr(r.value)}</span>
            </div>
          ))}
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-slate-200 pt-4 text-[13px]">
        <span className="text-slate-600">Carbon per tonne</span>
        <span className="flex items-center gap-2">
          <span className="num text-slate-500">{num(before.tco2_per_tonne, 3)}</span>
          <ArrowRight className="size-3.5 text-slate-400" aria-hidden />
          <span className={cn('num font-semibold', carbonLower && !carbonSame ? 'text-emerald-700' : 'text-slate-900')}>
            {num(after.tco2_per_tonne, 3)} tCO2
          </span>
          <Badge variant={carbonSame ? 'slate' : carbonLower ? 'emerald' : 'red'} className="num h-5 px-2 text-[11px] font-semibold">
            {signedNum(carbonChange, 1)}%
          </Badge>
        </span>
      </div>
    </Card>
  );
}

function ActionRow({ card, rank, lang }: { card: FixCard; rank: number; lang: 'en' | 'hi' }) {
  const title = lang === 'hi' ? card.title_hi || card.title_en : card.title_en;
  const body = lang === 'hi' ? card.body_hi || card.body_en : card.body_en;
  const htmlLang = lang === 'hi' ? 'hi-Latn' : 'en';
  return (
    <li className="grid grid-cols-[28px_minmax(0,1fr)] gap-x-3 gap-y-2 py-4 sm:grid-cols-[28px_minmax(0,1fr)_auto]">
      <span className="num flex size-7 items-center justify-center rounded-full bg-slate-900 text-xs font-semibold text-white" aria-hidden>
        {rank}
      </span>
      <div className="min-w-0">
        <h3 className="text-sm leading-snug font-semibold text-slate-900" lang={htmlLang}>
          {title}
        </h3>
        <p className="mt-1 text-[13px] leading-relaxed text-slate-600" lang={htmlLang}>
          {body}
        </p>
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <Badge variant="slate" className="h-5 px-2 text-[11px]">
            {card.effort}
          </Badge>
          {card.adeetie_eligible ? (
            <Badge variant="default" className="h-5 px-2 text-[11px]" title={card.adeetie_label}>
              <Check className="size-3" aria-hidden />
              ADEETIE-eligible
            </Badge>
          ) : null}
        </div>
      </div>
      <div className="col-start-2 sm:col-start-3 sm:text-right">
        <p className="num text-base font-semibold text-emerald-700">{inr(card.monthly_saving_inr)}</p>
        <p className="text-xs text-slate-500">saved / month</p>
      </div>
    </li>
  );
}

function DeltaRow({
  label,
  before,
  after,
  format,
  delta,
  higherIsBetter,
  strong,
}: {
  label: ReactNode;
  before: number;
  after: number;
  format: (n: number) => string;
  delta: (n: number) => string;
  higherIsBetter?: boolean;
  strong?: boolean;
}) {
  const d = after - before;
  const flat = delta(d) === delta(0);
  const good = higherIsBetter ? d > 0 : d < 0;
  return (
    <tr className={cn('border-t border-slate-100', strong && 'font-semibold')}>
      <th scope="row" className={cn('py-1.5 pr-2 text-left font-normal text-slate-600', strong && 'font-semibold text-slate-900')}>
        {label}
      </th>
      <td className="num py-1.5 pl-2 text-right text-slate-500">{format(before)}</td>
      <td className="num py-1.5 pl-2 text-right text-slate-900">{format(after)}</td>
      <td className={cn('num w-[84px] py-1.5 pl-2 text-right', flat ? 'text-slate-500' : good ? 'text-emerald-700' : 'text-amber-700')}>
        {flat ? '–' : delta(d)}
      </td>
    </tr>
  );
}

function TableHead({ title }: { title: string }) {
  return (
    <thead>
      <tr className="text-[11px] text-slate-500">
        <th scope="col" className="pb-1.5 text-left text-xs font-medium text-slate-700">
          {title}
        </th>
        <th scope="col" className="pb-1.5 pl-2 text-right font-medium">
          Before
        </th>
        <th scope="col" className="pb-1.5 pl-2 text-right font-medium">
          After
        </th>
        <th scope="col" className="pb-1.5 pl-2 text-right font-medium">
          Change
        </th>
      </tr>
    </thead>
  );
}

function Details({ sim, tariff }: { sim: SimulateResponse; tariff: TariffPreset | null }) {
  const { before, after } = sim;
  const cb = (s: Scenario) => s.cost_breakdown;
  const kvah = sim.tariff.billing_basis === 'kVAh';
  const d0 = (n: number) => signedNum(n, 0);
  const d1 = (n: number) => signedNum(n, 1);
  const d3 = (n: number) => signedNum(n, 3);

  return (
    <div className="space-y-6 pt-4 pb-2">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[420px] text-xs">
          <TableHead title="Bill breakdown, ₹ per month" />
          <tbody>
            <DeltaRow label="Energy charge" before={cb(before).energy_inr} after={cb(after).energy_inr} format={inr} delta={signedInr} />
            <DeltaRow
              label="Time-of-day adjustment"
              before={cb(before).tod_adjustment_inr}
              after={cb(after).tod_adjustment_inr}
              format={inr}
              delta={signedInr}
            />
            <DeltaRow
              label={kvah ? 'Reactive power (kVAh billing)' : 'Power factor penalty or rebate'}
              before={cb(before).pf_or_kvah_inr}
              after={cb(after).pf_or_kvah_inr}
              format={inr}
              delta={signedInr}
            />
            <DeltaRow label="Demand charge" before={cb(before).demand_inr} after={cb(after).demand_inr} format={inr} delta={signedInr} />
            <DeltaRow label="Diesel for DG" before={cb(before).diesel_inr} after={cb(after).diesel_inr} format={inr} delta={signedInr} />
            <DeltaRow strong label="Total" before={before.monthly_cost_inr} after={after.monthly_cost_inr} format={inr} delta={signedInr} />
          </tbody>
        </table>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[420px] text-xs">
          <TableHead title="Efficiency and carbon" />
          <tbody>
            <DeltaRow label="kWh per tonne" before={before.kwh_per_tonne} after={after.kwh_per_tonne} format={(n) => num(n, 1)} delta={d1} />
            <DeltaRow
              label="Scope 1 tCO2 per tonne"
              before={before.scope1_tco2_per_tonne}
              after={after.scope1_tco2_per_tonne}
              format={(n) => num(n, 3)}
              delta={d3}
            />
            <DeltaRow
              label="Scope 2 tCO2 per tonne"
              before={before.scope2_tco2_per_tonne}
              after={after.scope2_tco2_per_tonne}
              format={(n) => num(n, 3)}
              delta={d3}
            />
            <DeltaRow
              label="Average power factor"
              before={before.avg_power_factor}
              after={after.avg_power_factor}
              format={(n) => num(n, 3)}
              delta={d3}
              higherIsBetter
            />
            <DeltaRow label="Peak demand, kVA" before={before.peak_kva} after={after.peak_kva} format={(n) => num(n, 0)} delta={d0} />
          </tbody>
        </table>
      </div>

      {tariff ? (
        <section>
          <h4 className="text-xs font-medium text-slate-700">
            Tariff: {tariff.name} <span className="font-normal text-slate-500">· {tariff.discom}</span>
          </h4>
          <div className="mt-2">
            <TariffSummary tariff={tariff} />
          </div>
        </section>
      ) : null}

      {sim.assumptions.length > 0 ? (
        <section>
          <h4 className="text-xs font-medium text-slate-700">Assumptions</h4>
          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-xs leading-relaxed text-slate-600">
            {sim.assumptions.map((a, i) => (
              <li key={i}>{a}</li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

function SavingsSkeleton() {
  return (
    <Card className="p-5 sm:p-6" aria-busy="true">
      <Skeleton className="h-4 w-32" />
      <Skeleton className="mt-3 h-12 w-64 max-w-full" />
      <Skeleton className="mt-3 h-4 w-56 max-w-full" />
      <Skeleton className="mt-6 h-6" />
      <Skeleton className="mt-2 h-6" />
      <Skeleton className="mt-6 h-5" />
    </Card>
  );
}

export default function Simulator() {
  const { tariffs, tariffsError, retryTariffs, state, setState, levers, setLevers, sim, retrySim, analysisReady, lang, setLang } =
    useStore();

  const presets = tariffs?.presets ?? null;
  const tariff = presets?.find((p) => p.state === state) ?? (sim.data?.tariff.state === state ? sim.data.tariff : null);
  const states = presets?.length ? presets.map((p) => ({ state: p.state as string, name: p.name })) : FALLBACK_STATES;
  const set = (patch: Partial<LeverState>) => setLevers({ ...levers, ...patch });
  const ls = sim.data?.lever_savings ?? null;
  const simData = sim.data;
  const simError = sim.error;

  const actions = useMemo(
    () => (simData ? [...simData.fix_cards].sort((a, b) => b.monthly_saving_inr - a.monthly_saving_inr) : []),
    [simData],
  );
  const topActions = actions.slice(0, TOP_ACTIONS);
  const moreActions = actions.slice(TOP_ACTIONS);

  return (
    <div className="simulation grid grid-cols-1 items-start gap-5 lg:grid-cols-[minmax(340px,.83fr)_minmax(0,1.6fr)]">
      <div className="min-w-0 space-y-4 lg:col-start-2 lg:row-start-1">
        {simError && !simData ? (
          <ErrorState
            title="The savings could not be calculated"
            detail={[simError.message, ...simError.errors].filter(Boolean).join(' — ')}
            onRetry={retrySim}
          />
        ) : !simData ? (
          <SavingsSkeleton />
        ) : (
          <>
            {simError ? (
              <ErrorState
                title="The last change could not be calculated. Showing the previous result."
                detail={simError.message}
                onRetry={retrySim}
              />
            ) : null}
            <Savings sim={simData} loading={sim.loading} />
          </>
        )}
      </div>

      <Card className="controls min-w-0 p-5 lg:sticky lg:top-24 lg:col-start-1 lg:row-span-2 lg:row-start-1">
        <label className="flex flex-col gap-1.5">
          <span className="text-[13px] font-medium text-slate-900">State tariff</span>
          <Select value={state} onValueChange={setState}>
            <SelectTrigger aria-label="State tariff">
              <SelectValue placeholder="Select state" />
            </SelectTrigger>
            <SelectContent>
              {states.map((s) => (
                <SelectItem key={s.state} value={s.state}>
                  {s.state} · {s.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </label>
        {tariffsError ? (
          <div className="mt-3">
            <ErrorState title="Tariff presets could not be loaded" detail={tariffsError.message} onRetry={retryTariffs} />
          </div>
        ) : null}

        <div className="mt-5 flex items-center justify-between gap-2 border-t border-slate-200 pt-4">
          <h2 className="text-[13px] font-semibold text-slate-900">Adjust the plan</h2>
          <Button variant="ghost" size="sm" className="-mr-2" onClick={() => setLevers(RECOMMENDED_LEVERS)}>
            Recommended
          </Button>
        </div>

        <div className="mt-3 space-y-6">
          <Lever
            label="Move load to 10 AM–4 PM"
            valueLabel={`${levers.shift_pct}%`}
            value={levers.shift_pct}
            min={0}
            max={100}
            step={5}
            onChange={(v) => set({ shift_pct: v })}
            alone={ls?.load_shift_inr}
            active={levers.shift_pct > 0}
          />
          <Lever
            label="Correct power factor"
            leading={<Switch checked={levers.pf_on} onCheckedChange={(v) => set({ pf_on: v })} aria-label="Correct power factor" />}
            valueLabel={levers.pf_target.toFixed(2)}
            value={levers.pf_target}
            min={0.9}
            max={0.99}
            step={0.01}
            onChange={(v) => set({ pf_target: Number(v.toFixed(2)) })}
            disabled={!levers.pf_on}
            alone={ls?.pf_correction_inr}
            active={levers.pf_on}
          />
          <Lever
            label="Run the diesel generator less"
            valueLabel={`${levers.dg_cut_pct}%`}
            value={levers.dg_cut_pct}
            min={0}
            max={100}
            step={5}
            onChange={(v) => set({ dg_cut_pct: v })}
            alone={ls?.dg_cut_inr}
            active={levers.dg_cut_pct > 0}
          />
        </div>

        <div className="mt-5 border-t border-slate-200">
          <div className="pt-4">
            <Lever
              label="Recover flagged waste"
              valueLabel={`${levers.waste_recovery_pct}%`}
              hint={
                analysisReady
                  ? 'Assumes the flagged over-consumption can be switched off.'
                  : 'Available once the waste analysis has finished.'
              }
              value={levers.waste_recovery_pct}
              min={0}
              max={100}
              step={5}
              onChange={(v) => set({ waste_recovery_pct: v })}
              disabled={!analysisReady}
              alone={ls?.waste_recovery_inr}
              active={analysisReady && levers.waste_recovery_pct > 0}
            />
          </div>
        </div>
      </Card>

      {simData ? (
        <div className="min-w-0 space-y-4 lg:col-start-2">
          <Card className="p-5 sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-[15px] font-semibold text-slate-900">Do these first</h2>
              <Segmented
                ariaLabel="Language"
                options={[
                  { value: 'en' as const, label: 'English' },
                  { value: 'hi' as const, label: 'Hinglish' },
                ]}
                value={lang}
                onChange={setLang}
              />
            </div>
            {actions.length === 0 ? (
              <p className="mt-3 rounded-xl border border-dashed border-slate-300 px-4 py-6 text-center text-[13px] text-slate-500">
                No action produces a saving on this tariff with the current data.
              </p>
            ) : (
              <>
                <ol className="mt-1 divide-y divide-slate-100">
                  {topActions.map((c, i) => (
                    <ActionRow key={c.id} card={c} rank={i + 1} lang={lang} />
                  ))}
                </ol>
                {moreActions.length > 0 ? (
                  <Disclosure label="More actions" className="border-t border-slate-100 pt-4">
                    <ol start={TOP_ACTIONS + 1} className="divide-y divide-slate-100">
                      {moreActions.map((c, i) => (
                        <ActionRow key={c.id} card={c} rank={TOP_ACTIONS + i + 1} lang={lang} />
                      ))}
                    </ol>
                  </Disclosure>
                ) : null}
              </>
            )}
          </Card>

          <Card className="px-5 py-4 sm:px-6">
            <Disclosure label="Details" triggerClassName="flex w-full justify-between">
              <Details sim={simData} tariff={tariff} />
            </Disclosure>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
