import { useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts/core';
import { LineChart } from 'echarts/charts';
import {
  AxisPointerComponent,
  DataZoomComponent,
  GridComponent,
  MarkAreaComponent,
  TooltipComponent,
} from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import type { AnalyzeResponse, WasteWindow } from '../api/types';
import { fmtDate, fmtDateTime, fmtHours, inr, num, parseNaive, signedNum } from '../lib/format';
import { Card } from './ui/card';
import { Disclosure, Segmented } from './shared';
import { cn } from '../lib/utils';
import { usePreferences } from '../app/preferences';

echarts.use([LineChart, GridComponent, TooltipComponent, DataZoomComponent, MarkAreaComponent, AxisPointerComponent, CanvasRenderer]);

const DAY = 86_400_000;
const MONO = '"JetBrains Mono Variable", ui-monospace, monospace';
const SANS = '"Inter Variable", ui-sans-serif, system-ui, sans-serif';
const TOP_WINDOWS = 5;


type RangeKey = '1W' | '1M' | '3M' | 'All';
const RANGE_DAYS: Record<RangeKey, number | null> = { '1W': 7, '1M': 30, '3M': 91, All: null };
const RANGE_OPTIONS = (Object.keys(RANGE_DAYS) as RangeKey[]).map((k) => ({ value: k, label: k }));

interface ParsedWindow {
  id: number;
  s: number;
  e: number;
  inr: number;
}

interface View {
  start: number;
  end: number;
}

function busiestRange(windows: ParsedWindow[], t0: number, tEnd: number, span: number): View {
  if (tEnd - t0 <= span) return { start: t0, end: tEnd };
  let best = Math.max(t0, tEnd - span);
  let bestSum = -1;
  for (let s = t0; s + span <= tEnd; s += DAY) {
    let sum = 0;
    for (const w of windows) if (w.s >= s && w.e <= s + span) sum += w.inr;
    if (sum > bestSum) {
      bestSum = sum;
      best = s;
    }
  }
  return { start: best, end: best + span };
}

function markAreaData(windows: ParsedWindow[], selectedId: number | null) {
  return windows.map((w) => {
    const sel = w.id === selectedId;
    return [
      {
        xAxis: w.s,
        itemStyle: {
          color: sel ? 'rgba(239,68,68,0.26)' : 'rgba(239,68,68,0.13)',
          borderColor: sel ? '#dc2626' : 'rgba(220,38,38,0.5)',
          borderWidth: sel ? 1.5 : 1,
        },
      },
      { xAxis: w.e },
    ];
  });
}

export function WasteTimeline({
  analysis,
  selectedId,
  onSelect,
  focus,
}: {
  analysis: AnalyzeResponse;
  selectedId: number | null;
  onSelect: (id: number) => void;
  focus: { id: number; nonce: number } | null;
}) {
  const { appearance } = usePreferences();
  const dark = appearance.mode === 'dark';
  const fontScale = appearance.fontSize === 'large' ? 1.125 : appearance.fontSize === 'small' ? 0.875 : 1;
  const ACTUAL_COLOR = dark ? '#f4f4f5' : '#0f172a';
  const EXPECTED_COLOR = dark ? '#a1a1aa' : '#94a3b8';
  const elRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const [view, setView] = useState<View | null>(null);

  const { series, windows } = analysis;

  const meta = useMemo(() => {
    const t0 = parseNaive(series.start);
    const step = series.step_minutes * 60_000;
    return { t0, step, tEnd: t0 + series.actual.length * step };
  }, [series]);

  const parsed = useMemo<ParsedWindow[]>(
    () => windows.map((w) => ({ id: w.window_id, s: parseNaive(w.start), e: parseNaive(w.end), inr: w.excess_inr })),
    [windows],
  );

  const parsedRef = useRef(parsed);
  parsedRef.current = parsed;
  const selectRef = useRef(onSelect);
  selectRef.current = onSelect;
  const selectedRef = useRef(selectedId);
  selectedRef.current = selectedId;
  const domainRef = useRef<{ t0: number; tEnd: number } | null>(null);

  useEffect(() => {
    const el = elRef.current;
    if (!el) return;
    const chart = echarts.init(el, undefined, { renderer: 'canvas' });
    chartRef.current = chart;
    domainRef.current = null;
    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(el);

    const hit = (x: number, y: number): ParsedWindow | null => {
      if (!chart.containPixel({ gridIndex: 0 }, [x, y])) return null;
      const t = chart.convertFromPixel({ xAxisIndex: 0 }, x) as unknown as number;
      const t2 = chart.convertFromPixel({ xAxisIndex: 0 }, x + 5) as unknown as number;
      const tol = Math.abs(t2 - t);
      let best: ParsedWindow | null = null;
      let bestD = Infinity;
      for (const w of parsedRef.current) {
        if (t < w.s - tol || t > w.e + tol) continue;
        const d = Math.abs((w.s + w.e) / 2 - t);
        if (d < bestD) {
          bestD = d;
          best = w;
        }
      }
      return best;
    };
    const zr = chart.getZr();
    zr.on('click', (e: { offsetX: number; offsetY: number }) => {
      const w = hit(e.offsetX, e.offsetY);
      if (w) selectRef.current(w.id);
    });
    zr.on('mousemove', (e: { offsetX: number; offsetY: number }) => {
      if (hit(e.offsetX, e.offsetY)) zr.setCursorStyle('pointer');
    });
    chart.on('datazoom', () => {
      const dz = (chart.getOption() as { dataZoom?: { startValue?: number; endValue?: number }[] }).dataZoom?.[0];
      if (dz && typeof dz.startValue === 'number' && typeof dz.endValue === 'number') {
        setView({ start: dz.startValue, end: dz.endValue });
      }
    });
    return () => {
      ro.disconnect();
      chart.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const { t0, step, tEnd } = meta;
    const sameDomain = domainRef.current?.t0 === t0 && domainRef.current?.tEnd === tEnd;
    let range: View | null = null;
    if (sameDomain) {
      const dz = (chart.getOption() as { dataZoom?: { startValue?: number; endValue?: number }[] } | null)?.dataZoom?.[0];
      if (dz && typeof dz.startValue === 'number' && typeof dz.endValue === 'number') {
        range = { start: dz.startValue, end: dz.endValue };
      }
    }
    if (!range) range = busiestRange(parsedRef.current, t0, tEnd, 30 * DAY);
    domainRef.current = { t0, tEnd };

    const actual = series.actual.map((v, i) => [t0 + i * step, v]);
    const expected = series.expected.map((v, i) => [t0 + i * step, v]);

    const row = (swatch: string, label: string, value: string, strong = false) =>
      `<div style="display:flex;align-items:center;justify-content:space-between;gap:18px;margin-top:3px">` +
      `<span style="display:inline-flex;align-items:center;gap:6px;color:${dark ? '#a1a1aa' : '#64748b'}">${swatch}${label}</span>` +
      `<span style="font-family:${MONO};font-variant-numeric:tabular-nums;color:${strong ? (dark ? '#f87171' : '#dc2626') : (dark ? '#f4f4f5' : '#0f172a')};font-weight:${strong ? 600 : 500}">${value}</span></div>`;
    const line = (c: string, dashed = false) =>
      `<span style="width:10px;height:0;border-top:2px ${dashed ? 'dashed' : 'solid'} ${c};border-radius:2px;display:inline-block"></span>`;

    const option: echarts.EChartsCoreOption = {
      animation: false,
      useUTC: true,
      textStyle: { fontFamily: SANS },
      grid: { left: 48, right: 16, top: 32, bottom: 84 },
      tooltip: {
        trigger: 'axis',
        confine: true,
        axisPointer: { type: 'line', lineStyle: { color: 'rgba(15,23,42,0.35)', type: 'dashed' } },
        backgroundColor: (dark ? '#18181b' : '#ffffff'),
        borderColor: (dark ? '#3f3f46' : '#e2e8f0'),
        borderWidth: 1,
        padding: [8, 10],
        textStyle: { color: (dark ? '#f4f4f5' : '#0f172a'), fontSize: 12 * fontScale, fontFamily: SANS },
        extraCssText: 'box-shadow:0 16px 40px -12px rgba(15,23,42,0.22);border-radius:10px;',
        formatter: (raw: unknown) => {
          const list = (Array.isArray(raw) ? raw : [raw]) as { seriesId?: string; value?: [number, number] }[];
          const a = list.find((p) => p.seriesId === 'actual');
          const e = list.find((p) => p.seriesId === 'expected');
          if (!a?.value || !e?.value) return '';
          const t = a.value[0];
          const delta = a.value[1] - e.value[1];
          const w = parsedRef.current.find((x) => t >= x.s && t < x.e);
          return (
            `<div style="min-width:190px"><div style="font-weight:600;font-size:${12 * fontScale}px;color:${dark ? '#f4f4f5' : '#0f172a'}">${fmtDateTime(t, true)}</div>` +
            row(line(ACTUAL_COLOR), 'Actual', `${num(a.value[1], 1)} kWh`) +
            row(line(EXPECTED_COLOR, true), 'Expected', `${num(e.value[1], 1)} kWh`) +
            row('', 'Difference', `${signedNum(delta, 1)} kWh`, delta > 0 && !!w) +
            (w
              ? `<div style="margin-top:6px;padding-top:6px;border-top:1px solid #e2e8f0;color:${dark ? '#fca5a5' : '#b91c1c'};font-size:${11 * fontScale}px;font-weight:600">Waste · ${inr(w.inr)} · click to see why</div>`
              : '') +
            `</div>`
          );
        },
      },
      xAxis: {
        type: 'time',
        min: t0,
        max: tEnd,
        axisLine: { lineStyle: { color: (dark ? '#52525b' : '#cbd5e1') } },
        axisTick: { show: false },
        axisLabel: { color: (dark ? '#a1a1aa' : '#64748b'), fontSize: 11 * fontScale, hideOverlap: true },
        splitLine: { show: false },
      },
      yAxis: {
        type: 'value',
        name: 'kWh',
        nameGap: 12,
        nameTextStyle: { color: (dark ? '#a1a1aa' : '#64748b'), fontSize: 11 * fontScale, align: 'right' },
        axisLabel: { color: (dark ? '#a1a1aa' : '#64748b'), fontSize: 11 * fontScale, fontFamily: MONO },
        splitLine: { lineStyle: { color: (dark ? '#27272a' : '#f1f5f9') } },
        splitNumber: 4,
      },
      dataZoom: [
        {
          type: 'inside',
          xAxisIndex: 0,
          startValue: range.start,
          endValue: range.end,
          minValueSpan: 2 * DAY,
          zoomOnMouseWheel: 'ctrl',
          moveOnMouseWheel: false,
          moveOnMouseMove: true,
          preventDefaultMouseMove: false,
        },
        {
          type: 'slider',
          xAxisIndex: 0,
          startValue: range.start,
          endValue: range.end,
          minValueSpan: 2 * DAY,
          height: 30,
          bottom: 14,
          left: 48,
          right: 16,
          borderColor: (dark ? '#3f3f46' : '#e2e8f0'),
          backgroundColor: (dark ? '#09090b' : '#f8fafc'),
          fillerColor: 'rgba(15,23,42,0.06)',
          dataBackground: { lineStyle: { color: (dark ? '#52525b' : '#cbd5e1'), width: 0.6 }, areaStyle: { color: 'rgba(148,163,184,0.22)' } },
          selectedDataBackground: { lineStyle: { color: (dark ? '#a1a1aa' : '#64748b'), width: 0.6 }, areaStyle: { color: 'rgba(100,116,139,0.28)' } },
          handleSize: '90%',
          handleStyle: { color: (dark ? '#18181b' : '#ffffff'), borderColor: '#94a3b8' },
          moveHandleSize: 5,
          moveHandleStyle: { color: (dark ? '#52525b' : '#cbd5e1') },
          emphasis: { moveHandleStyle: { color: '#94a3b8' }, handleStyle: { borderColor: (dark ? '#d4d4d8' : '#475569') } },
          brushSelect: false,
          textStyle: { color: (dark ? '#a1a1aa' : '#64748b'), fontSize: 10 * fontScale, fontFamily: MONO },
          labelFormatter: (v: number) => fmtDate(v, false),
        },
      ],
      series: [
        {
          id: 'expected',
          name: 'Expected kWh',
          type: 'line',
          data: expected,
          showSymbol: false,
          sampling: 'lttb',
          lineStyle: { width: 1.5, color: EXPECTED_COLOR, type: 'dashed' },
          itemStyle: { color: EXPECTED_COLOR },
          emphasis: { disabled: true },
          z: 2,
        },
        {
          id: 'actual',
          name: 'Actual kWh',
          type: 'line',
          data: actual,
          showSymbol: false,
          sampling: 'lttb',
          lineStyle: { width: 1.25, color: ACTUAL_COLOR },
          itemStyle: { color: ACTUAL_COLOR },
          emphasis: { disabled: true },
          z: 3,
          markArea: { silent: true, data: markAreaData(parsedRef.current, selectedRef.current) },
        },
      ],
    };
    chart.setOption(option, true);
    setView(range);
  }, [meta, series, parsed, dark, fontScale, ACTUAL_COLOR, EXPECTED_COLOR]);

  useEffect(() => {
    chartRef.current?.setOption({ series: [{ id: 'actual', markArea: { silent: true, data: markAreaData(parsed, selectedId) } }] });
  }, [parsed, selectedId]);

  const zoomTo = (start: number, end: number) => {
    const chart = chartRef.current;
    if (!chart) return;
    chart.dispatchAction({ type: 'dataZoom', dataZoomIndex: 0, startValue: start, endValue: end });
    chart.dispatchAction({ type: 'dataZoom', dataZoomIndex: 1, startValue: start, endValue: end });
    setView({ start, end });
  };

  useEffect(() => {
    if (!focus) return;
    const w = parsedRef.current.find((x) => x.id === focus.id);
    if (!w) return;
    zoomTo(Math.max(meta.t0, w.s - 3 * DAY), Math.min(meta.tEnd, w.e + 3 * DAY));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus?.nonce]);

  const setRange = (key: RangeKey) => {
    const days = RANGE_DAYS[key];
    if (days == null || days * DAY >= meta.tEnd - meta.t0) {
      zoomTo(meta.t0, meta.tEnd);
      return;
    }
    const span = days * DAY;
    const sel = parsed.find((w) => w.id === selectedId);
    const cur = view ?? { start: meta.t0, end: meta.tEnd };
    const selVisible = sel && sel.s >= cur.start && sel.e <= cur.end;
    const centre = selVisible && sel ? (sel.s + sel.e) / 2 : (cur.start + cur.end) / 2;
    let start = centre - span / 2;
    start = Math.max(meta.t0, Math.min(start, meta.tEnd - span));
    zoomTo(start, start + span);
  };

  const activeRange = useMemo<RangeKey | null>(() => {
    if (!view) return null;
    const span = view.end - view.start;
    const full = meta.tEnd - meta.t0;
    if (span >= full * 0.995) return 'All';
    for (const k of ['1W', '1M', '3M'] as RangeKey[]) {
      const d = (RANGE_DAYS[k] as number) * DAY;
      if (Math.abs(span - d) < d * 0.02) return k;
    }
    return null;
  }, [view, meta]);

  return (
    <Card className="min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 px-5 pt-5">
        <div className="min-w-0">
          <h2 className="text-[15px] font-semibold text-slate-900">Electricity use</h2>
          <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-600">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-0.5 w-4 rounded bg-slate-900" aria-hidden /> Actual
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-0 w-4 border-t-2 border-dashed border-slate-400" aria-hidden /> Expected
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2.5 rounded-[3px] bg-red-100 ring-1 ring-red-300" aria-hidden /> Waste, click to see why
            </span>
          </div>
        </div>
        <Segmented ariaLabel="Zoom range" options={RANGE_OPTIONS} value={activeRange} onChange={setRange} />
      </div>

      <div
        ref={elRef}
        className="mt-2 h-[400px] w-full"
        role="img"
        aria-label="Hourly actual electricity use against the expected level, with waste windows shaded in red"
      />
    </Card>
  );
}

function WindowRow({
  w,
  rank,
  active,
  onSelect,
}: {
  w: WasteWindow;
  rank: number;
  active: boolean;
  onSelect: (id: number) => void;
}) {
  return (
    <li>
      <button
        type="button"
        onClick={() => onSelect(w.window_id)}
        aria-current={active ? 'true' : undefined}
        className={cn(
          'grid w-full cursor-pointer grid-cols-[20px_minmax(0,1fr)_auto] items-center gap-x-3 px-5 py-3 text-left transition-colors duration-150 focus-visible:bg-slate-50 focus-visible:outline-none',
          active ? 'bg-red-50' : 'hover:bg-slate-50',
        )}
      >
        <span className="num text-xs text-slate-500">{rank}</span>
        <span className="min-w-0">
          <span className="num block text-[13px] font-medium text-slate-900">{fmtDateTime(w.start)}</span>
          <span className="num mt-0.5 block text-xs text-slate-500">
            {fmtHours(w.duration_hours)} · +{num(w.excess_kwh)} kWh
          </span>
        </span>
        <span className="num text-sm font-semibold text-red-700">{inr(w.excess_inr)}</span>
      </button>
    </li>
  );
}

export function WindowList({
  windows,
  selectedId,
  onSelect,
}: {
  windows: WasteWindow[];
  selectedId: number | null;
  onSelect: (id: number) => void;
}) {
  const sorted = useMemo(() => [...windows].sort((a, b) => b.excess_inr - a.excess_inr), [windows]);
  const top = sorted.slice(0, TOP_WINDOWS);
  const rest = sorted.slice(TOP_WINDOWS);

  return (
    <Card className="relative min-w-0 lg:h-full lg:min-h-[420px]">
      <div className="flex flex-col lg:absolute lg:inset-0">
        <h2 className="px-5 pt-5 pb-3 text-[15px] font-semibold text-slate-900">
          {sorted.length > 0 ? `Top ${top.length} waste windows` : 'Waste windows'}
        </h2>
        {sorted.length === 0 ? (
          <div className="flex flex-1 items-center justify-center px-6 py-10 text-center text-[13px] text-slate-500">
            No waste windows were found in this period.
          </div>
        ) : (
          <div className="min-h-0 flex-1 overflow-y-auto pb-3 max-lg:max-h-[520px]">
            <ol className="divide-y divide-slate-100 border-y border-slate-100">
              {top.map((w, i) => (
                <WindowRow key={w.window_id} w={w} rank={i + 1} active={w.window_id === selectedId} onSelect={onSelect} />
              ))}
            </ol>
            {rest.length > 0 ? (
              <Disclosure label={`View all ${sorted.length}`} openLabel="Show top 5 only" triggerClassName="mx-5 mt-3">
                <ol start={TOP_WINDOWS + 1} className="mt-3 divide-y divide-slate-100 border-y border-slate-100">
                  {rest.map((w, i) => (
                    <WindowRow
                      key={w.window_id}
                      w={w}
                      rank={TOP_WINDOWS + i + 1}
                      active={w.window_id === selectedId}
                      onSelect={onSelect}
                    />
                  ))}
                </ol>
              </Disclosure>
            ) : null}
          </div>
        )}
      </div>
    </Card>
  );
}
