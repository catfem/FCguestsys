// Presentational helpers shared by admin pages.
import { h } from '../lib/dom.js';
import { icon, portrait } from '../lib/ui.js';

export const TYPE_LABEL = { user: 'User', guest: 'Guest' };

export const typeTag = (type) => h('span', { class: type === 'guest' ? 'tag tag-quiet' : 'tag' }, TYPE_LABEL[type] ?? type);

export const isExpired = (person) =>
  person.person_type === 'guest' && Boolean(person.valid_until) && new Date(person.valid_until) < new Date();

export function statusTag(person) {
  if (isExpired(person)) return h('span', { class: 'tag tag-danger' }, 'Pass expired');
  if (person.status === 'pending') return h('span', { class: 'tag tag-ink' }, 'Pending');
  if (person.status === 'disabled') return h('span', { class: 'tag tag-danger' }, 'Disabled');
  return h('span', { class: 'tag tag-accent' }, 'Active');
}

export const presence = (inside) =>
  h('span', { class: `presence${inside ? ' inside' : ''}` }, h('span', { class: 'sq' }), inside ? 'Inside' : 'Outside');

export const sampleUrl = (id) => `/api/admin/samples/${id}/image`;

export const personPortrait = (person, size = 36) =>
  portrait(person.full_name, { size, src: person.photo_sample_id ? sampleUrl(person.photo_sample_id) : null });

export function eventKind(event) {
  if (!event.granted) return { cls: 'refused', label: 'Refused' };
  return event.direction === 'in' ? { cls: 'in', label: 'Entry' } : { cls: 'out', label: 'Exit' };
}

export const marker = (cls) => h('span', { class: `marker ${cls}`, 'aria-hidden': 'true' });

export function sectionHead(title, ...meta) {
  return h('div', { class: 'section-head' }, h('h2', {}, title), ...meta);
}

export const emptyLine = (text) => h('p', { class: 'empty-line' }, text);

export const loadingState = () => h('div', { class: 'state', role: 'status' }, h('span', { class: 'spinner' }), h('span', {}, 'Loading'));

export function errorState(err, retry) {
  return h('div', { class: 'state state-error', role: 'alert' },
    h('h3', {}, err.offline ? 'The server is not answering.' : 'This page could not load.'),
    h('p', {}, err.message),
    retry && h('button', { class: 'btn btn-sm', type: 'button', onclick: retry }, icon('refresh'), 'Try again'));
}

export function debounce(fn, wait = 250) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}

/** Text tabs with optional counts. `onSelect(value)` fires on click. */
export function filterTabs(label, options, selected, onSelect) {
  const group = h('div', { class: 'tabs', role: 'group', 'aria-label': label });
  const render = (value, counts = {}) => {
    group.replaceChildren(...options.map(([key, text]) => h('button', {
      type: 'button',
      'aria-pressed': String(key === value),
      onclick: () => onSelect(key),
    }, text, counts[key] !== undefined && h('span', { class: 'count' }, String(counts[key])))));
  };
  render(selected);
  return { el: group, render };
}

export function downloadText(filename, text, type = 'text/csv') {
  const url = URL.createObjectURL(new Blob([text], { type: `${type};charset=utf-8` }));
  const link = h('a', { href: url, download: filename });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function toCsv(rows) {
  const cell = (value) => {
    const text = value === null || value === undefined ? '' : String(value);
    // Quote everything that could break a cell, and neutralise spreadsheet formulas.
    const safe = /^[=+\-@\t\r]/.test(text) ? `'${text}` : text;
    return /[",\n\r]/.test(safe) || safe !== text ? `"${safe.replaceAll('"', '""')}"` : safe;
  };
  return rows.map((row) => row.map(cell).join(',')).join('\r\n');
}
