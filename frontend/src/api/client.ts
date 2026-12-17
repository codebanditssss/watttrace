import type {
  AnalyzeRequest,
  AnalyzeResponse,
  CopilotBrief,
  CopilotChatRequest,
  CopilotChatResponse,
  CopilotStatus,
  ExplainResponse,
  HealthResponse,
  PassportData,
  SimulateRequest,
  SimulateResponse,
  TariffsResponse,
  UploadFields,
  UploadResponse,
} from './types';

export class ApiError extends Error {
  status: number;
  errors: string[];

  constructor(status: number, message: string, errors: string[] = []) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.errors = errors;
  }
}

export function isAbort(e: unknown): boolean {
  return e instanceof DOMException && e.name === 'AbortError';
}

export function toApiError(e: unknown): ApiError {
  if (e instanceof ApiError) return e;
  if (e instanceof Error) return new ApiError(0, e.message);
  return new ApiError(0, 'Unexpected error');
}

function detectMock(): boolean {
  if (import.meta.env.VITE_USE_MOCK === '1') return true;
  if (typeof window === 'undefined') return false;
  return new URLSearchParams(window.location.search).get('mock') === '1';
}

export const USE_MOCK = detectMock();

const API_BASE = '/api';

export interface PassportQuery {
  simulation_id?: string | null;
  cbam_year?: number;
}

export interface Api {
  health(): Promise<HealthResponse>;
  getTariffs(): Promise<TariffsResponse>;
  uploadDemo(fields?: UploadFields): Promise<UploadResponse>;
  uploadCsv(file: File, fields: UploadFields): Promise<UploadResponse>;
  getUpload(uploadId: string): Promise<UploadResponse>;
  analyze(uploadId: string, body?: AnalyzeRequest, signal?: AbortSignal): Promise<AnalyzeResponse>;
  explain(uploadId: string, windowId: number, signal?: AbortSignal): Promise<ExplainResponse>;
  simulate(uploadId: string, body: SimulateRequest, signal?: AbortSignal): Promise<SimulateResponse>;
  getPassport(uploadId: string, query?: PassportQuery, signal?: AbortSignal): Promise<PassportData>;
  /** Fetches the PDF and returns it as a Blob so failures can be shown in the UI. */
  fetchPassportPdf(uploadId: string, query?: PassportQuery): Promise<Blob>;
  copilotStatus(signal?: AbortSignal): Promise<CopilotStatus>;
  copilotBrief(uploadId: string, signal?: AbortSignal): Promise<CopilotBrief>;
  copilotChat(uploadId: string, body: CopilotChatRequest, signal?: AbortSignal): Promise<CopilotChatResponse>;
  passportPdfUrl(uploadId: string, query?: PassportQuery): string;
  templateUrl(): string;
}

function passportQueryString(query?: PassportQuery): string {
  const q = new URLSearchParams();
  if (query?.simulation_id) q.set('simulation_id', query.simulation_id);
  if (query?.cbam_year != null) q.set('cbam_year', String(query.cbam_year));
  const s = q.toString();
  return s ? `?${s}` : '';
}

async function errorFromResponse(res: Response): Promise<ApiError> {
  let message = `Request failed (${res.status} ${res.statusText || 'error'})`;
  let errors: string[] = [];
  try {
    const body: unknown = await res.json();
    const detail = (body as { detail?: unknown } | null)?.detail;
    if (typeof detail === 'string') {
      message = detail;
    } else if (Array.isArray(detail)) {
      // FastAPI's built-in request validation shape
      message = 'The request was not valid.';
      errors = detail.map((d: { loc?: unknown[]; msg?: string }) => {
        const loc = Array.isArray(d.loc) ? d.loc.filter((p) => p !== 'body').join('.') : '';
        return loc ? `${loc}: ${d.msg ?? 'invalid'}` : (d.msg ?? 'invalid');
      });
    } else if (detail && typeof detail === 'object') {
      const d = detail as { message?: unknown; errors?: unknown };
      if (typeof d.message === 'string') message = d.message;
      if (Array.isArray(d.errors)) errors = d.errors.map((x) => String(x));
    }
  } catch {
    if (res.status >= 500) {
      message = `The CarbonTrace API is not responding (${res.status}). Is the backend running on port 8010?`;
    }
  }
  return new ApiError(res.status, message, errors);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, init);
  } catch (e) {
    if (isAbort(e)) throw e;
    throw new ApiError(0, 'Cannot reach the CarbonTrace API. Check that the backend is running.');
  }
  if (!res.ok) throw await errorFromResponse(res);
  return (await res.json()) as T;
}

function jsonInit(body: unknown, signal?: AbortSignal): RequestInit {
  return {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body ?? {}),
    signal,
  };
}

function uploadForm(fields: UploadFields | undefined): FormData {
  const form = new FormData();
  if (!fields) return form;
  if (fields.plant_name) form.set('plant_name', fields.plant_name);
  if (fields.location) form.set('location', fields.location);
  if (fields.product) form.set('product', fields.product);
  if (fields.state) form.set('state', fields.state);
  if (fields.value_added_lakh_per_month != null && Number.isFinite(fields.value_added_lakh_per_month)) {
    form.set('value_added_lakh_per_month', String(fields.value_added_lakh_per_month));
  }
  return form;
}

const realApi: Api = {
  health: () => request<HealthResponse>('/health'),
  getTariffs: () => request<TariffsResponse>('/tariffs'),
  uploadDemo: (fields) => {
    const form = uploadForm(fields);
    form.set('preset', 'uci_demo');
    return request<UploadResponse>('/upload', { method: 'POST', body: form });
  },
  uploadCsv: (file, fields) => {
    const form = uploadForm(fields);
    form.set('file', file, file.name);
    return request<UploadResponse>('/upload', { method: 'POST', body: form });
  },
  getUpload: (uploadId) => request<UploadResponse>(`/uploads/${encodeURIComponent(uploadId)}`),
  analyze: (uploadId, body, signal) =>
    request<AnalyzeResponse>(`/analyze/${encodeURIComponent(uploadId)}`, jsonInit(body, signal)),
  explain: (uploadId, windowId, signal) =>
    request<ExplainResponse>(`/explain/${encodeURIComponent(uploadId)}/${windowId}`, { signal }),
  simulate: (uploadId, body, signal) =>
    request<SimulateResponse>(`/simulate/${encodeURIComponent(uploadId)}`, jsonInit(body, signal)),
  getPassport: (uploadId, query, signal) =>
    request<PassportData>(`/passport/${encodeURIComponent(uploadId)}${passportQueryString(query)}`, { signal }),
  fetchPassportPdf: async (uploadId, query) => {
    let res: Response;
    try {
      res = await fetch(realApi.passportPdfUrl(uploadId, query));
    } catch {
      throw new ApiError(0, 'Cannot reach the CarbonTrace API. Check that the backend is running.');
    }
    if (!res.ok) throw await errorFromResponse(res);
    return res.blob();
  },
  copilotStatus: (signal) => request<CopilotStatus>('/copilot/status', { signal }),
  copilotBrief: (uploadId, signal) =>
    request<CopilotBrief>(`/copilot/${encodeURIComponent(uploadId)}/brief`, { signal }),
  copilotChat: (uploadId, body, signal) =>
    request<CopilotChatResponse>(`/copilot/${encodeURIComponent(uploadId)}/chat`, jsonInit(body, signal)),
  passportPdfUrl: (uploadId, query) =>
    `${API_BASE}/passport/${encodeURIComponent(uploadId)}/pdf${passportQueryString(query)}`,
  templateUrl: () => `${API_BASE}/template.csv`,
};

// The mock is a separate chunk so the real build never executes fixture code.
const mock = () => import('./mock');

const mockApi: Api = {
  health: async () => (await mock()).mockApi.health(),
  getTariffs: async () => (await mock()).mockApi.getTariffs(),
  uploadDemo: async (fields) => (await mock()).mockApi.uploadDemo(fields),
  uploadCsv: async (file, fields) => (await mock()).mockApi.uploadCsv(file, fields),
  getUpload: async (id) => (await mock()).mockApi.getUpload(id),
  analyze: async (id, body, signal) => (await mock()).mockApi.analyze(id, body, signal),
  explain: async (id, windowId, signal) => (await mock()).mockApi.explain(id, windowId, signal),
  simulate: async (id, body, signal) => (await mock()).mockApi.simulate(id, body, signal),
  getPassport: async (id, query, signal) => (await mock()).mockApi.getPassport(id, query, signal),
  fetchPassportPdf: async (id, query) => (await mock()).mockApi.fetchPassportPdf(id, query),
  copilotStatus: async (signal) => (await mock()).mockApi.copilotStatus(signal),
  copilotBrief: async (id, signal) => (await mock()).mockApi.copilotBrief(id, signal),
  copilotChat: async (id, body, signal) => (await mock()).mockApi.copilotChat(id, body, signal),
  passportPdfUrl: realApi.passportPdfUrl,
  templateUrl: realApi.templateUrl,
};

export const api: Api = USE_MOCK ? mockApi : realApi;
