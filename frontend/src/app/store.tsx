import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { api, isAbort, toApiError } from '../api/client';
import type { ApiError } from '../api/client';
import type {
  AnalyzeResponse,
  SimulateRequest,
  SimulateResponse,
  TariffsResponse,
  UploadFields,
  UploadResponse,
} from '../api/types';

const SIMULATE_DEBOUNCE_MS = 180;
const SESSION_KEY = 'carbontrace.upload_id';

export type Lang = 'en' | 'hi';

export interface LeverState {
  shift_pct: number;
  pf_on: boolean;
  pf_target: number;
  dg_cut_pct: number;
  waste_recovery_pct: number;
}

export const RECOMMENDED_LEVERS: LeverState = {
  shift_pct: 30,
  pf_on: true,
  pf_target: 0.99,
  dg_cut_pct: 50,
  waste_recovery_pct: 0,
};

interface Async<T> {
  data: T | null;
  loading: boolean;
  error: ApiError | null;
}

interface Store {
  tariffs: TariffsResponse | null;
  tariffsError: ApiError | null;
  retryTariffs: () => void;
  upload: UploadResponse | null;
  restoring: boolean;
  state: string;
  setState: (s: string) => void;
  analysis: Async<AnalyzeResponse>;
  retryAnalysis: () => void;
  analysisReady: boolean;
  levers: LeverState;
  setLevers: (l: LeverState) => void;
  cbamYear: number;
  setCbamYear: (y: number) => void;
  sim: Async<SimulateResponse>;
  retrySim: () => void;
  request: SimulateRequest;
  /** 'hi' is Roman-script Hinglish */
  lang: Lang;
  setLang: (l: Lang) => void;
  loadDemo: () => Promise<void>;
  uploadCsv: (file: File, fields: UploadFields) => Promise<void>;
  reset: () => void;
}

const Ctx = createContext<Store | null>(null);

export function useStore(): Store {
  const s = useContext(Ctx);
  if (!s) throw new Error('useStore outside provider');
  return s;
}

export function scenarioLabel(l: LeverState): string {
  const parts: string[] = [];
  if (l.shift_pct > 0) parts.push(`Load shift ${l.shift_pct}%`);
  if (l.pf_on) parts.push(`PF ${l.pf_target.toFixed(2)}`);
  if (l.dg_cut_pct > 0) parts.push(`DG cut ${l.dg_cut_pct}%`);
  if (l.waste_recovery_pct > 0) parts.push(`Waste recovery ${l.waste_recovery_pct}%`);
  return parts.length ? parts.join(' · ') : 'No fixes applied';
}

export function StoreProvider({ children }: { children: ReactNode }) {
  const [tariffs, setTariffs] = useState<TariffsResponse | null>(null);
  const [tariffsError, setTariffsError] = useState<ApiError | null>(null);
  const [tariffsAttempt, setTariffsAttempt] = useState(0);

  const [upload, setUpload] = useState<UploadResponse | null>(null);
  const [restoring, setRestoring] = useState(() => !!sessionStorage.getItem(SESSION_KEY));
  const [state, setState] = useState('MH');
  const [analysis, setAnalysis] = useState<Async<AnalyzeResponse>>({ data: null, loading: false, error: null });
  const [analysisAttempt, setAnalysisAttempt] = useState(0);

  const [levers, setLevers] = useState<LeverState>(RECOMMENDED_LEVERS);
  const [cbamYear, setCbamYear] = useState(2026);
  const [sim, setSim] = useState<Async<SimulateResponse>>({ data: null, loading: false, error: null });
  const [simAttempt, setSimAttempt] = useState(0);
  const [lang, setLang] = useState<Lang>('en');

  const uploadId = upload?.upload_id ?? null;
  const analysisReady = analysis.data != null;

  useEffect(() => {
    let cancelled = false;
    api
      .getTariffs()
      .then((t) => {
        if (!cancelled) {
          setTariffs(t);
          setTariffsError(null);
        }
      })
      .catch((e) => {
        if (!cancelled) setTariffsError(toApiError(e));
      });
    return () => {
      cancelled = true;
    };
  }, [tariffsAttempt]);

  // Restore the last upload after a reload or a deep link (real backend keeps it; mock forgets).
  useEffect(() => {
    const id = sessionStorage.getItem(SESSION_KEY);
    if (!id) return;
    let cancelled = false;
    api
      .getUpload(id)
      .then((u) => {
        if (cancelled) return;
        setAnalysis({ data: null, loading: true, error: null });
        setState(u.plant.state || 'MH');
        setUpload(u);
        setRestoring(false);
      })
      .catch(() => {
        if (cancelled) return;
        sessionStorage.removeItem(SESSION_KEY);
        setRestoring(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!uploadId) return;
    const ctrl = new AbortController();
    setAnalysis((prev) => ({ data: prev.data, loading: true, error: null }));
    api
      .analyze(uploadId, { state }, ctrl.signal)
      .then((data) => {
        if (!ctrl.signal.aborted) setAnalysis({ data, loading: false, error: null });
      })
      .catch((e) => {
        if (isAbort(e) || ctrl.signal.aborted) return;
        setAnalysis((prev) => ({ data: prev.data, loading: false, error: toApiError(e) }));
      });
    return () => ctrl.abort();
  }, [uploadId, state, analysisAttempt]);

  const request = useMemo<SimulateRequest>(
    () => ({
      state,
      shift_pct: levers.shift_pct,
      pf_target: levers.pf_on ? levers.pf_target : null,
      dg_cut_pct: levers.dg_cut_pct,
      waste_recovery_pct: levers.waste_recovery_pct,
      cbam: { year: cbamYear },
    }),
    [state, levers, cbamYear],
  );

  const simSeq = useRef(0);
  useEffect(() => {
    if (!uploadId) return;
    const seq = ++simSeq.current;
    const ctrl = new AbortController();
    setSim((prev) => ({ ...prev, loading: true }));
    const timer = window.setTimeout(() => {
      api
        .simulate(uploadId, request, ctrl.signal)
        .then((data) => {
          if (seq === simSeq.current) setSim({ data, loading: false, error: null });
        })
        .catch((e) => {
          if (isAbort(e) || seq !== simSeq.current) return;
          setSim((prev) => ({ data: prev.data, loading: false, error: toApiError(e) }));
        });
    }, SIMULATE_DEBOUNCE_MS);
    return () => {
      window.clearTimeout(timer);
      ctrl.abort();
    };
  }, [uploadId, request, analysisReady, simAttempt]);

  const onLoaded = useCallback((u: UploadResponse) => {
    sessionStorage.setItem(SESSION_KEY, u.upload_id);
    setAnalysis({ data: null, loading: true, error: null });
    setSim({ data: null, loading: false, error: null });
    setLevers(RECOMMENDED_LEVERS);
    setState(u.plant.state || 'MH');
    setUpload(u);
  }, []);

  const loadDemo = useCallback(async () => {
    onLoaded(await api.uploadDemo());
  }, [onLoaded]);

  const uploadCsv = useCallback(
    async (file: File, fields: UploadFields) => {
      onLoaded(await api.uploadCsv(file, fields));
    },
    [onLoaded],
  );

  const reset = useCallback(() => {
    sessionStorage.removeItem(SESSION_KEY);
    setUpload(null);
    setAnalysis({ data: null, loading: false, error: null });
    setSim({ data: null, loading: false, error: null });
  }, []);

  const value: Store = {
    tariffs,
    tariffsError,
    retryTariffs: () => setTariffsAttempt((a) => a + 1),
    upload,
    restoring,
    state,
    setState,
    analysis,
    retryAnalysis: () => setAnalysisAttempt((a) => a + 1),
    analysisReady,
    levers,
    setLevers,
    cbamYear,
    setCbamYear,
    sim,
    retrySim: () => setSimAttempt((a) => a + 1),
    request,
    lang,
    setLang,
    loadDemo,
    uploadCsv,
    reset,
  };

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
