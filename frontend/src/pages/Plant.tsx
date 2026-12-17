import { useRef, useState, type DragEvent } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowLeft, ArrowRight, LoaderCircle, Upload } from 'lucide-react';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Card } from '../components/ui/card';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { ErrorState, Wordmark } from '../components/shared';
import { useStore } from '../app/store';
import { api, ApiError } from '../api/client';
import { cn } from '../lib/utils';

const FALLBACK_STATES = [
  { state: 'MH', name: 'Maharashtra' },
  { state: 'TN', name: 'Tamil Nadu' },
  { state: 'GJ', name: 'Gujarat' },
];

export default function Plant() {
  const { tariffs, uploadCsv, loadDemo, upload } = useStore();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from;

  const [plantName, setPlantName] = useState('');
  const [location_, setLocation_] = useState('');
  const [product, setProduct] = useState('');
  const [state, setState] = useState('MH');
  const [valueAdded, setValueAdded] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<{ status?: number; detail?: string } | null>(null);
  const [demoBusy, setDemoBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const presets = tariffs?.presets?.length
    ? tariffs.presets.map((p) => ({ state: p.state as string, name: p.name }))
    : FALLBACK_STATES;

  // The API rejects a CSV upload without a positive value-added figure.
  const valueAddedOk = Number(valueAdded) > 0;

  const pick = (f: File | null | undefined) => {
    if (!f) return;
    setFile(f);
    setErr(null);
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDrag(false);
    pick(e.dataTransfer.files?.[0]);
  };

  const submit = async () => {
    if (!file || !valueAddedOk || busy) return;
    setBusy(true);
    setErr(null);
    try {
      await uploadCsv(file, {
        plant_name: plantName.trim() || undefined,
        location: location_.trim() || undefined,
        product: product.trim() || undefined,
        state,
        value_added_lakh_per_month: Number(valueAdded) || undefined,
      });
      navigate(from && from !== '/plant' ? from : '/waste');
    } catch (e) {
      setErr({
        status: e instanceof ApiError ? e.status : undefined,
        detail:
          e instanceof ApiError
            ? [e.message, ...e.errors].filter(Boolean).join(' — ')
            : e instanceof Error
              ? e.message
              : String(e),
      });
      setBusy(false);
    }
  };

  const demo = async () => {
    if (demoBusy) return;
    setDemoBusy(true);
    try {
      await loadDemo();
      navigate('/waste');
    } catch {
      setDemoBusy(false);
    }
  };

  return (
    <div className="mx-auto flex min-h-dvh w-full max-w-[520px] flex-col justify-center px-6 pt-14 pb-40">
      <Link to="/" className="inline-flex items-center gap-1.5 text-xs text-slate-500 transition-colors hover:text-slate-900">
        <ArrowLeft className="size-3.5" /> Back
      </Link>
      <div className="mt-6">
        <Wordmark />
      </div>
      <h1 className="mt-5 text-[26px] font-semibold tracking-[-0.02em] text-slate-900">Your plant</h1>
      <p className="mt-1.5 text-sm text-slate-600">Add your plant details and meter readings.</p>

      <div className="mt-7 flex flex-col gap-4">
        <label className="flex flex-col gap-1.5">
          <span className="text-xs font-medium text-slate-600">Plant name</span>
          <Input value={plantName} onChange={(e) => setPlantName(e.target.value)} placeholder="e.g. Shree Fasteners, Pune" />
        </label>

        <div className="grid grid-cols-2 gap-3">
          <label className="flex flex-col gap-1.5">
            <span className="text-xs font-medium text-slate-600">State tariff</span>
            <Select value={state} onValueChange={setState}>
              <SelectTrigger aria-label="State tariff">
                <SelectValue placeholder="Select state" />
              </SelectTrigger>
              <SelectContent>
                {presets.map((p) => (
                  <SelectItem key={p.state} value={p.state}>
                    {p.state} · {p.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </label>
          <label className="flex flex-col gap-1.5">
            <span className="text-xs font-medium text-slate-600">Location</span>
            <Input value={location_} onChange={(e) => setLocation_(e.target.value)} placeholder="City" />
          </label>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <label className="flex flex-col gap-1.5">
            <span className="text-xs font-medium text-slate-600">Product</span>
            <Input value={product} onChange={(e) => setProduct(e.target.value)} placeholder="e.g. Fasteners" />
          </label>
          <label className="flex flex-col gap-1.5">
            <span className="text-xs font-medium text-slate-600">Value added, ₹ lakh/mo</span>
            <Input value={valueAdded} onChange={(e) => setValueAdded(e.target.value)} inputMode="decimal" placeholder="e.g. 40" />
          </label>
        </div>

        <Card
          role="button"
          tabIndex={0}
          aria-label="Upload CSV"
          onClick={() => inputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') inputRef.current?.click();
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setDrag(true);
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={onDrop}
          className={cn(
            'flex cursor-pointer flex-col items-center gap-2 border-dashed px-4 py-9 text-center transition-colors',
            drag ? 'border-slate-900 bg-slate-50' : 'hover:border-slate-400',
          )}
        >
          <Upload className="size-5 text-slate-500" />
          {file ? (
            <p className="num text-[13px] font-medium text-slate-900">{file.name}</p>
          ) : (
            <p className="text-[13px] text-slate-600">
              Drop your CSV here, or <span className="font-medium text-slate-900 underline underline-offset-4">browse</span>
            </p>
          )}
          <p className="text-[11px] text-slate-500">Use the CSV template below</p>
          <input ref={inputRef} type="file" accept=".csv,text/csv" className="hidden" onChange={(e) => pick(e.target.files?.[0])} />
        </Card>

        {err ? (
          <ErrorState
            title={
              err.status === 422
                ? 'That CSV does not match the template'
                : err.status === 429
                  ? 'Busy right now — retry in a minute'
                  : 'Upload failed'
            }
            detail={err.detail}
          />
        ) : null}

        {file && !valueAddedOk ? (
          <p className="text-xs text-amber-700" role="status">
            Enter value added (₹ lakh per month) to continue.
          </p>
        ) : null}

        <Button size="lg" disabled={!file || !valueAddedOk || busy} onClick={submit}>
          {busy ? (
            <>
              <LoaderCircle className="animate-spin" /> Uploading…
            </>
          ) : (
            <>
              Upload and analyse <ArrowRight />
            </>
          )}
        </Button>

        <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-slate-500">
          <div className="flex flex-wrap gap-4">
          <a href={api.templateUrl()} className="transition-colors hover:text-slate-700">
            CSV template
          </a>
          <a href="/api/samples/tonnetrace_sample" className="transition-colors hover:text-slate-700">Sample CSV</a>
          </div>
          {upload ? <span>A plant is already loaded</span> : null}
        </div>

        <div className="flex items-center gap-3 pt-1">
          <span className="h-px flex-1 bg-slate-100" />
          <span className="text-[11px] text-slate-500">or</span>
          <span className="h-px flex-1 bg-slate-100" />
        </div>
        <Button variant="ghost" onClick={demo} disabled={demoBusy}>
          {demoBusy ? <LoaderCircle className="animate-spin" /> : null}
          {demoBusy ? 'Loading…' : 'Load the sample plant'}
        </Button>
      </div>
    </div>
  );
}
