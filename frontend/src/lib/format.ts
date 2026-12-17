const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MINUS = '\u2212';

const fmtCache = new Map<number, Intl.NumberFormat>();
function fixed(digits: number): Intl.NumberFormat {
  let f = fmtCache.get(digits);
  if (!f) {
    f = new Intl.NumberFormat('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
    fmtCache.set(digits, f);
  }
  return f;
}

function safe(n: number | null | undefined): n is number {
  return typeof n === 'number' && Number.isFinite(n);
}

/** Indian digit grouping, e.g. 1,24,500. */
export function num(n: number | null | undefined, digits = 0): string {
  if (!safe(n)) return '\u2013';
  const rounded = Number(n.toFixed(digits));
  const body = fixed(digits).format(Math.abs(rounded));
  return rounded < 0 ? `${MINUS}${body}` : body;
}

/** Rupees in Indian style, e.g. ₹1,24,500. */
export function inr(n: number | null | undefined): string {
  if (!safe(n)) return '\u2013';
  const r = Math.round(n);
  return `${r < 0 ? MINUS : ''}\u20B9${fixed(0).format(Math.abs(r))}`;
}

/** Compact rupees for big KPI display: ₹4.12 L, ₹1.20 Cr, else full grouping. */
export function inrCompact(n: number | null | undefined): string {
  if (!safe(n)) return '–';
  const abs = Math.abs(n);
  const sign = n < 0 ? MINUS : '';
  if (abs >= 1e7) return `${sign}₹${fixed(2).format(abs / 1e7)} Cr`;
  if (abs >= 1e5) return `${sign}₹${fixed(2).format(abs / 1e5)} L`;
  return inr(n);
}

export function signedNum(n: number | null | undefined, digits = 0): string {
  if (!safe(n)) return '\u2013';
  const rounded = Number(n.toFixed(digits));
  if (rounded === 0) return fixed(digits).format(0);
  return `${rounded > 0 ? '+' : MINUS}${fixed(digits).format(Math.abs(rounded))}`;
}

export function signedInr(n: number | null | undefined): string {
  if (!safe(n)) return '\u2013';
  const r = Math.round(n);
  if (r === 0) return '\u20B90';
  return `${r > 0 ? '+' : MINUS}\u20B9${fixed(0).format(Math.abs(r))}`;
}

export function pct(n: number | null | undefined, digits = 1): string {
  if (!safe(n)) return '\u2013';
  return `${num(n, digits)}%`;
}

/**
 * Timestamps are naive plant-local ISO strings. They are parsed as if they were UTC and
 * always formatted with UTC getters, so the wall-clock digits shown equal the digits given.
 */
export function parseNaive(iso: string): number {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?/.exec(iso);
  if (!m) return NaN;
  return Date.UTC(+m[1], +m[2] - 1, +m[3], +(m[4] ?? 0), +(m[5] ?? 0), +(m[6] ?? 0));
}

function asMs(t: string | number): number {
  return typeof t === 'number' ? t : parseNaive(t);
}

const p2 = (n: number) => String(n).padStart(2, '0');

export function fmtDate(t: string | number, withYear = true): string {
  const d = new Date(asMs(t));
  if (Number.isNaN(d.getTime())) return String(t);
  const base = `${p2(d.getUTCDate())} ${MONTHS[d.getUTCMonth()]}`;
  return withYear ? `${base} ${d.getUTCFullYear()}` : base;
}

export function fmtTime(t: string | number): string {
  const d = new Date(asMs(t));
  if (Number.isNaN(d.getTime())) return String(t);
  return `${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}`;
}

export function fmtDateTime(t: string | number, withYear = false): string {
  return `${fmtDate(t, withYear)}, ${fmtTime(t)}`;
}

export function fmtWeekday(t: string | number): string {
  const d = new Date(asMs(t));
  if (Number.isNaN(d.getTime())) return '';
  return WEEKDAYS[d.getUTCDay()];
}

/** "05 Mar 2018, 22:00 to 06 Mar, 04:00" or "05 Mar 2018, 14:00 to 18:00" when the same day. */
export function fmtRange(start: string, end: string): string {
  const a = new Date(parseNaive(start));
  const b = new Date(parseNaive(end));
  const sameDay =
    a.getUTCFullYear() === b.getUTCFullYear() &&
    a.getUTCMonth() === b.getUTCMonth() &&
    a.getUTCDate() === b.getUTCDate();
  return sameDay
    ? `${fmtDate(start)}, ${fmtTime(start)} to ${fmtTime(end)}`
    : `${fmtDate(start)}, ${fmtTime(start)} to ${fmtDate(end, false)}, ${fmtTime(end)}`;
}

export function fmtHours(h: number): string {
  if (!Number.isFinite(h)) return '\u2013';
  return `${Number.isInteger(h) ? h : num(h, h < 10 ? 2 : 1)} h`;
}

/** 0..24 hour-of-day as "12 AM", "10 AM", "4 PM". */
export function fmtHour12(hour: number): string {
  const h = ((hour % 24) + 24) % 24;
  const suffix = h < 12 ? 'AM' : 'PM';
  const v = h % 12 === 0 ? 12 : h % 12;
  return `${v} ${suffix}`;
}

export function fmtHourSpan(start: number, end: number): string {
  return `${p2(start % 24)}:00\u2013${end === 24 ? '24' : p2(end % 24)}:00`;
}
