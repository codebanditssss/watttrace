import type { ReactNode } from 'react';
import type { AnalyzeResponse } from '../api/types';
import { Card } from './ui/card';
import { Skeleton } from './ui/skeleton';
import { inr, num } from '../lib/format';
import { useAnimatedNumber } from '../lib/hooks';
import { cn } from '../lib/utils';
import { Activity, Cloud, IndianRupee, type LucideIcon } from 'lucide-react';

function KpiCard({
  label,
  loading,
  value,
  unit,
  tone,
  note,
  icon: Icon,
}: {
  label: string;
  loading: boolean;
  value: string;
  unit?: string;
  tone?: 'red';
  note: ReactNode;
  icon: LucideIcon;
}) {
  return (
    <Card className="min-w-0 p-5">
      <p className="flex items-center gap-2 text-[13px] font-medium text-slate-600"><Icon size={16} />{label}</p>
      {loading ? (
        <div className="mt-2.5 space-y-2" aria-busy="true">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-4 w-1/2" />
        </div>
      ) : (
        <>
          <p
            className={cn(
              'mt-3 text-[30px] leading-9 font-semibold tracking-[-0.02em] break-words tabular-nums',
              tone === 'red' ? 'text-[var(--signal-text)]' : 'text-slate-900',
            )}
          >
            {value}
            {unit ? <span className="ml-1.5 text-sm font-medium tracking-normal text-slate-500">{unit}</span> : null}
          </p>
          <p className="mt-1 min-h-4 text-xs text-slate-500">{note}</p>
        </>
      )}
    </Card>
  );
}

export default function KpiStrip({ analysis, loading }: { analysis: AnalyzeResponse | null; loading: boolean }) {
  const k = analysis?.kpis;
  const ready = Boolean(k);
  const waste = useAnimatedNumber(k?.monthly_waste_inr ?? 0, ready);
  const intensity = useAnimatedNumber(k?.tco2_per_tonne ?? 0, ready);
  const pfPenalty = useAnimatedNumber(k?.pf.monthly_penalty_inr ?? 0, ready);

  return (
    <section aria-label="Key numbers" className="grid grid-cols-1 gap-3 md:grid-cols-3">
      <KpiCard
        label="Avoidable cost / month"
        icon={IndianRupee}
        loading={loading}
        value={inr(waste)}
        tone="red"
        note={analysis ? `${num(analysis.windows.length)} waste windows found` : ''}
      />
      <KpiCard
        label="Carbon / tonne"
        icon={Cloud}
        loading={loading}
        value={num(intensity, 3)}
        unit="tCO2"
        note="Electricity and diesel together"
      />
      <KpiCard
        label="Power factor penalty"
        icon={Activity}
        loading={loading}
        value={inr(pfPenalty)}
        unit="/ month"
        tone={pfPenalty > 0 ? 'red' : undefined}
        note={k ? <>Average power factor <span className="num">{num(k.pf.avg_power_factor, 2)}</span></> : ''}
      />
    </section>
  );
}
