// Small DOM + formatting helpers shared by the kiosk and the admin panel.
import { icon } from './icons.js';

export const $ = (selector, root = document) => root.querySelector(selector);
export const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

/**
 * Create an element. Children may be nodes, strings (inserted as text — never HTML) or falsy.
 *   h('button', { class: 'btn', onclick: fn }, 'Save')
 */
export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs ?? {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith('on') && typeof value === 'function') el.addEventListener(key.slice(2), value);
    else if (key === 'class') el.className = value;
    else if (key === 'dataset') Object.assign(el.dataset, value);
    else if (key in el && typeof value !== 'string') el[key] = value;
    else el.setAttribute(key, value === true ? '' : value);
  }
  el.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

/* ------------------------------------------------------------- formatting */
const timeFmt = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' });
const dateTimeFmt = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
const relFmt = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' });

export const formatTime = (value) => (value ? timeFmt.format(new Date(value)) : '—');
export const formatDateTime = (value) => (value ? dateTimeFmt.format(new Date(value)) : '—');

export function timeAgo(value) {
  if (!value) return 'never';
  const seconds = Math.round((new Date(value) - Date.now()) / 1000);
  const units = [['day', 86400], ['hour', 3600], ['minute', 60]];
  for (const [unit, size] of units) {
    if (Math.abs(seconds) >= size) return relFmt.format(Math.round(seconds / size), unit);
  }
  return 'just now';
}

// <input type="datetime-local"> works in local time; the API speaks UTC ISO strings.
export function toLocalInputValue(iso) {
  if (!iso) return '';
  const date = new Date(iso);
  const pad = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
export const fromLocalInputValue = (value) => (value ? new Date(value).toISOString() : null);

export function greeting(date = new Date()) {
  const hour = date.getHours();
  if (hour < 12) return 'Good morning';
  if (hour < 18) return 'Good afternoon';
  return 'Good evening';
}

/* ----------------------------------------------------------------- avatar */
export function initials(name = '') {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? '') + (parts.length > 1 ? parts.at(-1)[0] : '')).toUpperCase() || '?';
}

const AVATAR_COLORS = ['#4f46e5', '#0891b2', '#059669', '#d97706', '#db2777', '#7c3aed', '#2563eb', '#dc2626'];

export function avatar(name, { size = 40, src = null } = {}) {
  let hash = 0;
  for (const ch of name) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  const el = h('div', { class: 'avatar' });
  el.style.setProperty('--size', `${size}px`);
  el.style.setProperty('--avatar-bg', AVATAR_COLORS[hash % AVATAR_COLORS.length]);
  if (src) {
    const img = h('img', { src, alt: '', loading: 'lazy' });
    img.addEventListener('error', () => img.replaceWith(initials(name)));
    el.append(img);
  } else {
    el.textContent = initials(name);
  }
  return el;
}

/* ------------------------------------------------------------------ toast */
let toastRegion;
export function toast(message, type = 'info', timeout = 4000) {
  toastRegion ??= document.body.appendChild(h('div', { class: 'toast-region', role: 'status', 'aria-live': 'polite' }));
  const iconName = { success: 'checkCircle', error: 'xCircle', info: 'info' }[type] ?? 'info';
  const el = h('div', { class: `toast toast-${type}` }, icon(iconName), h('div', {}, message));
  toastRegion.append(el);
  setTimeout(() => {
    el.classList.add('leaving');
    el.addEventListener('animationend', () => el.remove(), { once: true });
  }, timeout);
}

/* ---------------------------------------------------------------- dialogs */
export function confirmDialog({ title, message, confirmText = 'Confirm', danger = false }) {
  return new Promise((resolve) => {
    const confirmBtn = h('button', { class: `btn ${danger ? 'btn-danger' : 'btn-primary'}`, value: 'ok' }, confirmText);
    const dialog = h('dialog', { class: 'dialog' },
      h('form', { method: 'dialog' },
        h('div', { class: 'dialog-body' }, h('h3', {}, title), h('p', { class: 'muted' }, message)),
        h('div', { class: 'dialog-actions' }, h('button', { class: 'btn', value: 'cancel' }, 'Cancel'), confirmBtn),
      ),
    );
    dialog.addEventListener('close', () => {
      resolve(dialog.returnValue === 'ok');
      dialog.remove();
    });
    document.body.append(dialog);
    dialog.showModal();
    confirmBtn.focus();
  });
}

/** Disable a button and show a spinner while `task` runs. */
export async function withBusy(button, task) {
  const original = [...button.childNodes];
  button.disabled = true;
  button.replaceChildren(h('span', { class: 'spinner' }), ...original.filter((n) => n.nodeType === Node.TEXT_NODE));
  try {
    return await task();
  } finally {
    button.disabled = false;
    button.replaceChildren(...original);
  }
}

export function startClock(timeEl, dateEl) {
  const dateFmt = new Intl.DateTimeFormat(undefined, { weekday: 'long', month: 'long', day: 'numeric' });
  const tick = () => {
    const now = new Date();
    timeEl.textContent = timeFmt.format(now);
    if (dateEl) dateEl.textContent = dateFmt.format(now);
  };
  tick();
  return setInterval(tick, 1000);
}
