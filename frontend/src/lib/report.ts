import type { AnalyzeResponse, TariffPreset } from '../api/types';
import { parseNaive } from './format';

export const REPORT_RANGES = ['1W', '1M', '3M', 'All'] as const;
export type ReportRange = (typeof REPORT_RANGES)[number];
const DAYS: Record<ReportRange, number> = { '1W': 7, '1M': 30, '3M': 91, All: Infinity };
const DAY = 86_400_000;

/** Ranges end at the final available reading, not at today's date. */
export function reportRange(analysis: AnalyzeResponse, range: ReportRange) {
  const start = parseNaive(analysis.series.start);
  const step = analysis.series.step_minutes * 60_000;
  const seriesEnd = start + analysis.series.actual.length * step;
  const dailyEnd = Math.max(0, ...analysis.daily.map((d) => parseNaive(d.d) + DAY).filter(Number.isFinite));
  const end = analysis.series.actual.length && Number.isFinite(seriesEnd) ? seriesEnd : dailyEnd;
  return { start: range === 'All' ? -Infinity : end - DAYS[range] * DAY, end, seriesStart: start, step };
}

/** Classify hourly grid kWh using plant-local hours and the returned tariff only. */
export function consumptionByZone(
  points: [number, number][],
  tariff: TariffPreset | null,
): { name: string; value: number }[] | null {
  if (!tariff?.tod.length || !points.length) return null;
  const totals = new Map<string, number>();
  for (const [timestamp, value] of points) {
    const hour = new Date(timestamp).getUTCHours();
    const window = tariff.tod.find((w) => w.start_hour <= w.end_hour
      ? hour >= w.start_hour && hour < w.end_hour
      : hour >= w.start_hour || hour < w.end_hour);
    // An incomplete tariff cannot support an honest whole-period share chart.
    if (!window) return null;
    const name = window.zone === 'solar' ? 'Solar window' : window.zone === 'peak' ? 'Peak' : window.zone === 'night' ? 'Night' : 'Normal';
    totals.set(name, (totals.get(name) ?? 0) + value);
  }
  return [...totals].map(([name, value]) => ({ name, value }));
}
