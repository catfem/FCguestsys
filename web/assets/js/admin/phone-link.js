// Linking phones with a QR code.
//
//  * Your own phone: the app scans the code and is signed in as you, with no address or
//    password to type (sidebar, "Link my phone").
//  * A student's phone: the app scans the code and opens in student mode for that student, with
//    no account at all (the student's page, "Phones").
//
// The server makes a one-time code that lasts ten minutes. This shows it as a QR code and asks
// every two seconds whether a phone used it.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatStamp, timeAgo } from '../lib/format.js';
import { errorText, t } from '../lib/i18n.js';
import { qrSvg } from '../lib/qr.js';
import { confirmDialog, icon, toast, withBusy } from '../lib/ui.js';

const POLL_MS = 2000;

const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;

/**
 * The QR code dialog. `newCode` asks the server for a code; `linkedText(device)` says what
 * happened once a phone used it; `onLinked` runs then.
 */
function qrDialog({ title, steps, warning, newCode, linkedText, onLinked = () => {} }) {
  const frame = h('div', { class: 'qr-frame' });
  const countdown = h('p', { class: 'qr-countdown', 'aria-live': 'off' });
  const server = h('p', { class: 'qr-server small muted' });
  const result = h('p', { class: 'qr-result', role: 'status', hidden: true });
  const again = h('button', { class: 'btn', type: 'button', hidden: true }, icon('refresh'), t('admin.phones.newCode'));
  const done = h('button', { class: 'btn btn-primary', type: 'button' }, t('admin.phones.close'));
  const dialog = h('dialog', { class: 'dialog dialog-qr', 'aria-labelledby': 'qr-title' },
    h('div', { class: 'dialog-body' },
      h('h3', { id: 'qr-title' }, title),
      h('ol', { class: 'qr-steps' }, steps.map((step) => h('li', {}, step))),
      frame,
      h('div', { class: 'qr-meta' }, countdown, server),
      result,
      warning && h('p', { class: 'field-hint' }, warning)),
    h('div', { class: 'dialog-actions' }, again, done));

  let code = null;
  let deadline = 0;
  let poller = null;
  let ticker = null;
  let open = true;

  const stop = () => {
    clearTimeout(poller);
    clearInterval(ticker);
    poller = null;
    ticker = null;
  };

  /** The code can no longer be scanned: fade it, say why, offer a new one. */
  function finish(kind, text, offerNew) {
    stop();
    frame.classList.add('spent');
    countdown.textContent = '';
    result.className = `qr-result qr-${kind}`;
    result.replaceChildren(kind === 'success' ? icon('check') : '', h('span', {}, text));
    result.hidden = false;
    again.hidden = !offerNew;
    if (offerNew) again.focus();
    else done.focus();
  }

  function tick() {
    const left = Math.max(0, Math.round((deadline - Date.now()) / 1000));
    countdown.textContent = t('admin.phones.expiresIn', { time: clock(left) });
    if (left === 0) finish('error', t('admin.phones.expired'), true);
  }

  async function poll() {
    poller = null;
    try {
      const status = await api.get(`/api/auth/link-code/${code.id}`);
      if (!open || !ticker) return;
      if (status.used) {
        finish('success', linkedText(status.device_name || t('admin.phones.aPhone')), false);
        onLinked(status);
        return;
      }
      if (status.expired) {
        finish('error', t('admin.phones.expired'), true);
        return;
      }
    } catch (err) {
      if (err.status === 404) {
        finish('error', t('admin.phones.expired'), true);
        return;
      }
      // A dropped connection: keep asking.
    }
    if (open && ticker) poller = setTimeout(poll, POLL_MS);
  }

  async function load() {
    stop();
    result.hidden = true;
    again.hidden = true;
    frame.classList.remove('spent');
    frame.replaceChildren(h('span', { class: 'spinner', 'aria-hidden': 'true' }));
    try {
      code = await newCode();
    } catch (err) {
      frame.replaceChildren();
      finish('error', errorText(err), true);
      return;
    }
    if (!open) return;
    frame.replaceChildren(qrSvg(code.payload, { label: t('admin.phones.qrLabel') }));
    server.textContent = t('admin.phones.server', { server: code.server });
    deadline = Date.now() + code.expires_in * 1000;
    ticker = setInterval(tick, 1000);
    tick();
    poller = setTimeout(poll, POLL_MS);
  }

  again.addEventListener('click', () => withBusy(again, load));
  done.addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });
  dialog.addEventListener('close', () => {
    open = false;
    stop();
    dialog.remove();
  });
  document.body.append(dialog);
  dialog.showModal();
  done.focus();
  load();
}

/** Sign the app on your phone in as you. */
export function linkMyPhone() {
  qrDialog({
    title: t('admin.phones.myTitle'),
    steps: [t('admin.phones.stepOpen'), t('admin.phones.stepScan'), t('admin.phones.myStepDone')],
    warning: t('admin.phones.myWarning'),
    newCode: () => api.post('/api/auth/link-code'),
    linkedText: (device) => t('admin.phones.myLinked', { device }),
  });
}

/**
 * The "Phones" part of a student's page: their linked phones, and a button that shows the QR
 * code to link another.
 */
export function studentPhones(person) {
  const list = h('ul', { class: 'phone-list' }, h('li', { class: 'empty-line' }, t('common.loading')));
  const active = person.status === 'active';
  const add = h('button', { class: 'btn btn-sm', type: 'button', dataset: { requires: 'mentor' }, disabled: !active },
    icon('plus'), t('admin.phones.link'));

  async function load() {
    try {
      render(await api.get(`/api/admin/people/${person.id}/phones`));
    } catch (err) {
      list.replaceChildren(h('li', { class: 'empty-line' }, errorText(err)));
    }
  }

  function render(phones) {
    list.replaceChildren(...(phones.length ? phones.map((phone) => h('li', {},
      h('div', { class: 'who' },
        h('strong', {}, phone.name),
        h('span', { class: 'small muted' }, t('admin.phones.linkedBy', {
          who: phone.created_by ?? '—', when: formatStamp(phone.created_at),
        })),
        h('span', { class: 'small muted' }, t('admin.phones.lastSeen', { when: timeAgo(phone.last_seen_at) }))),
      h('button', {
        class: 'btn btn-sm btn-quiet', type: 'button', dataset: { requires: 'mentor' }, onclick: () => unlink(phone),
      }, t('admin.phones.unlink'))))
      : [h('li', { class: 'empty-line' }, t('admin.phones.none'))]));
  }

  async function unlink(phone) {
    const ok = await confirmDialog({
      title: t('admin.phones.unlinkTitle', { device: phone.name }),
      message: t('admin.phones.unlinkText', { name: person.full_name }),
      confirmText: t('admin.phones.unlink'),
      danger: true,
    });
    if (!ok) return;
    try {
      await api.del(`/api/admin/people/${person.id}/phones/${phone.id}`);
      toast(t('admin.phones.unlinked', { device: phone.name }), 'success');
    } catch (err) {
      toast(errorText(err), 'error');
    }
    load();
  }

  add.addEventListener('click', () => qrDialog({
    title: t('admin.phones.studentTitle', { name: person.full_name }),
    steps: [
      t('admin.phones.studentStepOpen', { name: person.full_name }),
      t('admin.phones.stepScan'),
      t('admin.phones.studentStepDone', { name: person.full_name }),
    ],
    newCode: () => api.post(`/api/admin/people/${person.id}/link-code`),
    linkedText: (device) => t('admin.phones.studentLinked', { device, name: person.full_name }),
    onLinked: load,
  }));

  // Their conversation with the mentors: closes this profile (asking first if it was edited).
  const messages = h('button', {
    class: 'btn btn-sm btn-quiet', type: 'button', dataset: { requires: 'mentor' },
    onclick: (event) => {
      location.hash = `#/messages?person=${person.id}`;
      event.currentTarget.closest('dialog')?.dispatchEvent(new Event('cancel', { cancelable: true }));
    },
  }, t('admin.phones.messages'));

  load();
  return h('div', { class: 'phones' },
    h('p', { class: 'small muted' }, t(active ? 'admin.phones.help' : 'admin.phones.notActive')),
    list,
    h('div', { class: 'photo-actions' }, add, messages));
}
