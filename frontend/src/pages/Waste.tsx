import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ArrowRight, Info, Sparkles } from 'lucide-react';
import Investigation from '../components/Investigation';
import { useStore } from '../app/store';
import KpiStrip from '../components/KpiStrip';
import { WasteTimeline, WindowList } from '../components/WasteTimeline';
import { ShapDrawer } from '../components/ShapDrawer';
import { Card } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Skeleton } from '../components/ui/skeleton';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { Popover, PopoverContent, PopoverTrigger } from '../components/ui/popover';
import { ErrorState, useElapsed } from '../components/shared';
import { fmtDate, num } from '../lib/format';

const FALLBACK_STATES = [
  { state: 'MH', name: 'Maharashtra' },
  { state: 'TN', name: 'Tamil Nadu' },
  { state: 'GJ', name: 'Gujarat' },
];

function PanelSkeleton({ rows }: { rows: number }) {
  return (
    <Card className="flex h-[480px] flex-col p-5" aria-busy="true">
      <Skeleton className="h-4 w-40" />
      {rows > 0 ? (
        <div className="mt-4 space-y-3">
          {Array.from({ length: rows }).map((_, i) => (
            <Skeleton key={i} className="h-12" />
          ))}
        </div>
      ) : (
        <Skeleton className="mt-4 min-h-0 flex-1" />
      )}
    </Card>
  );
}

export default function Waste() {
  const [params, setParams] = useSearchParams();
  const investigating = params.get('investigate') === '1';
  const close = () => setParams({}, {replace:true, preventScrollReset:true});
  const { upload, analysis, retryAnalysis, state, setState, tariffs } = useStore();
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [focus, setFocus] = useState<{ id: number; nonce: number } | null>(null);
  const elapsed = useElapsed(analysis.loading && !analysis.data);

  const a = analysis.data;
  const ranked = useMemo(() => (a ? [...a.windows].sort((x, y) => y.excess_inr - x.excess_inr) : []), [a]);
  const selected = useMemo(() => a?.windows.find((w) => w.window_id === selectedId) ?? null, [a, selectedId]);
  const rank = selected ? ranked.findIndex((w) => w.window_id === selected.window_id) + 1 : 0;

  // A re-analysis (e.g. after a state switch) produces fresh window ids; drop a stale selection.
  useEffect(() => {
    if (selectedId != null && a && !a.windows.some((w) => w.window_id === selectedId)) setSelectedId(null);
  }, [a, selectedId]);

  if (!upload) return null;
  const states = tariffs?.presets?.length
    ? tariffs.presets.map((p) => ({ state: p.state as string, name: p.name }))
    : FALLBACK_STATES;
  const firstLoading = analysis.loading && !a;
  const notes = [...upload.data_notes, ...upload.warnings];

  const pickFromList = (id: number) => {
    setSelectedId(id);
    setFocus({ id, nonce: Date.now() });
  };
  const step = (dir: -1 | 1) => {
    const next = ranked[rank - 1 + dir];
    if (next) pickFromList(next.window_id);
  };

  return (
    <main className="analysis-page">
      <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
        <div className="min-w-0">
          <p className="section-label">Plant analysis</p>
          <h1>Electricity <em className="display">waste</em></h1>
          <p className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-slate-600">
            <span className="max-w-full truncate">{upload.plant.name}</span>
            <span className="text-slate-300">·</span>
            <span className="num text-[13px]">
              {fmtDate(upload.period.start)} – {fmtDate(upload.period.end)}
            </span>
            <Popover>
              <PopoverTrigger asChild>
                <button
                  type="button"
                  className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-slate-200 bg-white px-2 py-0.5 text-xs text-slate-600 transition-colors hover:text-slate-900 focus-visible:ring-2 focus-visible:ring-slate-400 focus-visible:outline-none"
                >
                  <Info className="size-3" aria-hidden /> About these numbers
                </button>
              </PopoverTrigger>
              <PopoverContent className="text-xs">
                <ul className="list-disc space-y-1.5 pl-4 leading-relaxed text-slate-600">
                  <li>
                    Expected use is a model estimate learned from this plant's own readings
                    {a ? (
                      <>
                        {' '}
                        ({a.model.type}, R² <span className="num">{num(a.model.r2, 2)}</span>)
                      </>
                    ) : null}
                    .
                  </li>
                  <li>Costs use the selected state tariff. Carbon uses the CEA v22.0 grid factor.</li>
                  {notes.map((n, i) => (
                    <li key={i}>{n}</li>
                  ))}
                </ul>
              </PopoverContent>
            </Popover>
          </p>
        </div>
        <div className="flex w-full flex-wrap gap-3 md:w-auto">
          <div className="w-full sm:w-[260px]">
          <Select value={state} onValueChange={setState}>
            <SelectTrigger aria-label="State tariff">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {states.map((s) => (
                <SelectItem key={s.state} value={s.state}>
                  {s.state} · {s.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          </div>
          <Button className="h-10" onClick={()=>setParams({investigate:'1'}, {preventScrollReset:true})}><Sparkles/> AI investigation</Button>
        </div>
      </header>

      <div className="mt-6">
        <KpiStrip analysis={a} loading={firstLoading} />
      </div>

      {analysis.error && a && <ErrorState title="Refresh failed — showing the previous analysis" detail={analysis.error.message} onRetry={retryAnalysis} />}
      {firstLoading ? (
        <>
          <p className="num mt-4 text-xs text-slate-500" role="status">
            Finding waste… {(elapsed / 1000).toFixed(1)}s
          </p>
          <div className="mt-3 grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
            <PanelSkeleton rows={0} />
            <PanelSkeleton rows={5} />
          </div>
        </>
      ) : analysis.error && !a ? (
        <div className="mt-4">
          <ErrorState
            title="The analysis could not be run"
            detail={[analysis.error.message, ...analysis.error.errors].filter(Boolean).join(' — ')}
            onRetry={retryAnalysis}
          />
        </div>
      ) : a ? (
        <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
          <WasteTimeline analysis={a} selectedId={selectedId} onSelect={setSelectedId} focus={focus} />
          <WindowList windows={a.windows} selectedId={selectedId} onSelect={pickFromList} />
        </div>
      ) : null}

      <div className="mt-6 flex justify-center">
        <Button size="lg" asChild>
          <Link to="/fix">
            See what to fix first
            <ArrowRight />
          </Link>
        </Button>
      </div>

      {investigating ? <Investigation ranked={ranked} close={close} inspect={id=>{ close(); pickFromList(id); }}/> : a && selected ? (
        <ShapDrawer
          uploadId={upload.upload_id}
          window={selected}
          rank={rank}
          total={ranked.length}
          onClose={() => setSelectedId(null)}
          onStep={step}
        />
      ) : null}
    </main>
  );
}
