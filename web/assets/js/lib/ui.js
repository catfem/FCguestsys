// Shared UI pieces: icons, toasts, confirmation dialog, busy buttons, portraits.
import { h } from './dom.js';
import { initials } from './format.js';
import { t } from './i18n.js';

/* ------------------------------------------------------------------- icons */
// A deliberately small set of square-capped line icons. Static markup only.
const ICONS = {
  arrowLeft: 'M20 12H4M10 6l-6 6 6 6',
  arrowRight: 'M4 12h16M14 6l6 6-6 6',
  x: 'M6 6l12 12M18 6L6 18',
  check: 'M5 12.5l4.5 4.5L19 7',
  plus: 'M12 5v14M5 12h14',
  camera: 'M3 7h4l2-3h6l2 3h4v13H3zM12 16.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z',
  upload: 'M12 16V4M7 9l5-5 5 5M4 20h16',
  download: 'M12 4v12M7 11l5 5 5-5M4 20h16',
  search: 'M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM20 20l-4.8-4.8',
  menu: 'M4 7h16M4 12h16M4 17h16',
  refresh: 'M20 12a8 8 0 1 1-2.3-5.6M20 4v5h-5',
  external: 'M14 4h6v6M20 4l-9 9M18 14v6H4V6h6',
  signOut: 'M15 4h5v16h-5M10 8l-4 4 4 4M6 12h10',
};

export function icon(name, className = '') {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('class', `icon ${className}`.trim());
  svg.setAttribute('aria-hidden', 'true');
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  path.setAttribute('d', ICONS[name] ?? '');
  svg.append(path);
  return svg;
}

/** Replace `<i data-icon="name">` placeholders in static HTML. */
export function hydrateIcons(root = document) {
  root.querySelectorAll('i[data-icon]').forEach((el) => el.replaceWith(icon(el.dataset.icon, el.className)));
}

/* ------------------------------------------------------------------- toast */
let region;
export function toast(message, type = 'info', timeout = 4500) {
  region ??= document.body.appendChild(h('div', { class: 'toast-region', role: 'status', 'aria-live': 'polite' }));
  const el = h('div', { class: `toast toast-${type}` }, h('span', { class: 'sq' }), h('div', {}, message));
  region.append(el);
  setTimeout(() => {
    el.classList.add('leaving');
    el.addEventListener('animationend', () => el.remove(), { once: true });
  }, timeout);
}

/* ------------------------------------------------------------------ dialog */
/** Resolves true when confirmed. Escape or Cancel resolve false. */
export function confirmDialog({ title, message, confirmText = 'Confirm', danger = false }) {
  return new Promise((resolve) => {
    const confirm = h('button', { class: `btn ${danger ? 'btn-danger' : 'btn-primary'}`, value: 'ok' }, confirmText);
    const dialog = h('dialog', { class: 'dialog', 'aria-labelledby': 'dialog-title' },
      h('form', { method: 'dialog' },
        h('div', { class: 'dialog-body' }, h('h3', { id: 'dialog-title' }, title), h('p', { class: 'muted' }, message)),
        h('div', { class: 'dialog-actions' }, h('button', { class: 'btn btn-quiet', value: 'cancel' }, t('common.cancel')), confirm),
      ),
    );
    dialog.addEventListener('close', () => {
      resolve(dialog.returnValue === 'ok');
      dialog.remove();
    });
    document.body.append(dialog);
    dialog.showModal();
    confirm.focus();
  });
}

/** Disable `button` and show a spinner while `task` runs. Returns the task's result. */
export async function withBusy(button, task) {
  if (button.disabled) return undefined;
  const label = [...button.childNodes];
  const width = button.offsetWidth;
  button.disabled = true;
  button.setAttribute('aria-busy', 'true');
  button.style.minWidth = `${width}px`;
  button.replaceChildren(h('span', { class: 'spinner', 'aria-hidden': 'true' }));
  try {
    return await task();
  } finally {
    button.disabled = false;
    button.removeAttribute('aria-busy');
    button.style.minWidth = '';
    button.replaceChildren(...label);
  }
}

/* ---------------------------------------------------------------- portrait */
export function portrait(name, { size = 40, src = null } = {}) {
  const el = h('div', { class: 'portrait', style: { '--size': `${size}px` }, 'aria-hidden': 'true' });
  if (src) {
    const img = h('img', { src, alt: '', loading: 'lazy', decoding: 'async' });
    img.addEventListener('error', () => img.replaceWith(initials(name)), { once: true });
    el.append(img);
  } else {
    el.textContent = initials(name);
  }
  return el;
}

/** Keep a clock element current. Returns a stop function. */
export function startClock(onTick) {
  onTick(new Date());
  // Align ticks to the start of each second so the minute flips on time.
  let timer;
  const schedule = () => {
    timer = setTimeout(() => { onTick(new Date()); schedule(); }, 1000 - (Date.now() % 1000));
  };
  schedule();
  return () => clearTimeout(timer);
}
