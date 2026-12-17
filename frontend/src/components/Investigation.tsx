import { useEffect, useState } from 'react';
import { ArrowRight, ArrowUpRight, Sparkles } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useStore } from '../app/store';
import { api } from '../api/client';
import type { ExplainResponse, SimulateResponse, WasteWindow } from '../api/types';
import { fmtDateTime, inr, num } from '../lib/format';
import { Button } from './ui/button';
import { Sheet, SheetContent, SheetDescription, SheetTitle } from './ui/sheet';
import { ErrorState, PageSpinner } from './shared';

const checks: Record<string, string> = {
  reactive_load: 'Compare motor and compressor run logs with power factor readings during these hours.',
  kwh_per_tonne:
    'Compare output and electricity use at the start and end of each shift. Look for powered equipment between batches.',
  kvarh_lead: 'Compare capacitor switching records with the leading reactive energy readings.',
  diesel_litres: 'Match generator logs to these hours and check for overlap with grid supply.',
  hour_of_day: 'Check which loads started together at these times and compare their tariff periods.',
  is_weekend: 'Compare weekend schedules with production and standby loads.',
  shift: 'Compare handover times with equipment left running between shifts.',
  load_type: 'Compare the scheduled load with the production log for these windows.',
};

function findings(events: ExplainResponse[]) {
  const signals = new Map<string, { label: string; frequency: number; weight: number; check: string }>();
  for (const event of events) {
    const top = event.contributions
      .filter((c) => c.shap_kwh > 0 && c.feature !== 'other')
      .sort((a, b) => b.shap_kwh - a.shap_kwh)
      .slice(0, 2);
    for (const c of top) {
      const row = signals.get(c.feature) ?? {
        label: c.label,
        frequency: 0,
        weight: 0,
        check: checks[c.feature] ?? 'Compare this factor with the production log during the selected events.',
      };
      row.frequency++;
      row.weight += c.shap_kwh;
      signals.set(c.feature, row);
    }
  }
  return [...signals.values()].sort((a, b) => b.frequency - a.frequency || b.weight - a.weight)[0];
}

function Recovery({ id }: { id: string }) {
  const { state, setLevers, levers } = useStore();
  const navigate = useNavigate();
  const [pct, setPct] = useState(50);
  const [estimate, setResult] = useState<SimulateResponse | null>(null);
  const result = estimate?.params.waste_recovery_pct === pct && estimate.params.state === state ? estimate : null;
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const ctrl = new AbortController();
    setResult(null);
    setError(false);
    api
      .simulate(id, { state, shift_pct: 0, dg_cut_pct: 0, pf_target: null, waste_recovery_pct: pct }, ctrl.signal)
      .then((data) => {
        if (!ctrl.signal.aborted) setResult(data);
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setError(true);
      });
    return () => ctrl.abort();
  }, [id, state, pct, attempt]);
  return (
    <section className="recovery">
      <h3>What if we recover the waste?</h3>
      <p>Test a share of excess use across all flagged events, with other changes off.</p>
      <div className="my-4 flex gap-2" role="group" aria-label="Recovery percentage">
        {[25, 50, 75].map((v) => (
          <button key={v} aria-pressed={pct === v} onClick={() => setPct(v)}>
            {v}%
          </button>
        ))}
      </div>
      {error ? (
        <button onClick={() => setAttempt((n) => n + 1)}>Couldn’t price this plan. Retry</button>
      ) : (
        <div aria-live="polite" className="mb-4 min-h-16">
          {result ? (
            <>
              <strong>{inr(result.delta.monthly_saving_inr)}</strong> / month
              <p>Estimated savings · {num(-result.delta.monthly_tco2, 2)} tCO₂ avoided per month</p>
            </>
          ) : (
            'Calculating savings…'
          )}
        </div>
      )}
      <Button
        disabled={!result}
        onClick={() => {
          setLevers({ ...levers, shift_pct: 0, pf_on: false, dg_cut_pct: 0, waste_recovery_pct: pct });
          navigate('/fix');
        }}
      >
        Use this plan in Simulator <ArrowRight />
      </Button>
      <p>Replaces your unsaved slider settings.</p>
    </section>
  );
}

export default function Investigation({
  ranked,
  close,
  inspect,
}: {
  ranked: WasteWindow[];
  close: () => void;
  inspect: (id: number) => void;
}) {
  const { analysis, upload } = useStore();
  const [events, setEvents] = useState<ExplainResponse[] | null>(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const id = upload!.upload_id;
  useEffect(() => {
    if (analysis.loading || analysis.error || !ranked.length) return;
    const ctrl = new AbortController();
    setError(false);
    setEvents(null);
    Promise.all(
      ranked.slice(0, 3).map(async (window) => {
        const explanation = await api.explain(id, window.window_id, ctrl.signal);
        return { ...explanation, window };
      }),
    )
      .then((rows) => {
        if (!ctrl.signal.aborted) setEvents(rows);
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setError(true);
      });
    return () => ctrl.abort();
  }, [id, ranked, analysis.loading, analysis.error, attempt]);
  const signal = events && findings(events);
  return (
    <Sheet
      open
      onOpenChange={(open) => {
        if (!open) close();
      }}
    >
      <SheetContent className="investigation">
        <div className="invest-head">
          <p className="folio">
            <Sparkles size={16} /> XGBoost + SHAP
          </p>
          <SheetTitle>AI investigation</SheetTitle>
          <SheetDescription>{upload?.plant.name}</SheetDescription>
        </div>
        <div className="invest-body">
          {analysis.error ? (
            <p>Close this panel and retry the analysis to investigate current readings.</p>
          ) : analysis.loading ? (
            <PageSpinner label="Finding unusual loads…" />
          ) : !ranked.length ? (
            <p>No excess use was flagged in this period. There are no events to investigate.</p>
          ) : error ? (
            <ErrorState title="Couldn’t compare these events" onRetry={() => setAttempt((n) => n + 1)} />
          ) : !events ? (
            <PageSpinner label="Comparing model explanations…" />
          ) : (
            <>
              <h3>{signal?.label ?? 'No clear positive driver'}</h3>
              <p>
                {signal
                  ? `This ranked among the two strongest positive factors ${events.length === 1 ? 'in the flagged event' : `in ${signal.frequency} of the ${events.length} costliest events`}. ${signal.check}`
                  : 'Inspect each event to compare its readings with expected use.'}
              </p>
              <p className="my-3 text-xs">Model attribution is a starting point, not proof of a physical cause.</p>
              <div className="evidence">
                {events.map(({ window: w, contributions }) => (
                  <button key={w.window_id} onClick={() => inspect(w.window_id)}>
                    <span>
                      {fmtDateTime(w.start)}{' '}
                      <small>
                        {contributions.find((c) => c.label === signal?.label)?.value ??
                          `${num(w.excess_kwh)} excess kWh`}
                      </small>
                    </span>
                    <b>{inr(w.excess_inr)}</b>
                    <ArrowUpRight size={16} />
                  </button>
                ))}
              </div>
              <Recovery id={id} />
            </>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
