import { motion } from 'framer-motion';
import type { CbamCard as CbamCardData } from '../api/types';
import { inr, num } from '../lib/format';
import { Segmented, SourcePill } from './shared';
import { Card } from './ui/card';
import { cn } from '../lib/utils';

function Bar({ segments, trackLabel }: { segments: { widthPct: number; className: string; label: string }[]; trackLabel: string }) {
  return (
    <div className="mt-1 flex h-4 overflow-hidden rounded-sm bg-slate-100" role="img" aria-label={trackLabel}>
      {segments.map((s, i) => (
        <motion.span
          key={i}
          className={cn('h-full', s.className)}
          initial={false}
          animate={{ width: `${s.widthPct}%` }}
          transition={{ duration: 0.5, ease: 'easeOut' }}
          title={s.label}
        />
      ))}
    </div>
  );
}

export function CbamCard({
  cbam,
  onYear,
  framed = true,
}: {
  cbam: CbamCardData;
  /** When given, the mark-up years become a selector. */
  onYear?: (year: number) => void;
  framed?: boolean;
}) {
  const scaleMax = Math.max(cbam.default_with_markup_tco2_per_t, cbam.actual_tco2_per_t, 0.001) * 1.04;
  const w = (v: number) => Math.max(0, (v / scaleMax) * 100);
  const below = cbam.gap_tco2_per_t >= 0;
  const markupPart = Math.max(0, cbam.default_with_markup_tco2_per_t - cbam.default_tco2_per_t);

  const body = (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-[13px] font-semibold text-slate-900">CBAM: default value versus your actual</h3>
          <SourcePill kind="cbam" />
        </div>
        {onYear && cbam.markups.length > 0 ? (
          <Segmented
            ariaLabel="CBAM mark-up year"
            options={cbam.markups.map((m) => ({ value: String(m.year), label: `${m.year} +${num(m.pct)}%` }))}
            value={String(cbam.year)}
            onChange={(v) => onYear(Number(v))}
          />
        ) : (
          <span className="num text-[11px] text-slate-500">
            {cbam.year} · default +{num(cbam.markup_pct)}% mark-up
          </span>
        )}
      </div>

      <div className="mt-3 space-y-2.5">
        <div>
          <div className="flex items-baseline justify-between gap-3 text-xs">
            <span className="text-slate-600">
              Default value <span className="num">{num(cbam.default_tco2_per_t, 2)}</span> +{' '}
              <span className="num">{num(cbam.markup_pct)}%</span> mark-up
            </span>
            <span className="num font-semibold text-slate-900">{num(cbam.default_with_markup_tco2_per_t, 3)} tCO2/t</span>
          </div>
          <Bar
            trackLabel={`Default with mark-up ${num(cbam.default_with_markup_tco2_per_t, 3)} tCO2 per tonne`}
            segments={[
              { widthPct: w(cbam.default_tco2_per_t), className: 'bg-slate-400', label: 'CBAM default value' },
              { widthPct: w(markupPart), className: 'bg-amber-500', label: `Mark-up ${num(markupPart, 3)} tCO2/t` },
            ]}
          />
        </div>
        <div>
          <div className="flex items-baseline justify-between gap-3 text-xs">
            <span className="text-slate-600">
              Your actual: precursor <span className="num">{num(cbam.actual_breakdown.precursor_tco2_per_t, 2)}</span> + own
              direct <span className="num">{num(cbam.actual_breakdown.own_direct_tco2_per_t, 3)}</span>
            </span>
            <span className="num font-semibold text-slate-900">{num(cbam.actual_tco2_per_t, 3)} tCO2/t</span>
          </div>
          <Bar
            trackLabel={`Your actual ${num(cbam.actual_tco2_per_t, 3)} tCO2 per tonne`}
            segments={[
              {
                widthPct: w(cbam.actual_breakdown.precursor_tco2_per_t),
                className: 'bg-slate-300',
                label: 'Precursor (user input)',
              },
              {
                widthPct: Math.max(1, w(cbam.actual_breakdown.own_direct_tco2_per_t)),
                className: 'bg-slate-900',
                label: 'Own direct emissions (Scope 1)',
              },
            ]}
          />
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-x-6 gap-y-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5">
        <p className="text-xs text-slate-600">
          <span className={cn('num text-sm font-semibold', below ? 'text-emerald-700' : 'text-red-600')}>
            {num(Math.abs(cbam.gap_tco2_per_t), 3)} tCO2/t
          </span>{' '}
          {below ? 'below' : 'above'} the default with mark-up
        </p>
        <p className="text-xs text-slate-600">
          Illustrative saving{' '}
          <span className="num text-sm font-semibold text-emerald-700">{inr(cbam.illustrative_saving_inr_per_tonne)}</span> per
          tonne
          <span className="num text-slate-500">
            {' '}
            at €{num(cbam.ets_price_eur)}/tCO2, ₹{num(cbam.eur_inr)}/€
          </span>
        </p>
      </div>

      <p className="mt-2.5 text-[11px] leading-snug text-slate-500">
        Scope 2 (purchased electricity){' '}
        <span className="num font-medium text-slate-700">{num(cbam.own_indirect_tco2_per_t, 3)} tCO2/t</span> is shown
        separately and is not counted in this comparison.
      </p>

      {cbam.notes.length > 0 ? (
        <details className="group mt-2 text-[11px] text-slate-500">
          <summary className="inline-flex list-none items-center gap-1 font-medium text-slate-600 hover:text-slate-900 [&::-webkit-details-marker]:hidden">
            <span className="transition-transform group-open:rotate-90">›</span>
            Notes and assumptions ({cbam.notes.length})
          </summary>
          <ul className="mt-1.5 list-disc space-y-1 pl-4 leading-snug">
            {cbam.notes.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        </details>
      ) : null}
    </>
  );

  return framed ? <Card className="p-4">{body}</Card> : <div>{body}</div>;
}
