// Formatting helpers. The API sends UTC ISO strings; everything shown is in local time.

const timeFmt = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' });
const dayFmt = new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short' });
const longDayFmt = new Intl.DateTimeFormat(undefined, { weekday: 'long', day: 'numeric', month: 'long' });
const relFmt = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' });

const toDate = (value) => (value instanceof Date ? value : new Date(value));

const isSameDay = (a, b) => a.toDateString() === b.toDateString();

export const formatTime = (value) => (value ? timeFmt.format(toDate(value)) : '—');
export const formatLongDay = (value = new Date()) => longDayFmt.format(toDate(value));

/** "09:41" today, "Tue 2 Dec, 09:41" otherwise. */
export function formatWhen(value) {
  if (!value) return '—';
  const date = toDate(value);
  return isSameDay(date, new Date()) ? timeFmt.format(date) : `${dayFmt.format(date)}, ${timeFmt.format(date)}`;
}

/** "Today, 09:41" / "Yesterday, 18:02" / "Tue 2 Dec, 09:41" — for logs. */
export function formatStamp(value) {
  if (!value) return '—';
  const date = toDate(value);
  const yesterday = new Date(Date.now() - 86400000);
  if (isSameDay(date, new Date())) return `Today, ${timeFmt.format(date)}`;
  if (isSameDay(date, yesterday)) return `Yesterday, ${timeFmt.format(date)}`;
  return `${dayFmt.format(date)}, ${timeFmt.format(date)}`;
}

export function timeAgo(value) {
  if (!value) return 'never';
  const seconds = Math.round((toDate(value) - Date.now()) / 1000);
  for (const [unit, size] of [['day', 86400], ['hour', 3600], ['minute', 60]]) {
    if (Math.abs(seconds) >= size) return relFmt.format(Math.round(seconds / size), unit);
  }
  return 'just now';
}

export function greeting(date = new Date()) {
  const hour = date.getHours();
  if (hour < 5) return 'Good evening';
  if (hour < 12) return 'Good morning';
  if (hour < 18) return 'Good afternoon';
  return 'Good evening';
}

export function initials(name = '') {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? '') + (parts.length > 1 ? parts.at(-1)[0] : '')).toUpperCase() || '?';
}

export const firstName = (name = '') => name.trim().split(/\s+/)[0] ?? name;

export const plural = (count, one, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;

export const percent = (value) => (value === null || value === undefined ? '—' : `${Math.round(value * 100)}%`);

// <input type="datetime-local"> speaks local time without a zone.
export function toLocalInputValue(iso) {
  if (!iso) return '';
  const d = toDate(iso);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
export const fromLocalInputValue = (value) => (value ? new Date(value).toISOString() : null);
