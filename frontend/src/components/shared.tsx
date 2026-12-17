import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { ChevronDown, TriangleAlert, LoaderCircle } from 'lucide-react';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from './ui/collapsible';
import { Badge } from './ui/badge';
import { Button } from './ui/button';
import { Tooltip, TooltipContent, TooltipTrigger } from './ui/tooltip';
import { Tabs, TabsList, TabsTrigger } from './ui/tabs';
import { cn } from '../lib/utils';
import type { TodZone } from '../api/types';

export function Wordmark({ size = 'md' }: { size?: 'md' | 'lg' }) {
  return (
    <span
      className={
        size === 'lg'
          ? 'text-[34px] font-bold tracking-[-0.03em] text-slate-900'
          : 'text-[17px] font-bold tracking-[-0.02em] text-slate-900'
      }
    >
      CarbonTrace
    </span>
  );
}

export type PillKind = 'cea' | 'model' | 'cbam' | 'tariff' | 'synthetic';

const PILL_TEXT: Record<PillKind, { label: string; tip: string }> = {
  cea: { label: 'Grid EF: CEA v22.0', tip: 'Grid emission factor 0.675 tCO2/MWh, Central Electricity Authority v22.0' },
  model: { label: 'Model estimate', tip: 'Estimated by the XGBoost baseline model from interval patterns' },
  cbam: { label: 'CBAM: illustrative', tip: 'Illustrative CBAM defaults. Verify before filing.' },
  tariff: { label: 'Tariff-backed', tip: 'Computed from the tariff sheet for the selected state' },
  synthetic: { label: 'Synthetic demo data', tip: 'Sample plant data generated for demonstration' },
};

export function SourcePill({ kind, className }: { kind: PillKind; className?: string }) {
  const t = PILL_TEXT[kind];
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Badge variant="dashed" className={cn('cursor-default', className)}>
          {t.label}
        </Badge>
      </TooltipTrigger>
      <TooltipContent side="bottom">{t.tip}</TooltipContent>
    </Tooltip>
  );
}

const ZONE_STYLE: Record<TodZone, { label: string; variant: 'emerald' | 'red' | 'slate' | 'default' }> = {
  solar: { label: 'Solar window', variant: 'emerald' },
  peak: { label: 'Peak ToD', variant: 'red' },
  normal: { label: 'Normal', variant: 'default' },
  night: { label: 'Night', variant: 'slate' },
};

export function ZoneChip({ zone, className }: { zone: TodZone; className?: string }) {
  const z = ZONE_STYLE[zone] ?? ZONE_STYLE.normal;
  return (
    <Badge variant={z.variant} className={cn('h-[18px] px-2 text-[10px]', className)}>
      {z.label}
    </Badge>
  );
}

export function Segmented<T extends string>({
  options,
  value,
  onChange,
  className,
  ariaLabel,
}: {
  options: { value: T; label: string }[];
  value: T | null;
  onChange: (v: T) => void;
  className?: string;
  ariaLabel?: string;
}) {
  return (
    <Tabs value={value ?? ''} onValueChange={(v) => onChange(v as T)} className={className}>
      <TabsList aria-label={ariaLabel}>
        {options.map((o) => (
          <TabsTrigger key={o.value} value={o.value}>
            {o.label}
          </TabsTrigger>
        ))}
      </TabsList>
    </Tabs>
  );
}

export function Disclosure({
  label,
  openLabel,
  children,
  className,
  triggerClassName,
}: {
  label: ReactNode;
  /** Shown instead of `label` while the content is open. */
  openLabel?: ReactNode;
  children: ReactNode;
  className?: string;
  triggerClassName?: string;
}) {
  return (
    <Collapsible className={className}>
      <CollapsibleTrigger
        className={cn(
          'group inline-flex cursor-pointer items-center gap-1.5 rounded-md text-[13px] font-medium text-slate-700 transition-colors hover:text-slate-900 focus-visible:ring-2 focus-visible:ring-slate-400 focus-visible:outline-none',
          triggerClassName,
        )}
      >
        {openLabel ? (
          <>
            <span className="group-data-[state=open]:hidden">{label}</span>
            <span className="hidden group-data-[state=open]:inline">{openLabel}</span>
          </>
        ) : (
          label
        )}
        <ChevronDown className="size-4 shrink-0 text-slate-500 transition-transform duration-150 group-data-[state=open]:rotate-180" aria-hidden />
      </CollapsibleTrigger>
      <CollapsibleContent>{children}</CollapsibleContent>
    </Collapsible>
  );
}

export function ErrorState({ title, detail, onRetry }: { title: string; detail?: string; onRetry?: () => void }) {
  return (
    <div className="flex min-h-[180px] flex-col items-center justify-center gap-2 rounded-2xl border border-red-200 bg-red-50 p-6 text-center">
      <TriangleAlert className="size-5 text-red-600" />
      <p className="text-sm font-medium text-red-700">{title}</p>
      {detail ? <p className="num max-w-[560px] text-xs break-all text-red-600">{detail}</p> : null}
      {onRetry ? (
        <Button variant="destructive" size="sm" className="mt-1" onClick={onRetry}>
          Try again
        </Button>
      ) : null}
    </div>
  );
}

export function PageSpinner({ label }: { label?: string }) {
  return (
    <div className="flex min-h-[50vh] flex-col items-center justify-center gap-3">
      <LoaderCircle className="size-5 animate-spin text-slate-500" />
      {label ? <span className="text-xs text-slate-500">{label}</span> : null}
    </div>
  );
}

export function useElapsed(active: boolean, tickMs = 220): number {
  const [ms, setMs] = useState(0);
  useEffect(() => {
    if (!active) return;
    const t0 = Date.now();
    const iv = window.setInterval(() => setMs(Date.now() - t0), tickMs);
    return () => window.clearInterval(iv);
  }, [active, tickMs]);
  return ms;
}
