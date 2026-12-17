import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Download, LoaderCircle, Globe, Fingerprint, Rotate3d } from 'lucide-react';
import { useStore } from '../app/store';
import { api, isAbort, toApiError } from '../api/client';
import type { ApiError } from '../api/client';
import type { PassportData } from '../api/types';
import { CbamCard } from '../components/CbamCard';
import { Card } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Skeleton } from '../components/ui/skeleton';
import { ErrorState, SourcePill, Wordmark } from '../components/shared';
import { fmtDate, inr, num } from '../lib/format';
import { cn } from '../lib/utils';

function Row({ label, before, after, digits = 3 }: { label: string; before: number; after: number | null; digits?: number }) {
  const better = after != null && after < before;
  return (
    <tr className="border-t border-slate-100">
      <th scope="row" className="py-1.5 pr-2 text-left font-normal text-slate-500">
        {label}
      </th>
      <td className="num py-1.5 pl-2 text-right text-slate-500">{num(before, digits)}</td>
      <td className={cn('num py-1.5 pl-2 text-right', after == null ? 'text-slate-500' : better ? 'text-emerald-700' : 'text-slate-900')}>
        {after == null ? '–' : num(after, digits)}
      </td>
    </tr>
  );
}

export default function Passport() {
  const [turned, setTurned] = useState(false);
  const { upload, cbamYear, setCbamYear } = useStore();
  const [params] = useSearchParams();
  const simId = params.get('sim');

  const [data, setData] = useState<PassportData | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [downloading, setDownloading] = useState(false);
  const [dlError, setDlError] = useState<string | null>(null);

  useEffect(() => {
    if (!upload) return;
    const ctrl = new AbortController();
    setData(null);
    setError(null);
    api
      .getPassport(upload.upload_id, { simulation_id: simId, cbam_year: cbamYear }, ctrl.signal)
      .then((d) => {
        if (!ctrl.signal.aborted) setData(d);
      })
      .catch((e) => {
        if (isAbort(e) || ctrl.signal.aborted) return;
        setError(toApiError(e));
      });
    return () => ctrl.abort();
  }, [upload, simId, cbamYear, attempt]);

  if (!upload) return null;

  const download = async () => {
    if (downloading) return;
    setDownloading(true);
    setDlError(null);
    try {
      const blob = await api.fetchPassportPdf(upload.upload_id, { simulation_id: simId, cbam_year: cbamYear });
      const url = URL.createObjectURL(blob);
      const aEl = document.createElement('a');
      aEl.href = url;
      aEl.download = `carbon-passport-${data?.passport_id ?? upload.upload_id}.pdf`;
      document.body.appendChild(aEl);
      aEl.click();
      aEl.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
    } catch (e) {
      setDlError(e instanceof Error ? e.message : String(e));
    } finally {
      setDownloading(false);
    }
  };

  return (
    <main className="passport-spread">
      <aside>
      <button className="passport-book" aria-label="Turn Carbon Passport over" aria-pressed={turned} onClick={()=>setTurned(!turned)}>
        <span className="binding">
          <span className="book-front">
            <span>WattTrace</span><Globe strokeWidth={.7}/><span>Carbon Passport</span>
          </span>
          <span className="book-back">
            <Fingerprint strokeWidth={.75}/>
            <span>{data?.passport_id}</span>
            <small>{data ? fmtDate(data.issued_on) : 'Emissions statement'}</small>
          </span>
        </span>
        <Rotate3d aria-hidden size={19}/>
      </button>
      <header>
        <div>
          <p className="section-label">Emissions statement</p>
          <h1>Carbon <em className="display">Passport</em></h1>
          <p className="mt-1 text-[13px] text-slate-500">
            {simId
              ? 'One page your buyer or bank can read, before and after your fixes.'
              : 'No saved scenario — this passport shows the as-is baseline.'}{' '}
            {!simId ? (
              <Link to="/fix" className="font-medium text-slate-900 underline underline-offset-4 transition-colors hover:text-slate-600">
                Save a scenario
              </Link>
            ) : null}
          </p>
        </div>
        <Button onClick={download} disabled={downloading || !data}>
          {downloading ? <LoaderCircle className="animate-spin" /> : <Download />}
          {downloading ? 'Preparing PDF…' : 'Download PDF'}
        </Button>
      </header>
      {dlError ? <p className="num mt-2 text-xs text-red-600">{dlError}</p> : null}
      </aside>
      <div className="min-w-0">
      {error ? (
        <div className="mt-6">
          <ErrorState
            title="The passport could not be built"
            detail={[error.message, ...error.errors].filter(Boolean).join(' — ')}
            onRetry={() => setAttempt((a) => a + 1)}
          />
        </div>
      ) : !data ? (
        <Card className="mt-6 p-6" aria-busy="true">
          <Skeleton className="h-6 w-48" />
          <Skeleton className="mt-4 h-4 w-72" />
          <Skeleton className="mt-6 h-32 w-full" />
          <Skeleton className="mt-4 h-24 w-full" />
        </Card>
      ) : (
        <Card className="document mt-6 overflow-hidden break-words">
          {/* Certificate head */}
          <div className="document-head border-b border-slate-200 px-6 py-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <Wordmark />
                <p className="mt-2 text-[15px] font-semibold text-slate-900">{data.plant.name}</p>
                <p className="mt-0.5 text-xs text-slate-500">
                  {[data.plant.location, data.plant.product].filter(Boolean).join(' · ')}
                </p>
              </div>
              <div className="text-right">
                <p className="num text-[11px] text-slate-500">Passport {data.passport_id}</p>
                <p className="num mt-0.5 text-[11px] text-slate-500">Issued {fmtDate(data.issued_on)}</p>
                <p className="num mt-0.5 text-[11px] text-slate-500">
                  {fmtDate(data.period.start)} – {fmtDate(data.period.end)}
                </p>
              </div>
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-1.5">
              <SourcePill kind="cea" />
              {upload.source === 'uci_demo' ? <SourcePill kind="synthetic" /> : null}
              <span className="num text-[11px] text-slate-500">
                Grid {num(data.factors.grid.value, 3)} {data.factors.grid.unit} · Diesel {num(data.factors.diesel.value, 2)}{' '}
                {data.factors.diesel.unit}
              </span>
            </div>
          </div>

          {/* Scope table */}
          <div className="px-6 py-5">
            <h2 className="text-[11px] font-semibold tracking-[0.08em] text-slate-500 uppercase">Emissions, monthly</h2>
            <table className="mt-2 w-full text-xs">
              <thead>
                <tr className="text-[10px] font-medium tracking-wide text-slate-500 uppercase">
                  <th className="pb-1.5 text-left font-medium">Scope · source</th>
                  <th className="pb-1.5 pl-2 text-right font-medium">tCO2/mo</th>
                  <th className="pb-1.5 pl-2 text-right font-medium">tCO2/t</th>
                  {data.totals.after ? (
                    <>
                      <th className="pb-1.5 pl-2 text-right font-medium">After tCO2/mo</th>
                      <th className="pb-1.5 pl-2 text-right font-medium">After tCO2/t</th>
                    </>
                  ) : null}
                </tr>
              </thead>
              <tbody>
                {data.scope_table.map((r, i) => (
                  <tr key={i} className="border-t border-slate-100">
                    <th scope="row" className="py-1.5 pr-2 text-left font-normal">
                      <span className="text-slate-700">{r.scope}</span>{' '}
                      <span className="text-slate-500">
                        · {r.source} · {r.activity}
                      </span>
                    </th>
                    <td className="num py-1.5 pl-2 text-right text-slate-600">{num(r.monthly_tco2, 2)}</td>
                    <td className="num py-1.5 pl-2 text-right text-slate-600">{num(r.tco2_per_tonne, 4)}</td>
                    {data.totals.after ? (
                      <>
                        <td
                          className={cn(
                            'num py-1.5 pl-2 text-right',
                            r.after_monthly_tco2 != null && r.after_monthly_tco2 < r.monthly_tco2 ? 'text-emerald-700' : 'text-slate-900',
                          )}
                        >
                          {r.after_monthly_tco2 == null ? '–' : num(r.after_monthly_tco2, 2)}
                        </td>
                        <td
                          className={cn(
                            'num py-1.5 pl-2 text-right',
                            r.after_tco2_per_tonne != null && r.after_tco2_per_tonne < r.tco2_per_tonne ? 'text-emerald-700' : 'text-slate-900',
                          )}
                        >
                          {r.after_tco2_per_tonne == null ? '–' : num(r.after_tco2_per_tonne, 4)}
                        </td>
                      </>
                    ) : null}
                  </tr>
                ))}
              </tbody>
            </table>

            <h2 className="mt-5 text-[11px] font-semibold tracking-[0.08em] text-slate-500 uppercase">Totals per tonne</h2>
            <table className="mt-2 w-full text-xs">
              <thead>
                <tr className="text-[10px] font-medium tracking-wide text-slate-500 uppercase">
                  <th className="pb-1.5 text-left font-medium">Metric</th>
                  <th className="pb-1.5 pl-2 text-right font-medium">Before</th>
                  <th className="pb-1.5 pl-2 text-right font-medium">After</th>
                </tr>
              </thead>
              <tbody>
                <Row label="tCO2 per tonne" before={data.totals.before.tco2_per_tonne} after={data.totals.after?.tco2_per_tonne ?? null} />
                <Row label="kWh per tonne" before={data.totals.before.kwh_per_tonne} after={data.totals.after?.kwh_per_tonne ?? null} digits={1} />
                <Row label="Monthly tCO2" before={data.totals.before.monthly_tco2} after={data.totals.after?.monthly_tco2 ?? null} digits={1} />
              </tbody>
            </table>

            {data.simulation ? (
              <div className="mt-5 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3">
                <p className="text-[11px] font-semibold tracking-[0.08em] text-emerald-700 uppercase">Applied scenario</p>
                <p className="mt-1 text-[13px] text-slate-800">{data.simulation.label}</p>
                <p className="num mt-1 text-xs text-slate-600">
                  saves <span className="font-semibold text-emerald-700">{inr(data.simulation.monthly_saving_inr)}</span>/mo ·{' '}
                  {data.simulation.tariff_name}
                </p>
              </div>
            ) : null}

            <div className="mt-5">
              <CbamCard cbam={data.cbam} framed={false} onYear={setCbamYear} />
            </div>

            <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2">
              {data.methodology.length > 0 ? (
                <details className="group rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600">
                  <summary className="flex list-none items-center gap-1.5 font-medium text-slate-700 [&::-webkit-details-marker]:hidden">
                    <span className="transition-transform group-open:rotate-90">›</span>
                    Methodology ({data.methodology.length})
                  </summary>
                  <ul className="mt-2 list-disc space-y-1 pl-5 leading-relaxed">
                    {data.methodology.map((m, i) => (
                      <li key={i}>{m}</li>
                    ))}
                  </ul>
                </details>
              ) : null}
              {data.disclaimers.length > 0 ? (
                <details className="group rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600">
                  <summary className="flex list-none items-center gap-1.5 font-medium text-slate-700 [&::-webkit-details-marker]:hidden">
                    <span className="transition-transform group-open:rotate-90">›</span>
                    Disclaimers ({data.disclaimers.length})
                  </summary>
                  <ul className="mt-2 list-disc space-y-1 pl-5 leading-relaxed">
                    {data.disclaimers.map((m, i) => (
                      <li key={i}>{m}</li>
                    ))}
                  </ul>
                </details>
              ) : null}
            </div>

            <p className="mt-4 text-[11px] leading-relaxed text-slate-500">
              {[...data.data_notes].join(' ')}
            </p>
          </div>
        </Card>
      )}
      </div>
    </main>
  );
}
