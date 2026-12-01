// Formatting helpers in the current interface language. The API sends UTC ISO strings; everything
// shown is in local time.
import { intlLocale, t } from './i18n.js';

const cache = new Map();
/** Intl formatter for the current locale, created once per (kind, locale). */
function formatter(kind, options) {
  const locale = intlLocale();
  const key = `${kind}|${locale}|${JSON.stringify(options)}`;
  if (!cache.has(key)) {
    const Ctor = kind === 'relative' ? Intl.RelativeTimeFormat : Intl.DateTimeFormat;
    cache.set(key, new Ctor(locale, options));
  }
  return cache.get(key);
}

const TIME = { hour: '2-digit', minute: '2-digit' };
const DAY = { weekday: 'short', day: 'numeric', month: 'short' };
const LONG_DAY = { weekday: 'long', day: 'numeric', month: 'long' };

const toDate = (value) => (value instanceof Date ? value : new Date(value));
const isSameDay = (a, b) => a.toDateString() === b.toDateString();

export const formatTime = (value) => (value ? formatter('date', TIME).format(toDate(value)) : '—');
export const formatLongDay = (value = new Date()) => formatter('date', LONG_DAY).format(toDate(value));

/** "09:41" today, "Tue 2 Dec, 09:41" otherwise. */
export function formatWhen(value) {
  if (!value) return '—';
  const date = toDate(value);
  if (isSameDay(date, new Date())) return formatTime(date);
  return `${formatter('date', DAY).format(date)} ${formatTime(date)}`;
}

/** "Today, 09:41" / "Yesterday, 18:02" / "Tue 2 Dec 09:41" — for logs. */
export function formatStamp(value) {
  if (!value) return '—';
  const date = toDate(value);
  const time = formatTime(date);
  if (isSameDay(date, new Date())) return t('time.today', { time });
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
  const hour = date.getHours();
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

export const percent = (value) => (value === null || value === undefined ? '—' : `${Math.round(value * 100)}%`);

// <input type="datetime-local"> speaks local time without a zone.
export function toLocalInputValue(iso) {
  if (!iso) return '';
  const d = toDate(iso);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
export const fromLocalInputValue = (value) => (value ? new Date(value).toISOString() : null);
