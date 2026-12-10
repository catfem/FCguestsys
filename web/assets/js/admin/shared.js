// Presentational helpers shared by admin pages.
import { h } from '../lib/dom.js';
import { getLanguage, t } from '../lib/i18n.js';
import { confirmDialog, icon, portrait } from '../lib/ui.js';

/**
 * Photos added to `person` look more like `name`, someone else on file (409 face_registered):
 * ask whether they really are `person`. Someone the kiosk keeps calling by another name needs
 * exactly such photos of their own. Resolves true to add them anyway.
 */
export function confirmLookAlike(name, person) {
  return confirmDialog({
    title: t('admin.editor.lookAlikeTitle', { name }),
    message: t('admin.editor.lookAlikeText', { name, person }),
    confirmText: t('admin.editor.lookAlikeConfirm'),
  });
}

export const typeTag = (type) => h('span', { class: type === 'guest' ? 'tag tag-quiet' : 'tag' }, t(`admin.type.${type}`));

/** Student / Mentor for members, the visit type for guests. Mentors are filled in 8806 blue. */
export function roleTag(person) {
  const role = person.role ?? (person.person_type === 'guest' ? 'visitor' : 'student');
  const cls = role === 'mentor' ? 'tag tag-fill' : person.person_type === 'guest' ? 'tag tag-quiet' : 'tag';
  return h('span', { class: cls }, t(`team.roles.${role}`));
}

export const subteamLabel = (subteam) => (subteam ? t(`team.subteams.${subteam}`) : null);

/** "Auto" / "Admin" for entries the kiosk did not record itself. */
export function sourceTag(event) {
  if (event.source !== 'auto' && event.source !== 'admin') return null;
  return h('span', { class: 'tag tag-quiet' }, t(`admin.source.${event.source}`));
}

/** Which kiosk camera recorded it ("Front door"), when the kiosk names its cameras. */
export const cameraTag = (event) => (event.camera ? h('span', { class: 'tag tag-quiet' }, event.camera) : null);

export const isExpired = (person) =>
  person.person_type === 'guest' && Boolean(person.valid_until) && new Date(person.valid_until) < new Date();

export function statusTag(person) {
  if (isExpired(person)) return h('span', { class: 'tag tag-danger' }, t('admin.status.expired'));
  if (person.status === 'pending') return h('span', { class: 'tag tag-ink' }, t('admin.status.pending'));
  if (person.status === 'disabled') return h('span', { class: 'tag tag-danger' }, t('admin.status.disabled'));
  return h('span', { class: 'tag tag-accent' }, t('admin.status.active'));
}

export const presence = (inside) =>
  h('span', { class: `presence${inside ? ' inside' : ''}` }, h('span', { class: 'sq' }), t(inside ? 'admin.presence.inside' : 'admin.presence.outside'));

export const sampleUrl = (id) => `/api/admin/samples/${id}/image`;
export const captureUrl = (id) => `/api/admin/captures/${id}/photo`;

/** Name to show for an access-log entry: unregistered faces are logged as "Unregistered #12". */
export function eventName(event) {
  if ((event.reason_code === 'unregistered' || event.reason_code === 'wrong_person') && !event.person_id) {
    const n = /#(\d+)/.exec(event.person_name)?.[1];
    if (n) return t('admin.captures.name', { n });
  }
  return event.person_name;
}

/** The team number the admin shell shows (filled in from /api/kiosk/config at start-up). */
export const teamNumber = () => document.querySelector('[data-config="team_number"]')?.textContent.trim() || '8806';

export const personPortrait = (person, size = 36) =>
  portrait(person.full_name, { size, src: person.photo_sample_id ? sampleUrl(person.photo_sample_id) : null });

export function eventKind(event) {
  if (!event.granted) return { cls: 'refused', label: t('admin.event.refused') };
  return event.direction === 'in'
    ? { cls: 'in', label: t('admin.event.in') }
    : { cls: 'out', label: t('admin.event.out') };
}

/**
 * Why an entry was refused, in the current language. English keeps the stored reason (it
 * includes the exact expiry time); other languages translate the reason code. Rows written
 * before reason codes existed fall back to the stored text.
 */
export function eventReason(event) {
  if (event.granted && !event.reason_code) return null;
  if (getLanguage() !== 'en' && event.reason_code) return t(`reason.${event.reason_code}`);
  return event.reason;
}

export const marker = (cls) => h('span', { class: `marker ${cls}`, 'aria-hidden': 'true' });

export function sectionHead(title, ...meta) {
  return h('div', { class: 'section-head' }, h('h2', {}, title), ...meta);
}

export const emptyLine = (text) => h('p', { class: 'empty-line' }, text);

export const loadingState = () =>
  h('div', { class: 'state', role: 'status' }, h('span', { class: 'spinner' }), h('span', {}, t('common.loading')));

export function errorState(err, message, retry) {
  return h('div', { class: 'state state-error', role: 'alert' },
    h('h3', {}, t(err.offline ? 'admin.errorOffline' : 'admin.errorPage')),
    h('p', {}, message),
    retry && h('button', { class: 'btn btn-sm', type: 'button', onclick: retry }, icon('refresh'), t('common.tryAgain')));
}

export function debounce(fn, wait = 250) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}

/** Text tabs with optional counts. `options` are [value, messageKey]. */
export function filterTabs(labelKey, options, selected, onSelect) {
  const group = h('div', { class: 'tabs', role: 'group', 'aria-label': t(labelKey) });
  const render = (value, counts = {}) => {
    group.replaceChildren(...options.map(([key, messageKey]) => h('button', {
      type: 'button',
      'aria-pressed': String(key === value),
      onclick: () => onSelect(key),
    }, t(messageKey), counts[key] !== undefined && h('span', { class: 'count' }, String(counts[key])))));
  };
  render(selected);
  return { el: group, render };
}

export function downloadText(filename, text, type = 'text/csv') {
  downloadBlob(filename, new Blob([text], { type: `${type};charset=utf-8` }));
}

/** Save a Blob as a file. (The Android app catches these links and saves to Downloads.) */
export function downloadBlob(filename, blob) {
  const url = URL.createObjectURL(blob);
  const link = h('a', { href: url, download: filename });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/**
 * CSV with a UTF-8 byte-order mark: without it, Excel opens the file as Big5/ANSI and Chinese
 * names come out garbled. Cells that could break the format or run as formulas are quoted.
 */
export function toCsv(rows) {
  const cell = (value) => {
    const text = value === null || value === undefined ? '' : String(value);
    const safe = /^[=+\-@\t\r]/.test(text) ? `'${text}` : text;
    return /[",\n\r]/.test(safe) || safe !== text ? `"${safe.replaceAll('"', '""')}"` : safe;
  };
  return `﻿${rows.map((row) => row.map(cell).join(',')).join('\r\n')}`;
}

/**
 * Show a temporary password once, with a copy button. A student's new login also shows its
 * username, which the student does not know yet.
 */
export function passwordDialog(name, password, username = null) {
  return new Promise((resolve) => {
    const copyButton = (text) => {
      const button = h('button', { class: 'btn btn-sm', type: 'button' }, t('admin.accounts.copy'));
      button.addEventListener('click', async () => {
        try {
          await navigator.clipboard.writeText(text);
          button.textContent = t('admin.accounts.copied');
        } catch { /* clipboard blocked: it is on screen to type */ }
      });
      return button;
    };
    const dialog = h('dialog', { class: 'dialog dialog-form', 'aria-labelledby': 'temp-title' },
      h('div', { class: 'dialog-body' },
        h('h3', { id: 'temp-title' }, t('admin.accounts.tempTitle', { name })),
        h('p', { class: 'muted' }, t(username ? 'admin.studentLogin.tempText' : 'admin.accounts.tempText')),
        username && h('span', { class: 'field-label' }, t('admin.accounts.username')),
        username && h('div', { class: 'temp-password' }, h('code', {}, username), copyButton(username)),
        username && h('span', { class: 'field-label' }, t('admin.studentLogin.password')),
        h('div', { class: 'temp-password' }, h('code', {}, password), copyButton(password))),
      h('div', { class: 'dialog-actions' },
        h('button', { class: 'btn btn-primary', type: 'button', onclick: () => dialog.close() }, t('admin.accounts.done'))));
    dialog.addEventListener('close', () => { dialog.remove(); resolve(); });
    document.body.append(dialog);
    dialog.showModal();
  });
}
