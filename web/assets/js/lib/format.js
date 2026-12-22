// Formatting helpers in the current interface language. The API sends UTC ISO strings; everything
// shown is in the workshop's time zone (FC_TIMEZONE), as in the apps, wherever the viewer is.
import { intlLocale, t } from './i18n.js';

let zone; // the workshop's time zone; the browser's until the server's settings arrive

/** The pages call this with the server's settings (`timezone` in /api/kiosk/config). */
export function setTimeZone(name) {
  try {
    new Intl.DateTimeFormat('en', { timeZone: name }); // throws on a name this browser doesn't know
    zone = name || undefined;
  } catch { /* keep the browser's */ }
}

const cache = new Map();
/** Intl formatter for the current locale and zone, created once per (kind, locale, zone, options). */
function formatter(kind, options) {
  const locale = intlLocale();
  const key = `${kind}|${locale}|${zone}|${JSON.stringify(options)}`;
  if (!cache.has(key)) {
    cache.set(key, kind === 'relative'
      ? new Intl.RelativeTimeFormat(locale, options)
      : new Intl.DateTimeFormat(locale, { timeZone: zone, ...options }));
  }
  return cache.get(key);
}

const PARTS = {
  year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  calendar: 'gregory', numberingSystem: 'latn',
};
/** The workshop's wall clock at a moment: {year, month, day, hour, minute} as numbers. */
export function wallClock(value = new Date()) {
  const parts = {};
  for (const { type, value: text } of formatter('date', PARTS).formatToParts(toDate(value))) {
    if (type !== 'literal') parts[type] = Number(text);
  }
  return parts;
}
const pad = (n) => String(n).padStart(2, '0');

/** "2026-12-22": the workshop's date at a moment (today by default), for comparing and file names. */
export function isoDate(value = new Date()) {
  const { year, month, day } = wallClock(value);
  return `${year}-${pad(month)}-${pad(day)}`;
}

const TIME = { hour: '2-digit', minute: '2-digit' };
const DAY = { weekday: 'short', day: 'numeric', month: 'short' };
const LONG_DAY = { weekday: 'long', day: 'numeric', month: 'long' };

const toDate = (value) => (value instanceof Date ? value : new Date(value));
export const isSameDay = (a, b = new Date()) => isoDate(a) === isoDate(b);

export const formatTime = (value) => (value ? formatter('date', TIME).format(toDate(value)) : '—');
export const formatLongDay = (value = new Date()) => formatter('date', LONG_DAY).format(toDate(value));

/** A calendar date like "1 Sept 2026" / "2026年9月1日". "YYYY-MM-DD" strings are days, in no zone. */
export function formatDate(value) {
  if (!value) return '—';
  const options = { year: 'numeric', month: 'short', day: 'numeric' };
  if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return formatter('date', { ...options, timeZone: 'UTC' }).format(new Date(`${value}T12:00:00Z`));
  }
  return formatter('date', options).format(toDate(value));
}

/** "09:41" today, "Tue 2 Dec, 09:41" otherwise. */
export function formatWhen(value) {
  if (!value) return '—';
  const date = toDate(value);
  if (isSameDay(date)) return formatTime(date);
  return `${formatter('date', DAY).format(date)} ${formatTime(date)}`;
}

/** "Today, 09:41" / "Yesterday, 18:02" / "Tue 2 Dec 09:41" — for logs. */
export function formatStamp(value) {
  if (!value) return '—';
  const date = toDate(value);
  const time = formatTime(date);
  if (isSameDay(date)) return t('time.today', { time });
  if (isSameDay(date, new Date(Date.now() - 86400000))) return t('time.yesterday', { time });
  return `${formatter('date', DAY).format(date)} ${time}`;
}

export function timeAgo(value) {
  if (!value) return t('time.never');
  const seconds = Math.round((toDate(value) - Date.now()) / 1000);
  for (const [unit, size] of [['day', 86400], ['hour', 3600], ['minute', 60]]) {
    if (Math.abs(seconds) >= size) {
      return formatter('relative', { numeric: 'auto' }).format(Math.round(seconds / size), unit);
    }
  }
  return t('time.justNow');
}

export function greeting(date = new Date()) {
  const { hour } = wallClock(date);
  if (hour >= 5 && hour < 12) return t('greeting.morning');
  if (hour >= 12 && hour < 18) return t('greeting.afternoon');
  return t('greeting.evening');
}

/** Latin names give initials ("PR"); CJK names give their first character (林怡君 → 林). */
export function initials(name = '') {
  const trimmed = name.trim();
  if (/^[㐀-鿿豈-﫿]/.test(trimmed)) return trimmed[0];
  const parts = trimmed.split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? '') + (parts.length > 1 ? parts.at(-1)[0] : '')).toUpperCase() || '?';
}

/** Given name for a friendly greeting; CJK names are used whole (林怡君 stays 林怡君). */
export function firstName(name = '') {
  const trimmed = name.trim();
  if (/[㐀-鿿]/.test(trimmed)) return trimmed;
  return trimmed.split(/\s+/)[0] ?? trimmed;
}

/** 9300 → "2 h 35 min" / "2 小時 35 分"; under an hour → "35 min"; whole hours → "3 h". */
export function formatDuration(seconds) {
  const minutes = Math.floor((seconds ?? 0) / 60);
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (h && m) return t('duration.hm', { h, m });
  if (h) return t('duration.h', { h });
  return t('duration.m', { m });
}

/** Season totals read better rounded: 186.4 h → "186 h". */
export const formatHours = (seconds) => t('duration.h', { h: Math.round((seconds ?? 0) / 3600) });

export const percent = (value) => (value === null || value === undefined ? '—' : `${Math.round(value * 100)}%`);

// <input type="datetime-local"> speaks a wall clock without a zone: the workshop's here.
export function toLocalInputValue(value) {
  if (!value) return '';
  const { hour, minute } = wallClock(value);
  return `${isoDate(value)}T${pad(hour)}:${pad(minute)}`;
}
export function fromLocalInputValue(value) {
  if (!value) return null;
  // Read the wall clock as if it were UTC, then take off the zone's offset (looked up twice: the
  // first guess can fall on the other side of a daylight-saving change).
  const wanted = Date.parse(`${value.slice(0, 16)}Z`);
  let moment = wanted;
  for (let i = 0; i < 2; i += 1) {
    const { year, month, day, hour, minute } = wallClock(new Date(moment));
    moment += wanted - Date.UTC(year, month - 1, day, hour, minute);
  }
  return new Date(moment).toISOString();
}

/** "GMT+8" for the workshop's zone now. */
export function zoneOffset() {
  const part = formatter('date', { timeZoneName: 'shortOffset' }).formatToParts(new Date())
    .find((p) => p.type === 'timeZoneName');
  return part?.value ?? '';
}
