import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Download, LoaderCircle } from 'lucide-react';
import { USE_MOCK } from '../api/client';
import { useStore } from '../app/store';
import ConsumptionCharts from '../components/ConsumptionCharts';
import { ErrorState } from '../components/shared';
import { Button } from '../components/ui/button';
import { Card } from '../components/ui/card';
import { Skeleton } from '../components/ui/skeleton';
import { fmtDate, inr, inrCompact, num } from '../lib/format';

export default function Report() {
  const { upload, analysis, sim, state, tariffs, retryAnalysis } = useStore();
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const downloadRef = useRef<AbortController | null>(null);
  useEffect(() => {
    setDownloadError(null);
    setDownloading(false);
    return () => { downloadRef.current?.abort(); downloadRef.current = null; };
  }, [upload?.upload_id, state]);

  if (!upload) return null;
  const a = analysis.data;
  // Simulation levers must not change the report baseline. Ignore stale tariff responses.
  const currentSim = !sim.loading && !sim.error && sim.data?.params.state === state ? sim.data : null;
  const tariff = currentSim?.tariff ?? tariffs?.presets.find((p) => p.state === state) ?? null;
  const bill = !analysis.loading && !analysis.error ? a?.kpis.monthly_bill_inr : undefined;
  const monthlyBill = bill ?? currentSim?.before.monthly_cost_inr;
  const baseline = upload.baseline;
  const pdfUrl = `/api/report/${encodeURIComponent(upload.upload_id)}/pdf?${new URLSearchParams({ state })}`;

  const download = async () => {
    if (downloadRef.current || USE_MOCK) return;
    const ctrl = new AbortController();
    downloadRef.current = ctrl;
    setDownloading(true);
    setDownloadError(null);
    const timeout = window.setTimeout(() => ctrl.abort(), 45_000);
    try {
      const response = await fetch(pdfUrl, { signal: ctrl.signal, headers: { Accept: 'application/pdf' } });
      if (!response.ok) {
        let detail = '';
        try {
          const body = await response.json() as { detail?: string | { message?: string } };
          detail = typeof body.detail === 'string' ? body.detail : body.detail?.message ?? '';
        } catch { /* A proxy can return a non-JSON error. */ }
        throw new Error(detail || `The report could not be downloaded (${response.status}). Please try again.`);
      }
      if (!response.headers.get('content-type')?.includes('application/pdf')) {
        throw new Error('TonneTrace did not return a PDF. Please try again once the report service is available.');
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `tonnetrace-consumption-${upload.upload_id}.pdf`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
    } catch (error) {
      if (downloadRef.current === ctrl) {
        setDownloadError(ctrl.signal.aborted
          ? 'The PDF request timed out. Please try again.'
          : error instanceof Error ? error.message : 'Cannot reach the report service. Please try again.');
      }
    } finally {
      window.clearTimeout(timeout);
      if (downloadRef.current === ctrl) {
        downloadRef.current = null;
        setDownloading(false);
      }
    }
  };

  const metrics = [
    { label: 'Monthly grid electricity', value: num(baseline.monthly.kwh), unit: 'kWh', note: `${num(baseline.monthly.tonnes, 1)} tonnes / month` },
    { label: 'Energy intensity', value: num(a?.kpis.kwh_per_tonne ?? baseline.kwh_per_tonne, 1), unit: 'kWh / tonne', note: 'Grid + diesel-equivalent energy' },
    { label: 'Monthly bill', value: inrCompact(monthlyBill), unit: '', note: `${state} tariff estimate · includes diesel` },
    { label: 'Monthly total emissions', value: num(baseline.monthly.total_tco2, 2), unit: 'tCO2', note: 'Scope 1 + Scope 2, shown separately below' },
  ];

  return (
    <div className="mx-auto w-full max-w-[1280px] min-w-0 px-5 pt-10 pb-32 sm:px-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <p className="text-xs font-medium tracking-wide text-slate-500">TonneTrace · baseline overview</p>
          <h1 className="mt-1 text-[28px] leading-tight font-semibold tracking-tight text-slate-900">Consumption report</h1>
          <p className="mt-2 max-w-full text-sm break-words text-slate-600">{upload.plant.name}</p>
          <p className="mt-1 text-xs text-slate-500">{fmtDate(upload.period.start)} – {fmtDate(upload.period.end)} · {state} tariff</p>
        </div>
        <div className="max-w-full">
          <Button onClick={download} disabled={downloading || USE_MOCK} aria-describedby={USE_MOCK ? 'report-mock-note' : undefined}>
            {downloading ? <LoaderCircle className="animate-spin" aria-hidden /> : <Download aria-hidden />}
            {downloading ? 'Preparing PDF…' : 'Download PDF'}
          </Button>
          {USE_MOCK ? <p id="report-mock-note" className="mt-2 max-w-64 text-xs text-slate-500">PDF downloads need a real backend upload, not mock mode.</p> : null}
        </div>
      </header>
      {downloadError ? <p role="alert" className="mt-3 text-sm break-words text-red-600">{downloadError}</p> : null}
      <section className="mt-6 grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4" aria-label="Monthly baseline summary">
        {metrics.map((metric) => (
          <Card className="min-w-0 p-5" key={metric.label}>
            <h2 className="text-xs text-slate-500">{metric.label}</h2>
            <p className="mt-3 flex flex-wrap items-baseline gap-x-2 gap-y-1">
              <span className="num text-2xl font-semibold tracking-tight text-slate-900" title={metric.label === 'Monthly bill' ? inr(monthlyBill) : undefined}>{metric.value}</span>
              <span className="text-xs text-slate-500">{metric.unit}</span>
            </p>
            <p className="mt-2 text-xs leading-relaxed text-slate-500">{metric.note}</p>
          </Card>
        ))}
      </section>
      <p className="mt-3 text-xs leading-relaxed text-slate-500">
        Monthly figures are normalised from {num(upload.period.days)} days of uploaded data, not a utility invoice. Graphs show recorded-period kWh; expected use is a model estimate.
      </p>

      {analysis.error ? (
        <div className="mt-5">
          <ErrorState title={a ? 'Report refresh failed — charts show the previous analysis' : 'Consumption analysis could not be loaded'}
            detail={[analysis.error.message, ...analysis.error.errors].filter(Boolean).join(' — ')} onRetry={retryAnalysis} />
        </div>
      ) : null}
      {analysis.loading && !a ? (
        <section className="mt-6 space-y-4" aria-busy="true" aria-label="Loading consumption graphs">
          <p role="status" className="text-sm text-slate-500">Preparing consumption graphs…</p>
          <Card className="p-5"><Skeleton className="h-5 w-48 max-w-full" /><Skeleton className="mt-4 h-[300px] w-full" /></Card>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {[0, 1].map((i) => <Card className="p-5" key={i}><Skeleton className="h-5 w-40 max-w-full" /><Skeleton className="mt-4 h-[300px] w-full" /></Card>)}
          </div>
        </section>
      ) : a ? (
        <>
          {analysis.loading ? <p role="status" className="mt-4 text-xs text-slate-500">Refreshing tariff analysis…</p> : null}
          <ConsumptionCharts key={upload.upload_id} analysis={a} tariff={tariff} />
        </>
      ) : !analysis.error ? (
        <Card className="mt-6 p-8 text-center">
          <p className="text-sm text-slate-500">No analysed readings are available yet.</p>
          <Button className="mt-3" variant="outline" onClick={retryAnalysis}>Run analysis</Button>
        </Card>
      ) : null}

      <Card className="mt-6 min-w-0 p-5">
        <h2 className="text-sm font-semibold text-slate-900">Emissions by scope</h2>
        <table className="mt-3 w-full table-fixed text-xs">
          <thead><tr className="text-slate-500">
            <th scope="col" className="w-[44%] pb-2 text-left font-medium">Source</th>
            <th scope="col" className="pb-2 text-right font-medium">tCO2 / month</th>
            <th scope="col" className="pb-2 pl-2 text-right font-medium">tCO2 / tonne</th>
          </tr></thead>
          <tbody className="text-slate-700">
            <tr className="border-t border-slate-200">
              <th scope="row" className="py-3 pr-2 text-left font-normal">Scope 1 · diesel</th>
              <td className="num py-3 text-right">{num(baseline.monthly.scope1_tco2, 2)}</td>
              <td className="num py-3 pl-2 text-right">{num(baseline.scope1_tco2_per_tonne, 4)}</td>
            </tr>
            <tr className="border-t border-slate-200">
              <th scope="row" className="py-3 pr-2 text-left font-normal">Scope 2 · purchased grid electricity</th>
              <td className="num py-3 text-right">{num(baseline.monthly.scope2_tco2, 2)}</td>
              <td className="num py-3 pl-2 text-right">{num(baseline.scope2_tco2_per_tonne, 4)}</td>
            </tr>
          </tbody>
        </table>
        <p className="mt-2 text-xs leading-relaxed text-slate-500">
          Grid: {num(upload.grid_ef.value, 3)} {upload.grid_ef.unit} · {upload.grid_ef.source}.
          {' '}Diesel: {num(upload.diesel_ef.value, 2)} {upload.diesel_ef.unit}. Scope 3 is not included.
        </p>
      </Card>
      {currentSim ? (
        <p className="mt-4 text-sm text-slate-600">
          Current fixes could save <span className="num font-medium text-emerald-700">{inr(currentSim.delta.monthly_saving_inr)}</span> / month.
          {' '}This report keeps the as-is baseline. <Link to="/fix" className="font-medium underline underline-offset-4">Review fixes</Link>
        </p>
      ) : null}
      {upload.data_notes.length || upload.warnings.length ? (
        <details className="mt-5 text-xs leading-relaxed text-slate-500">
          <summary className="cursor-pointer font-medium text-slate-700">Data notes and limitations</summary>
          <ul className="mt-2 list-disc space-y-1 pl-5">{[...upload.data_notes, ...upload.warnings].map((note, i) => <li key={i}>{note}</li>)}</ul>
        </details>
      ) : null}
      <div className="mt-6 flex justify-end">
        <Button variant="outline" asChild><Link to="/passport">View Carbon Passport <ArrowRight aria-hidden /></Link></Button>
      </div>
    </div>
  );
}
