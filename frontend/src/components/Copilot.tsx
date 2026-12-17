import { useCallback, useEffect, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { useLocation } from 'react-router-dom';
import { motion } from 'framer-motion';
import { ArrowUp, ChevronRight, RotateCw, Sparkles, X } from 'lucide-react';
import { api, isAbort, toApiError } from '../api/client';
import type { CopilotBrief, CopilotChatResponse, CopilotStatus } from '../api/types';
import { useStore, type Lang } from '../app/store';
import { Sheet, SheetClose, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from './ui/sheet';
import { Button } from './ui/button';
import { Badge } from './ui/badge';
import { Skeleton } from './ui/skeleton';
import { Segmented } from './shared';

const MAX_MESSAGE = 1000;
const MAX_EXCHANGES = 40;

const SUGGESTIONS: { label: string; en: string; hi: string }[] = [
  { label: 'Fix first?', en: 'What should I fix first?', hi: 'Sabse pehle kya fix karu?' },
  { label: 'Why high bill?', en: 'Why is my bill so high?', hi: 'Bill itna zyada kyun hai?' },
  { label: 'Waste?', en: 'Where is the waste?', hi: 'Waste kahan ho raha hai?' },
];

const LANG_OPTIONS: { value: Lang; label: string }[] = [
  { value: 'en', label: 'English' },
  { value: 'hi', label: 'Hinglish' },
];

/** One question and its answer. The answer is stored on the question it belongs to, so a slow
 *  response can never be shown under a different prompt. */
interface Exchange {
  id: number;
  prompt: string;
  lang: Lang;
  status: 'pending' | 'done' | 'error';
  response: CopilotChatResponse | null;
  error: string | null;
}

function Answer({ x, llmTitle, onRetry }: { x: Exchange; llmTitle: string | undefined; onRetry: () => void }) {
  if (x.status === 'pending') {
    return (
      <div role="status" className="w-[78%] space-y-2 rounded-2xl rounded-bl-md border border-slate-200 bg-slate-50 px-3 py-3">
        <span className="sr-only">Working on an answer</span>
        <Skeleton className="h-3 w-full" />
        <Skeleton className="h-3 w-11/12" />
        <Skeleton className="h-3 w-2/3" />
      </div>
    );
  }
  if (x.status === 'error') {
    return (
      <div role="alert" className="max-w-[92%] rounded-2xl rounded-bl-md border border-red-200 bg-red-50 px-3 py-2.5">
        <p className="text-[13px] font-medium text-red-700">No answer came back.</p>
        {x.error ? <p className="mt-0.5 text-xs text-red-600 [overflow-wrap:anywhere]">{x.error}</p> : null}
        <Button variant="destructive" size="sm" className="mt-2 h-7" onClick={onRetry}>
          <RotateCw />
          Try again
        </Button>
      </div>
    );
  }
  const r = x.response;
  if (!r) return null;
  return (
    <div className="max-w-[92%]">
      <div className="rounded-2xl rounded-bl-md border border-slate-200 bg-slate-50 px-3 py-2.5">
        <p
          lang={x.lang === 'hi' ? 'hi-Latn' : 'en'}
          className="text-[13px] leading-relaxed whitespace-pre-wrap text-slate-800 [overflow-wrap:anywhere]"
        >
          {r.answer}
        </p>
      </div>
      {r.llm_used || r.facts_used.length > 0 ? (
        <div className="mt-1.5 flex items-start gap-2 px-1">
          {r.llm_used ? (
            <Badge variant="slate" title={llmTitle} className="mt-px shrink-0">
              LLM
            </Badge>
          ) : null}
          {r.facts_used.length > 0 ? (
            <details className="group min-w-0 text-[11px] text-slate-500">
              <summary className="inline-flex cursor-pointer list-none items-center gap-1 rounded-sm transition-colors hover:text-slate-800 focus-visible:ring-2 focus-visible:ring-slate-400 focus-visible:outline-none [&::-webkit-details-marker]:hidden">
                <ChevronRight className="size-3 transition-transform group-open:rotate-90" aria-hidden />
                Facts used
              </summary>
              <ul className="mt-1.5 flex flex-wrap gap-1">
                {r.facts_used.map((f, i) => (
                  <li key={`${f}-${i}`} className="num rounded-md border border-slate-200 bg-white px-1.5 py-0.5 text-[10px] text-slate-600">
                    {f}
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export default function Copilot() {
  const { pathname } = useLocation();
  const { upload, lang, setLang, analysis } = useStore();
  const uploadId = upload?.upload_id ?? null;
  const analysing = analysis.loading;

  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Exchange[]>([]);
  const [draft, setDraft] = useState('');
  const [status, setStatus] = useState<CopilotStatus | null>(null);
  const [brief, setBrief] = useState<CopilotBrief | null>(null);
  const [briefError, setBriefError] = useState<string | null>(null);
  const [briefAttempt, setBriefAttempt] = useState(0);

  const nextId = useRef(1);
  const inflight = useRef(new Map<number, { ctrl: AbortController; key: string }>());
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const logRef = useRef<HTMLDivElement>(null);

  // A different upload means different figures: drop the thread and any answers still in flight.
  useEffect(() => {
    const live = inflight.current;
    setItems([]);
    setDraft('');
    setBrief(null);
    setBriefError(null);
    if (!uploadId) setOpen(false);
    return () => {
      live.forEach((r) => r.ctrl.abort());
      live.clear();
    };
  }, [uploadId]);

  useEffect(() => {
    if (!open || status) return;
    let cancelled = false;
    api
      .copilotStatus()
      .then((s) => {
        if (!cancelled) setStatus(s);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [open, status]);

  // The brief quotes the waste analysis and the latest saved plan, so it is refreshed each time the panel opens.
  useEffect(() => {
    if (!open || !uploadId || analysing) return;
    const ctrl = new AbortController();
    setBriefError(null);
    api
      .copilotBrief(uploadId, ctrl.signal)
      .then((b) => {
        if (!ctrl.signal.aborted) setBrief(b);
      })
      .catch((e) => {
        if (isAbort(e) || ctrl.signal.aborted) return;
        setBrief(null);
        setBriefError(toApiError(e).message);
      });
    return () => ctrl.abort();
  }, [open, uploadId, analysing, briefAttempt]);

  useEffect(() => {
    const el = logRef.current;
    if (el && items.length > 0) el.scrollTop = el.scrollHeight;
  }, [items, open]);

  const run = useCallback(
    (id: number, prompt: string, l: Lang) => {
      if (!uploadId) return;
      const ctrl = new AbortController();
      inflight.current.set(id, { ctrl, key: `${l}|${prompt}` });
      const settle = (patch: Partial<Exchange>) => {
        if (inflight.current.get(id)?.ctrl === ctrl) inflight.current.delete(id);
        if (ctrl.signal.aborted) return;
        setItems((prev) => prev.map((x) => (x.id === id ? { ...x, ...patch } : x)));
      };
      api
        .copilotChat(uploadId, { message: prompt, language: l === 'hi' ? 'hinglish' : 'en' }, ctrl.signal)
        .then((response) => settle({ status: 'done', response, error: null }))
        .catch((e) => {
          if (isAbort(e)) {
            settle({});
            return;
          }
          const err = toApiError(e);
          settle({ status: 'error', response: null, error: [err.message, ...err.errors].filter(Boolean).join(' — ') });
        });
    },
    [uploadId],
  );

  const send = (raw: string) => {
    const prompt = raw.trim().slice(0, MAX_MESSAGE);
    if (!prompt || !uploadId) return;
    // A double tap on a chip or on Enter must not queue the same question twice.
    const key = `${lang}|${prompt}`;
    for (const r of inflight.current.values()) if (r.key === key) return;
    const id = nextId.current++;
    setItems((prev) => [
      ...prev.slice(-(MAX_EXCHANGES - 1)),
      { id, prompt, lang, status: 'pending', response: null, error: null },
    ]);
    setDraft('');
    run(id, prompt, lang);
    inputRef.current?.focus();
  };

  const retry = (x: Exchange) => {
    if (inflight.current.has(x.id)) return;
    setItems((prev) => prev.map((i) => (i.id === x.id ? { ...i, status: 'pending', error: null } : i)));
    run(x.id, x.prompt, x.lang);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return;
    e.preventDefault();
    send(draft);
  };

  if (!upload || pathname === '/') return null;

  const llmTitle = status?.provider ? `Provider: ${status.provider}` : undefined;

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>
        <Button
          variant="outline"
          className="fixed right-5 bottom-[104px] z-30 h-10 rounded-full pr-4 pl-3.5 shadow-[0_8px_24px_-12px_rgba(15,23,42,0.35)] lg:bottom-5"
        >
          <Sparkles />
          Ask AI
        </Button>
      </SheetTrigger>
      <SheetContent
        hideClose
        overlayClassName="bg-slate-900/10 backdrop-blur-none"
        onOpenAutoFocus={(e) => {
          e.preventDefault();
          inputRef.current?.focus();
        }}
        className="inset-y-auto top-auto right-4 bottom-4 h-[min(640px,calc(100dvh-32px))] w-[420px] max-w-[calc(100vw-32px)] overflow-hidden rounded-2xl border shadow-[0_24px_70px_-20px_rgba(15,23,42,0.35)]"
      >
        <motion.div
          className="flex h-full min-h-0 flex-col"
          initial={{ y: 16, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          transition={{ duration: 0.2, ease: 'easeOut' }}
        >
          <header className="flex items-center gap-3 border-b border-slate-200 px-4 py-3">
            <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-700">
              <Sparkles className="size-4" aria-hidden />
            </span>
            <div className="min-w-0 flex-1">
              <SheetTitle className="text-sm">Plant copilot</SheetTitle>
              <SheetDescription className="mt-0.5 truncate text-[11px]">Answers use your computed plant data.</SheetDescription>
            </div>
            <SheetClose asChild>
              <Button variant="ghost" size="icon" aria-label="Close copilot">
                <X />
              </Button>
            </SheetClose>
          </header>

          <div
            ref={logRef}
            role="log"
            aria-label="Conversation"
            className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4"
          >
            <section aria-label="Plant brief" aria-busy={!brief && !briefError} className="max-w-[92%]">
              <div className="rounded-2xl rounded-bl-md border border-slate-200 bg-slate-50 px-3 py-2.5">
                <p className="flex items-center gap-1.5 text-xs font-semibold text-slate-900">
                  Your plant in brief
                  {brief?.llm_used ? (
                    <Badge variant="slate" title={llmTitle}>
                      LLM
                    </Badge>
                  ) : null}
                </p>
                {brief ? (
                  <p
                    lang={lang === 'hi' ? 'hi-Latn' : 'en'}
                    className="mt-1 text-[13px] leading-relaxed whitespace-pre-wrap text-slate-800 [overflow-wrap:anywhere]"
                  >
                    {lang === 'hi' ? brief.brief_hi || brief.brief_en : brief.brief_en}
                  </p>
                ) : briefError ? (
                  <div role="alert" className="mt-1">
                    <p className="text-xs text-red-700 [overflow-wrap:anywhere]">The brief could not be loaded. {briefError}</p>
                    <Button variant="destructive" size="sm" className="mt-2 h-7" onClick={() => setBriefAttempt((n) => n + 1)}>
                      <RotateCw />
                      Try again
                    </Button>
                  </div>
                ) : (
                  <div className="mt-2 space-y-2 pb-1">
                    <Skeleton className="h-3 w-full" />
                    <Skeleton className="h-3 w-11/12" />
                    <Skeleton className="h-3 w-2/3" />
                  </div>
                )}
              </div>
            </section>
            {items.map((x) => (
              <div key={x.id} className="space-y-2">
                <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-slate-900 px-3 py-2 text-[13px] leading-relaxed whitespace-pre-wrap text-white [overflow-wrap:anywhere]">
                  {x.prompt}
                </p>
                <Answer x={x} llmTitle={llmTitle} onRetry={() => retry(x)} />
              </div>
            ))}
          </div>

          <div className="border-t border-slate-200 px-4 pt-3 pb-3">
            <div role="group" aria-label="Suggested questions" className="flex flex-wrap gap-1.5">
              {SUGGESTIONS.map((s) => (
                <button
                  key={s.label}
                  type="button"
                  onClick={() => send(lang === 'hi' ? s.hi : s.en)}
                  className="h-7 cursor-pointer rounded-full border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900 focus-visible:ring-2 focus-visible:ring-slate-400 focus-visible:outline-none"
                >
                  {s.label}
                </button>
              ))}
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                send(draft);
              }}
              className="mt-2.5 rounded-xl border border-slate-200 bg-white shadow-xs transition-colors focus-within:border-slate-400 focus-within:ring-2 focus-within:ring-slate-900/10"
            >
              <label htmlFor="copilot-input" className="sr-only">
                Ask the plant copilot
              </label>
              <textarea
                id="copilot-input"
                ref={inputRef}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={onKeyDown}
                rows={2}
                maxLength={MAX_MESSAGE}
                aria-describedby="copilot-input-hint"
                placeholder={lang === 'hi' ? 'Apne plant ke baare mein poochho' : 'Ask about your plant'}
                className="block h-[52px] w-full resize-none bg-transparent px-3 pt-2.5 text-[13px] leading-5 text-slate-900 outline-none placeholder:text-slate-400"
              />
              <div className="flex items-center justify-between gap-2 px-2 pb-2">
                <Segmented ariaLabel="Answer language" options={LANG_OPTIONS} value={lang} onChange={setLang} />
                <div className="flex items-center gap-2">
                  <span id="copilot-input-hint" className="text-[10px] text-slate-500">
                    Enter to send<span className="sr-only">, Shift+Enter for a new line</span>
                  </span>
                  <Button type="submit" size="icon" disabled={!draft.trim()} aria-label="Send">
                    <ArrowUp />
                  </Button>
                </div>
              </div>
            </form>
          </div>
        </motion.div>
      </SheetContent>
    </Sheet>
  );
}
