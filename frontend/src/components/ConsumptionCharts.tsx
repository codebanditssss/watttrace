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
    window.addEventListener('tonnetrace:appearance', render);
    return () => { resize.disconnect(); window.removeEventListener('tonnetrace:appearance', render); chart.dispose(); };
  }, [build, empty]);
  return (
    <div className="relative min-w-0">
      <span ref={mutedRef} className="pointer-events-none absolute opacity-0 text-slate-500" aria-hidden />
      <span ref={lineRef} className="pointer-events-none absolute border-slate-200 opacity-0" aria-hidden />
      <span ref={accentRef} className="pointer-events-none absolute text-[var(--signal)] opacity-0" aria-hidden />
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
      color: [p.accent, '#7286cb', '#53b6b4', p.muted],
      tooltip: {
        trigger: 'item', confine: true, renderMode: 'richText',
        backgroundColor: p.surface, borderColor: p.line, textStyle: { color: p.text, fontSize: p.fontSize },
        formatter: '{b}\n{c} kWh ({d}%)',
      },
      legend: { bottom: 12, textStyle: { color: p.muted, fontSize: p.fontSize }, itemWidth: 12, itemGap: 12 },
      series: [{
        name: 'Grid consumption share', type: 'pie', radius: ['40%', '65%'], center: ['50%', '43%'],
        data: view.zones.map((d) => ({ ...d, value: Number(d.value.toFixed(2)) })),
        label: { show: true, position: 'inside', formatter: (d: {percent: number}) => d.percent > 8 ? `${Math.round(d.percent)}%` : '', fontSize: p.fontSize, fontWeight: 600, color: '#151515', textBorderColor: '#ffffffaa', textBorderWidth: 2 },
        itemStyle: { borderWidth: 3, borderColor: p.surface },
      }],
    };
  }, [view]);

  const sum = view.actual.reduce((s, [, v]) => s + v, 0);
  const peak = view.actual.reduce<[number, number] | null>((highest, point) =>
    !highest || point[1] > highest[1] ? point : highest, null);
  return (
    <section className="mt-6 min-w-0 space-y-4" aria-label="Consumption graphs">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold text-slate-900">Consumption over time</h2>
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
        <div className="flex flex-wrap items-start justify-between gap-2 px-5 pt-5">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">Hourly electricity consumption</h3>
            <p className="mt-1 text-xs text-slate-500" aria-live="polite">
              {num(sum)} kWh across {num(view.actual.length)} hourly readings
              {view.actual.length ? ` · ${fmtDate(view.actual[0][0], false)} – ${fmtDate(view.actual[view.actual.length - 1][0], false)}` : ''}
            </p>
          </div>
          {peak && (
            <p className="text-xs text-slate-500">
              Highest hour <strong className="mx-1 text-slate-900">{num(peak[1], 1)} kWh</strong>
              {fmtDate(peak[0], false)}, {String(new Date(peak[0]).getUTCHours()).padStart(2, '0')}:00
            </p>
          )}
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
      {view.daily.length > 0 && (
        <details className="panel rounded-xl border border-slate-200 bg-white text-sm">
          <summary className="p-4 font-medium">Daily readings · {view.daily.length} days</summary>
          <div className="max-h-80 overflow-auto" tabIndex={0} role="region" aria-label="Daily readings">
            <table className="w-full text-right text-xs">
              <thead className="sticky top-0 bg-slate-50 text-slate-600">
                <tr>
                  <th className="p-3 text-left">Date</th>
                  <th className="p-3">Actual kWh</th>
                  <th className="p-3">Expected kWh</th>
                </tr>
              </thead>
              <tbody>
                {view.daily.map(day => (
                  <tr key={day.d} className="border-t border-slate-100">
                    <th scope="row" className="p-3 text-left font-medium">{fmtDate(day.d)}</th>
                    <td className="p-3">{num(day.actual, 1)}</td>
                    <td className="p-3">{Number.isFinite(day.expected) ? num(day.expected, 1) : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </section>
  );
}
