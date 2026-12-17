import { useRef, useState, type DragEvent } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { Download, ArrowRight, LoaderCircle, Upload } from 'lucide-react';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Card } from '../components/ui/card';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { ErrorState } from '../components/shared';
import { usePreferences } from '../app/preferences';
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

  const { profile } = usePreferences();
  const [plantName, setPlantName] = useState(profile?.plant ?? '');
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
      navigate(from || '/waste');
    } catch (e) {
      setErr({ detail: e instanceof Error ? e.message : 'Try loading the sample again.' });
      setDemoBusy(false);
    }
  };

  return (
    <main className="mx-auto grid max-w-[1080px] items-start gap-8 px-5 pt-16 pb-32 lg:grid-cols-[.8fr_1.2fr] lg:gap-16">
      <div className="lg:pt-5">
        <p className="section-label">Plant setup</p>
        <h1>{upload ? 'Change plant' : 'Add your plant'}</h1>
        <p className="mt-3 text-[15px] leading-relaxed text-slate-600">{from ? 'Load a plant to open the selected tool.' : 'Use your existing meter readings to estimate energy costs and emissions.'}</p>
        <div className="my-6 border-y border-slate-200 py-6">
          <img src="/meter.webp" className="float-right ml-4 hidden h-24 sm:block" alt="" />
          <h2 className="font-semibold">Prepare your CSV</h2>
          <p className="mt-2 text-sm leading-relaxed text-slate-600">Include at least 7 days of 15-minute or hourly readings. Replace the example values with your own.</p>
          <div className="mt-4 flex flex-wrap gap-4 text-[13px] font-medium">
            <a href="/WattTrace-template.csv" download className="flex items-center gap-1.5 hover:underline"><Download size={15} /> Hourly template</a>
            <a href={api.templateUrl()} className="flex items-center gap-1.5 hover:underline"><Download size={15} /> 15-minute template</a>
          </div>
        </div>
        <Button variant="outline" onClick={demo} disabled={demoBusy || busy}>
          {demoBusy ? <LoaderCircle className="animate-spin" /> : null}
          {demoBusy ? 'Loading…' : 'Explore sample plant'} <ArrowRight />
        </Button>
      </div>
      <Card className="flex min-w-0 flex-col gap-5 p-5 sm:p-8">
        <h2 className="text-lg font-semibold">Plant details</h2>
        <label className="flex flex-col gap-1.5">
          <span className="text-xs font-medium text-slate-600">Plant name</span>
          <Input aria-label="Plant name" value={plantName} onChange={(e) => setPlantName(e.target.value)} placeholder="e.g. Shree Fasteners, Pune" />
        </label>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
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
            <Input aria-label="Location" value={location_} onChange={(e) => setLocation_(e.target.value)} placeholder="City" />
          </label>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <span className="text-xs font-medium text-slate-600">Product</span>
            <Input aria-label="Product" value={product} onChange={(e) => setProduct(e.target.value)} placeholder="e.g. Fasteners" />
          </label>
          <label className="flex flex-col gap-1.5">
            <span className="text-xs font-medium text-slate-600">Value added, ₹ lakh/mo *</span>
            <Input aria-label="Value added, ₹ lakh/mo *" required value={valueAdded} onChange={(e) => setValueAdded(e.target.value)} inputMode="decimal" placeholder="e.g. 40" />
          </label>
        </div>

        <Card
          role="button"
          tabIndex={0}
          aria-label="Upload CSV"
          onClick={() => inputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              inputRef.current?.click();
            }
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setDrag(true);
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={onDrop}
          className={cn(
            'flex cursor-pointer flex-col items-center gap-2 border-dashed bg-slate-50 px-4 py-8 text-center transition-colors',
            drag ? 'border-slate-900 bg-slate-50' : 'hover:border-slate-400',
          )}
        >
          <Upload className="mb-1 size-6 text-[var(--signal)]" />
          {file ? (
            <p className="num max-w-full text-[13px] font-medium break-all text-slate-900">{file.name}</p>
          ) : (
            <p className="text-[13px] text-slate-600">
              Drop your CSV here, or <span className="font-medium text-slate-900 underline underline-offset-4">browse</span>
            </p>
          )}
          <p className="text-xs text-slate-500">{file ? 'Click to replace file' : 'Meter readings · CSV only'}</p>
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

        <Button size="lg" className="w-full" disabled={!file || !valueAddedOk || busy || demoBusy} onClick={submit}>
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

        {upload && <p className="text-xs break-words text-slate-500">Current plant: {upload.plant.name}. Loading another plant replaces your current analysis.</p>}
      </Card>
    </main>
  );
}
