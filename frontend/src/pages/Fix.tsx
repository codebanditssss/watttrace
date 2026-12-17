import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { FileDown, LoaderCircle } from 'lucide-react';
import { useStore, scenarioLabel } from '../app/store';
import { api, ApiError } from '../api/client';
import Simulator from '../components/Simulator';
import { Card } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { ErrorState } from '../components/shared';

export default function Fix() {
  const { upload, request, levers } = useStore();
  const navigate = useNavigate();
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const exportPassport = async () => {
    if (!upload || saving) return;
    setSaving(true);
    setErr(null);
    try {
      const res = await api.simulate(upload.upload_id, {
        ...request,
        save: true,
        label: scenarioLabel(levers),
      });
      if (res.simulation_id) {
        navigate(`/passport?sim=${encodeURIComponent(res.simulation_id)}`);
      } else {
        navigate('/passport');
      }
    } catch (e) {
      setErr(e instanceof ApiError ? [e.message, ...e.errors].filter(Boolean).join(' — ') : String(e));
      setSaving(false);
    }
  };

  return (
    <main className="mx-auto w-full max-w-[1360px] px-5 pt-12 pb-28 sm:px-8">
      <header>
        <p className="section-label">Scenario planning</p>
        <h1>Savings <em className="display">simulator</em></h1>
        <p className="mt-2 text-sm text-slate-600">Adjust your plan to compare monthly costs and emissions against current use.</p>
      </header>

      <div className="mt-6">
        <Simulator />
      </div>

      <Card className="mt-4 flex flex-wrap items-center justify-between gap-4 p-5 sm:px-6">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-slate-900">Save this plan as a Carbon Passport</p>
          <p className="mt-0.5 text-[13px] text-slate-600">One page for your buyer or bank, with CBAM details.</p>
        </div>
        <Button onClick={exportPassport} disabled={saving || !upload}>
          {saving ? <LoaderCircle className="animate-spin" /> : <FileDown />}
          {saving ? 'Saving plan…' : 'Create Carbon Passport'}
        </Button>
      </Card>
      {err ? (
        <div className="mt-3">
          <ErrorState title="The plan could not be saved" detail={err} />
        </div>
      ) : null}
    </main>
  );
}
