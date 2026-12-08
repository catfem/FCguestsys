// Signing the admin panel in with the app: the sign-in page shows a QR code, and a mentor or
// admin whose app is signed in scans it (More → Sign in on a computer) and approves. No password
// is typed on the computer.
//
// The server makes a request that lasts two minutes (services/qr_signin.py): a one-time code
// for the QR code, and a secret only this page knows. This page asks every two seconds, with the
// secret, whether the app approved; then the server signs this tab in. An expired code is
// replaced by a new one while the dialog stays open.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { errorText, t } from '../lib/i18n.js';
import { qrSvg } from '../lib/qr.js';
import { icon, withBusy } from '../lib/ui.js';

const POLL_MS = 2000;
const NEW_CODES = 5; // replaced automatically this many times, then the dialog waits for a click

const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;

/** The QR sign-in dialog. `onSignedIn(session)` runs once the app approved. */
export function qrSignIn(onSignedIn) {
  const frame = h('div', { class: 'qr-frame' });
  const countdown = h('p', { class: 'qr-countdown', 'aria-live': 'off' });
  const result = h('p', { class: 'qr-result', role: 'status', hidden: true });
  const again = h('button', { class: 'btn', type: 'button', hidden: true }, icon('refresh'), t('admin.phones.newCode'));
  const close = h('button', { class: 'btn btn-primary', type: 'button' }, t('admin.phones.close'));
  const dialog = h('dialog', { class: 'dialog dialog-qr', 'aria-labelledby': 'qr-signin-title' },
    h('div', { class: 'dialog-body' },
      h('h3', { id: 'qr-signin-title' }, t('admin.qrSignIn.title')),
      h('ol', { class: 'qr-steps' },
        h('li', {}, t('admin.qrSignIn.stepOpen')),
        h('li', {}, t('admin.qrSignIn.stepScan')),
        h('li', {}, t('admin.qrSignIn.stepApprove'))),
      frame,
      h('div', { class: 'qr-meta' }, countdown),
      result,
      h('p', { class: 'field-hint' }, t('admin.qrSignIn.who'))),
    h('div', { class: 'dialog-actions' }, again, close));

  let request = null;
  let deadline = 0;
  let poller = null;
  let ticker = null;
  let open = true;
  let renewals = 0;

  const stop = () => {
    clearTimeout(poller);
    clearInterval(ticker);
    poller = null;
    ticker = null;
  };

  function fail(text) {
    stop();
    frame.classList.add('spent');
    countdown.textContent = '';
    result.className = 'qr-result qr-error';
    result.replaceChildren(h('span', {}, text));
    result.hidden = false;
    again.hidden = false;
    again.focus();
  }

  /** The code ran out: a new one, a few times over, so the dialog can stay open a while. */
  function expired() {
    if (renewals < NEW_CODES) {
      renewals += 1;
      load();
    } else {
      fail(t('admin.phones.expired'));
    }
  }

  function tick() {
    const left = Math.max(0, Math.round((deadline - Date.now()) / 1000));
    countdown.textContent = t('admin.qrSignIn.expiresIn', { time: clock(left) });
    if (left === 0) expired();
  }

  async function poll() {
    poller = null;
    try {
      const status = await api.post(`/api/auth/qr-signin/${encodeURIComponent(request.id)}`, { secret: request.secret });
      if (!open || !ticker) return;
      if (status.status === 'signed_in') {
        stop();
        dialog.close();
        onSignedIn(status.session);
        return;
      }
      if (status.status === 'expired') {
        expired();
        return;
      }
    } catch {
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
      request = await api.post('/api/auth/qr-signin');
    } catch (err) {
      frame.replaceChildren();
      fail(errorText(err));
      return;
    }
    if (!open) return;
    frame.replaceChildren(qrSvg(request.payload, { label: t('admin.qrSignIn.qrLabel') }));
    deadline = Date.now() + request.expires_in * 1000;
    ticker = setInterval(tick, 1000);
    tick();
    poller = setTimeout(poll, POLL_MS);
  }

  again.addEventListener('click', () => { renewals = 0; withBusy(again, load); });
  close.addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });
  dialog.addEventListener('close', () => {
    open = false;
    stop();
    dialog.remove();
  });
  document.body.append(dialog);
  dialog.showModal();
  close.focus();
  load();
}
