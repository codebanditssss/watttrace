import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { motion } from 'framer-motion';
import { ChevronLeft, ChevronRight, Info, X } from 'lucide-react';
import { api, isAbort, toApiError } from '../api/client';
import type { ApiError } from '../api/client';
import type { ExplainResponse, WasteWindow } from '../api/types';
import { fmtHours, fmtRange, fmtWeekday, inr, num, signedNum } from '../lib/format';
import { Sheet, SheetContent, SheetDescription, SheetTitle } from './ui/sheet';
import { Button } from './ui/button';
import { Skeleton } from './ui/skeleton';
import { ErrorState, SourcePill, ZoneChip } from './shared';
import { cn } from '../lib/utils';

const SHAP_DISCLAIMER = 'Model attribution, not proven physical cause.';

export function ShapDrawer({
  uploadId,
  window: w,
  rank,
  total,
  onClose,
  onStep,
}: {
  uploadId: string;
  window: WasteWindow;
  rank: number;
  total: number;
  onClose: () => void;
  onStep: (dir: -1 | 1) => void;
}) {
  const [data, setData] = useState<ExplainResponse | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const ctrl = new AbortController();
    setData(null);
    setError(null);
    api
      .explain(uploadId, w.window_id, ctrl.signal)
      .then((d) => {
        if (!ctrl.signal.aborted) setData(d);
      })
      .catch((e) => {
        if (isAbort(e) || ctrl.signal.aborted) return;
        setError(toApiError(e));
      });
    return () => ctrl.abort();
  }, [uploadId, w.window_id, attempt]);

  const max = Math.max(w.actual_kwh, w.expected_kwh, 1);

  return (
    <Sheet open onOpenChange={(open) => (!open ? onClose() : undefined)}>
      <SheetContent hideClose aria-describedby={undefined} className="w-[560px]">
        <motion.div
          className="flex h-full min-h-0 flex-col"
          initial={{ x: 48, opacity: 0 }}
          animate={{ x: 0, opacity: 1 }}
          transition={{ duration: 0.22, ease: 'easeOut' }}
        >
          <header className="flex items-start gap-3 border-b border-slate-200 px-5 py-4">
            <div className="min-w-0 flex-1">
              <p className="flex items-center gap-2 text-[10px] font-semibold tracking-[0.09em] text-slate-500 uppercase">
                SHAP inspector
                <span className="num font-medium tracking-normal text-slate-500 normal-case">
                  #{rank} of {total} by ₹
                </span>
              </p>
              <SheetTitle className="mt-1.5 leading-snug">{w.headline}</SheetTitle>
              <SheetDescription className="num mt-1">
                {fmtWeekday(w.start)} {fmtRange(w.start, w.end)}
              </SheetDescription>
            </div>
            <div className="flex shrink-0 items-center gap-1">
              <Button
                variant="outline"
                size="icon"
                onClick={() => onStep(-1)}
                disabled={rank <= 1}
                aria-label="Previous window by rupee excess"
              >
                <ChevronLeft />
              </Button>
              <Button
                variant="outline"
                size="icon"
                onClick={() => onStep(1)}
                disabled={rank >= total}
                aria-label="Next window by rupee excess"
              >
                <ChevronRight />
              </Button>
              <Button variant="outline" size="icon" onClick={onClose} aria-label="Close inspector" className="ml-1">
                <X />
              </Button>
            </div>
          </header>

          <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
            <div className="grid grid-cols-3 gap-2.5">
              <Stat label="Excess cost" value={inr(w.excess_inr)} tone="red" pills={<SourcePill kind="tariff" />} />
              <Stat
                label="Excess energy"
                value={`+${num(w.excess_kwh, 1)}`}
                unit="kWh"
                sub={`+${num(w.excess_pct, 1)}% vs expected`}
                tone="red"
                pills={<SourcePill kind="model" />}
              />
              <Stat label="Excess CO2" value={num(w.excess_kgco2, 1)} unit="kg" pills={<SourcePill kind="cea" />} />
            </div>

            <div className="mt-4 space-y-1.5">
              <BarRow label="Actual" value={w.actual_kwh} max={max} color="bg-slate-900" />
              <BarRow label="Expected" value={w.expected_kwh} max={max} color="bg-slate-400" />
            </div>

            <dl className="mt-4 grid grid-cols-5 gap-x-3 gap-y-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs">
              <Fact label="Duration" value={<span className="num">{fmtHours(w.duration_hours)}</span>} />
              <Fact label="Shift" value={w.shift} />
              <Fact label="Load type" value={w.load_type} />
              <Fact label="Zone" value={<ZoneChip zone={w.tod_zone} />} />
              <Fact label="Peak z" value={<span className="num">{num(w.peak_z, 2)}</span>} />
            </dl>

            <section className="mt-6" aria-labelledby="shap-waterfall">
              <div className="flex items-center justify-between gap-2">
                <h3 id="shap-waterfall" className="text-[13px] font-semibold text-slate-900">
                  What the model weighs
                </h3>
                <SourcePill kind="model" />
              </div>
              <p className="mt-0.5 text-[11px] text-slate-500">
                From the model's baseline to its output for this window, per feature (kWh).
              </p>

              <div className="mt-3">
                {error ? (
                  <ErrorState
                    title="The explanation could not be loaded"
                    detail={[error.message, ...error.errors].filter(Boolean).join(' — ')}
                    onRetry={() => setAttempt((a) => a + 1)}
                  />
                ) : data ? (
                  <Waterfall data={data} />
                ) : (
                  <div className="space-y-3" aria-busy="true" aria-label="Loading explanation">
                    {Array.from({ length: 7 }).map((_, i) => (
                      <div key={i} className="grid grid-cols-[184px_minmax(0,1fr)_62px] items-center gap-3">
                        <Skeleton className="h-3.5 w-28" />
                        <Skeleton className="h-4" />
                        <Skeleton className="h-3.5 w-12 justify-self-end" />
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </section>

            {data ? (
              <section className="mt-5 space-y-3">
                <div className="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-3">
                  <p className="text-[13px] leading-relaxed text-slate-700">{data.summary_en}</p>
                </div>
                <p className="text-[11px] leading-relaxed text-slate-500">{data.method}</p>
              </section>
            ) : null}
          </div>

          <footer className="flex items-start gap-2 border-t border-slate-200 bg-slate-50 px-5 py-3 text-xs text-slate-600">
            <Info className="mt-px size-4 shrink-0 text-slate-500" />
            <p>
              <span className="font-semibold text-slate-800">{data?.disclaimer || SHAP_DISCLAIMER}</span> Treat it as a
              pointer for where to look on the shop floor.
            </p>
          </footer>
        </motion.div>
      </SheetContent>
    </Sheet>
  );
}

function Stat({
  label,
  value,
  unit,
  sub,
  tone,
  pills,
}: {
  label: string;
  value: string;
  unit?: string;
  sub?: string;
  tone?: 'red';
  pills?: ReactNode;
}) {
  return (
    <div className="flex min-w-0 flex-col rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5">
      <p className="text-[11px] font-medium text-slate-500">{label}</p>
      <p className="mt-1 flex items-baseline gap-1 whitespace-nowrap">
        <span className={cn('num text-lg leading-6 font-semibold', tone === 'red' ? 'text-red-700' : 'text-slate-900')}>{value}</span>
        {unit ? <span className="text-[11px] text-slate-500">{unit}</span> : null}
      </p>
      <p className="num mt-0.5 min-h-4 text-[11px] leading-tight text-slate-500">{sub}</p>
      {pills ? <div className="mt-auto flex flex-wrap gap-1 pt-1.5">{pills}</div> : null}
    </div>
  );
}

function BarRow({ label, value, max, color }: { label: string; value: number; max: number; color: string }) {
  return (
    <div className="grid grid-cols-[64px_minmax(0,1fr)_92px] items-center gap-3 text-xs">
      <span className="text-slate-500">{label}</span>
      <span className="h-2.5 overflow-hidden rounded-sm bg-slate-100">
        <motion.span
          className={cn('block h-full rounded-sm', color)}
          initial={{ scaleX: 0 }}
          animate={{ scaleX: Math.max(0.01, value / max) }}
          style={{ transformOrigin: 'left' }}
          transition={{ duration: 0.5, ease: 'easeOut' }}
        />
      </span>
      <span className="num text-right font-medium text-slate-800">{num(value, 1)} kWh</span>
    </div>
  );
}

function Fact({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-[10px] font-medium tracking-wide text-slate-500 uppercase">{label}</dt>
      <dd className="mt-0.5 truncate font-medium text-slate-700">{value}</dd>
    </div>
  );
}

function Waterfall({ data }: { data: ExplainResponse }) {
  let cum = data.base_kwh;
  const steps = data.contributions.map((c) => {
    const from = cum;
    cum += c.shap_kwh;
    return { c, from, to: cum };
  });
  const pts = [data.base_kwh, data.modelled_kwh, ...steps.flatMap((s) => [s.from, s.to])];
  const minPt = Math.min(...pts);
  const maxPt = Math.max(...pts);
  const zeroBased = minPt >= 0 && minPt < maxPt * 0.75;
  const pad = (maxPt - minPt) * 0.06 || 1;
  const lo = zeroBased ? 0 : minPt - pad;
  const hi = maxPt + pad;
  const x = (v: number) => ((v - lo) / (hi - lo)) * 100;
  const baseX = x(data.base_kwh);

  const track = (children: ReactNode) => (
    <div className="relative h-full min-h-7 self-stretch">
      <span className="absolute inset-y-0 border-l border-dashed border-slate-300" style={{ left: `${baseX}%` }} aria-hidden />
      {children}
    </div>
  );

  const total = (label: string, sub: string, value: number, color: string) => (
    <div className="grid grid-cols-[184px_minmax(0,1fr)_62px] items-center gap-3 py-1">
      <div className="min-w-0">
        <p className="truncate text-xs font-semibold text-slate-900">{label}</p>
        <p className="truncate text-[10px] text-slate-500">{sub}</p>
      </div>
      {track(
        zeroBased ? (
          <span
            className={cn('absolute top-1/2 left-0 h-3.5 -translate-y-1/2 rounded-sm', color)}
            style={{ width: `${Math.max(0.5, x(value))}%` }}
          />
        ) : (
          <span
            className={cn('absolute top-1/2 h-4 w-1 -translate-x-1/2 -translate-y-1/2 rounded-sm', color)}
            style={{ left: `${x(value)}%` }}
          />
        ),
      )}
      <span className="num text-right text-xs font-semibold text-slate-900">{num(value, 1)}</span>
    </div>
  );

  return (
    <div>
      {total('Baseline', "Model's average output", data.base_kwh, 'bg-slate-300')}
      {steps.map(({ c, from, to }, i) => {
        const left = x(Math.min(from, to));
        const width = Math.abs(x(to) - x(from));
        const other = c.feature === 'other';
        const up = c.shap_kwh >= 0;
        const blank = (v: string | null | undefined) => !v || v === '–' || v === '-';
        const hasValue = !blank(c.value);
        return (
          <div key={`${c.feature}-${i}`} className="grid grid-cols-[184px_minmax(0,1fr)_62px] items-center gap-3 py-1">
            <div className="min-w-0">
              <p className="text-xs leading-tight font-medium text-slate-800">{c.label}</p>
              <p className="truncate text-[10px] text-slate-500" title={hasValue ? `${c.value} (typical ${c.typical})` : undefined}>
                {hasValue ? (
                  <>
                    <span className="num text-slate-600">{c.value}</span>
                    {!blank(c.typical) ? (
                      <>
                        {' '}
                        · typical <span className="num">{c.typical}</span>
                      </>
                    ) : null}
                  </>
                ) : (
                  ' '
                )}
              </p>
            </div>
            {track(
              <motion.span
                className={cn(
                  'absolute top-1/2 h-3.5 -translate-y-1/2 rounded-sm',
                  other ? "bg-slate-300" : up ? "bg-amber-500" : "bg-slate-600",
                )}
                initial={{ width: 0 }}
                animate={{ width: `max(2px, ${width}%)` }}
                style={{ left: `${left}%` }}
                transition={{ duration: 0.35, ease: 'easeOut' }}
              />,
            )}
            <span className={cn('num text-right text-xs font-medium', other ? 'text-slate-600' : up ? "text-amber-700" : "text-slate-700")}>
              {signedNum(c.shap_kwh, 1)}
            </span>
          </div>
        );
      })}
      {total('Modelled load', 'Baseline plus all steps', data.modelled_kwh, 'bg-slate-900')}
      <div className="mt-1 grid grid-cols-[184px_minmax(0,1fr)_62px] gap-3">
        <span />
        <div className="num flex justify-between border-t border-slate-200 pt-1 text-[10px] text-slate-500">
          <span>{num(lo, 0)}</span>
          <span>{num(hi, 0)} kWh</span>
        </div>
        <span />
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-slate-500">
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2 rounded-sm bg-amber-500" /> pushes load up
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2 rounded-sm bg-slate-600" /> pulls load down
        </span>
        <span className="ml-auto">
          Metered <span className="num text-slate-700">{num(data.actual_kwh, 1)}</span> · expected{' '}
          <span className="num text-slate-700">{num(data.expected_kwh, 1)}</span> kWh
        </span>
      </div>
    </div>
  );
}
