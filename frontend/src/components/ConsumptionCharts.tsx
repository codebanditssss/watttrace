import { useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts/core';
import { BarChart, LineChart, PieChart } from 'echarts/charts';
import { AriaComponent, GridComponent, LegendComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import type { AnalyzeResponse, TariffPreset } from '../api/types';
import { fmtDate, num, parseNaive } from '../lib/format';
import { consumptionByZone, REPORT_RANGES, reportRange } from '../lib/report';
import type { ReportRange } from '../lib/report';
import { Card } from './ui/card';

echarts.use([BarChart, LineChart, PieChart, AriaComponent, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

interface Palette {
  text: string;
  muted: string;
  line: string;
  surface: string;
  accent: string;
  fontSize: number;
}

/** Canvas charts do not inherit CSS; resolve their colours again on appearance changes. */
function ReportChart({ build, label, empty }: {
  build: (palette: Palette) => echarts.EChartsCoreOption;
  label: string;
  empty?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const mutedRef = useRef<HTMLSpanElement>(null);
  const lineRef = useRef<HTMLSpanElement>(null);
  const accentRef = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || empty) return;
    const chart = echarts.init(el, undefined, { renderer: 'canvas' });
    const render = () => {
      const style = getComputedStyle(el);
      const palette: Palette = {
        text: style.color,
        muted: getComputedStyle(mutedRef.current!).color,
        line: getComputedStyle(lineRef.current!).borderTopColor,
        accent: getComputedStyle(accentRef.current!).color,
        surface: getComputedStyle(el.closest('[data-report-panel]')!).backgroundColor,
        fontSize: Math.max(11, parseFloat(getComputedStyle(document.documentElement).fontSize) * 0.75),
      };
      chart.setOption({
        animation: false,
        useUTC: true,
        aria: { enabled: true },
        textStyle: { fontFamily: style.fontFamily, fontSize: palette.fontSize, color: palette.text },
        ...build(palette),
      }, true);
    };
    render();
    const resize = new ResizeObserver(() => chart.resize());
    resize.observe(el);
    const appearance = new MutationObserver(render);
    appearance.observe(document.documentElement, { attributes: true });
    appearance.observe(document.body, { attributes: true });
    return () => { resize.disconnect(); appearance.disconnect(); chart.dispose(); };
  }, [build, empty]);
  return (
    <div className="relative min-w-0">
      <span ref={mutedRef} className="pointer-events-none absolute opacity-0 text-slate-500" aria-hidden />
      <span ref={lineRef} className="pointer-events-none absolute border-slate-200 opacity-0" aria-hidden />
      <span ref={accentRef} className="pointer-events-none absolute text-emerald-600 opacity-0" aria-hidden />
      {empty ? (
        <div className="flex h-[300px] items-center justify-center px-5 text-center text-sm text-slate-500" role="status">
          No readings available for this range.
        </div>
      ) : <div ref={ref} className="h-[300px] w-full text-slate-900" role="img" aria-label={label} />}
    </div>
  );
}

function cartesian(p: Palette, unit: string): echarts.EChartsCoreOption {
  return {
    grid: { left: 16, right: 20, top: 42, bottom: 24, containLabel: true },
    tooltip: {
      trigger: 'axis', confine: true, renderMode: 'richText',
      backgroundColor: p.surface, borderColor: p.line,
      textStyle: { color: p.text, fontSize: p.fontSize },
      valueFormatter: (v: unknown) => `${num(typeof v === 'number' ? v : Number(v), 1)} ${unit}`,
    },
    legend: { top: 4, textStyle: { color: p.muted, fontSize: p.fontSize }, itemWidth: 14 },
    xAxis: {
      type: 'category', axisTick: { show: false },
      axisLabel: { color: p.muted, hideOverlap: true, fontSize: p.fontSize },
      axisLine: { lineStyle: { color: p.line } },
    },
    yAxis: {
      type: 'value', name: unit, splitNumber: 4,
      nameTextStyle: { color: p.muted, fontSize: p.fontSize },
      axisLabel: { color: p.muted, fontSize: p.fontSize, formatter: (v: number) => v >= 1000 ? `${num(v / 1000, 1)}k` : num(v) },
      splitLine: { lineStyle: { color: p.line, type: 'dashed' } },
    },
  };
}

export default function ConsumptionCharts({ analysis, tariff }: {
  analysis: AnalyzeResponse;
  tariff: TariffPreset | null;
}) {
  const [range, setRange] = useState<ReportRange>('1M');
  const view = useMemo(() => {
    const bounds = reportRange(analysis, range);
    const actual: [number, number][] = [];
    const expected: [number, number | null][] = [];
    analysis.series.actual.forEach((v, i) => {
      const t = bounds.seriesStart + i * bounds.step;
      if (Number.isFinite(t) && t >= bounds.start && t < bounds.end && Number.isFinite(v)) {
        actual.push([t, v]);
        const e = analysis.series.expected[i];
        expected.push([t, Number.isFinite(e) ? e : null]);
      }
    });
    const daily = analysis.daily.filter((d) => {
      const t = parseNaive(d.d);
      return t + 86_400_000 > bounds.start && t < bounds.end && Number.isFinite(d.actual);
    });
    return { actual, expected, daily, zones: consumptionByZone(actual, tariff) };
  }, [analysis, range, tariff]);

  const hourlyOption = useMemo(() => (p: Palette): echarts.EChartsCoreOption => ({
    ...cartesian(p, 'kWh'),
    xAxis: {
      type: 'time', axisTick: { show: false }, splitNumber: 4,
      axisLabel: { color: p.muted, fontSize: p.fontSize, hideOverlap: true },
      axisLine: { lineStyle: { color: p.line } },
    },
    series: [
      { name: 'Actual', type: 'line', data: view.actual, showSymbol: false, sampling: 'lttb', itemStyle: { color: p.text }, lineStyle: { width: 1.5 } },
      { name: 'Expected', type: 'line', data: view.expected, showSymbol: false, sampling: 'lttb', itemStyle: { color: p.accent }, lineStyle: { width: 1.5, type: 'dashed' } },
    ],
  }), [view]);

  const dailyOption = useMemo(() => (p: Palette): echarts.EChartsCoreOption => ({
    ...cartesian(p, 'kWh'),
    xAxis: {
      type: 'category', data: view.daily.map((d) => d.d),
      axisLabel: { color: p.muted, fontSize: p.fontSize, hideOverlap: true, formatter: (v: string) => fmtDate(v, false) },
      axisLine: { lineStyle: { color: p.line } }, axisTick: { show: false },
    },
    series: [{ name: 'Daily grid use', type: 'bar', data: view.daily.map((d) => d.actual), itemStyle: { color: p.accent, borderRadius: [3, 3, 0, 0] }, barMaxWidth: 32 }],
  }), [view]);

  const shareOption = useMemo(() => (p: Palette): echarts.EChartsCoreOption => {
    if (!view.zones) return {
      ...cartesian(p, 'kWh'),
      xAxis: {
        type: 'category', data: view.daily.map((d) => d.d),
        axisLabel: { color: p.muted, fontSize: p.fontSize, hideOverlap: true, formatter: (v: string) => fmtDate(v, false) },
        axisLine: { lineStyle: { color: p.line } }, axisTick: { show: false },
      },
      series: [
        { name: 'Actual', type: 'line', data: view.daily.map((d) => d.actual), itemStyle: { color: p.text }, showSymbol: view.daily.length < 15 },
        { name: 'Expected', type: 'line', data: view.daily.map((d) => d.expected), itemStyle: { color: p.accent }, lineStyle: { type: 'dashed' }, showSymbol: false },
      ],
    };
    return {
      color: [p.accent, '#d97706', '#0ea5e9', p.muted],
      tooltip: {
        trigger: 'item', confine: true, renderMode: 'richText',
        backgroundColor: p.surface, borderColor: p.line, textStyle: { color: p.text, fontSize: p.fontSize },
        formatter: '{b}\n{c} kWh ({d}%)',
      },
      legend: { bottom: 12, textStyle: { color: p.muted, fontSize: p.fontSize }, itemWidth: 12, itemGap: 12 },
      series: [{
        name: 'Grid consumption share', type: 'pie', radius: ['40%', '65%'], center: ['50%', '43%'],
        data: view.zones.map((d) => ({ ...d, value: Number(d.value.toFixed(2)) })),
        label: { show: false }, emphasis: { label: { show: false }, scale: false },
        itemStyle: { borderWidth: 3, borderColor: p.surface },
      }],
    };
  }, [view]);

  const sum = view.actual.reduce((s, [, v]) => s + v, 0);
  return (
    <section className="mt-6 min-w-0 space-y-4" aria-label="Consumption graphs">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-slate-900">Consumption over time</h2>
          <p className="mt-1 text-xs text-slate-500">Latest available readings · plant-local time</p>
        </div>
        <div className="inline-flex max-w-full gap-1 rounded-lg border border-slate-200 bg-white p-1" role="group" aria-label="Report time range">
          {REPORT_RANGES.map((r) => (
            <button type="button" key={r} aria-pressed={range === r} onClick={() => setRange(r)}
              className={`cursor-pointer rounded-md px-3 py-1.5 text-xs font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-500 ${range === r ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-100'}`}>
              {r}
            </button>
          ))}
        </div>
      </div>
      <Card data-report-panel className="min-w-0 overflow-hidden">
        <div className="px-5 pt-5">
          <h3 className="text-sm font-semibold text-slate-900">Hourly electricity consumption</h3>
          <p className="mt-1 text-xs text-slate-500" aria-live="polite">
            {num(sum)} kWh across {num(view.actual.length)} hourly readings
            {view.actual.length ? ` · ${fmtDate(view.actual[0][0], false)} – ${fmtDate(view.actual[view.actual.length - 1][0], false)}` : ''}
          </p>
        </div>
        <ReportChart build={hourlyOption} empty={!view.actual.length} label="Hourly actual and model-expected grid electricity consumption in kWh" />
      </Card>
      <div className="grid min-w-0 grid-cols-1 gap-4 lg:grid-cols-2">
        <Card data-report-panel className="min-w-0 overflow-hidden">
          <div className="px-5 pt-5">
            <h3 className="text-sm font-semibold text-slate-900">Daily electricity consumption</h3>
            <p className="mt-1 text-xs text-slate-500">Recorded daily totals · kWh</p>
          </div>
          <ReportChart build={dailyOption} empty={!view.daily.length} label="Daily total grid electricity consumption in kWh" />
        </Card>
        <Card data-report-panel className="min-w-0 overflow-hidden">
          <div className="px-5 pt-5">
            <h3 className="text-sm font-semibold text-slate-900">{view.zones ? 'Consumption by tariff zone' : 'Daily actual vs expected'}</h3>
            <p className="mt-1 text-xs text-slate-500">{view.zones ? 'Share of grid kWh, not cost · solar window ≠ solar generation' : 'Model estimate, not a production target'}</p>
          </div>
          <ReportChart build={shareOption} empty={view.zones ? sum <= 0 : !view.daily.length} label={view.zones ? `Grid electricity share: ${view.zones.map((z) => `${z.name} ${num(z.value)} kWh`).join(', ')}` : 'Daily actual electricity use compared with model-expected consumption'} />
        </Card>
      </div>
    </section>
  );
}
