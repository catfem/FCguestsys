// The team website: people sign in there with their account here and see their own hours,
// visits, points and classes. This server opens the link itself (a WebSocket to the website), so
// nothing here needs to be reachable from the internet. Admins only (System page).
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatStamp } from '../lib/format.js';
import { errorText, t } from '../lib/i18n.js';
import { confirmDialog, toast, withBusy } from '../lib/ui.js';
import { sectionHead } from './shared.js';

const POLL_MS = 5000;

const STATE_TAG = { connected: 'tag tag-fill', connecting: 'tag', waiting: 'tag tag-danger', off: 'tag tag-quiet' };

/** The link's state, in a sentence. */
function statusText(link) {
  const { state, error, since, calls } = link.status;
  if (state === 'connected') return t('admin.website.connectedText', { since: formatStamp(since), calls });
  if (state === 'connecting') return t('admin.website.connectingText');
  if (state === 'off') return t(link.key ? 'admin.website.offText' : 'admin.website.notSetUp');
  const known = ['key_refused', 'website_not_set_up', 'no_hub', 'unreachable', 'dropped'];
  if (known.includes(error)) return t(`admin.website.errors.${error}`);
  return t('admin.website.errors.other', { error: error ?? '?' });
}

async function copy(text, button) {
  try {
    await navigator.clipboard.writeText(text);
    button.textContent = t('admin.accounts.copied');
  } catch { /* clipboard blocked: the key is on screen to select */ }
}

/**
 * The "Team website" section. `link` is GET /api/admin/website, or null (not an admin);
 * `remember` keeps the latest copy for when the page draws itself again.
 */
export function websiteSection(link, remember = () => {}) {
  if (!link) return null;
  let current = link;
  const tag = h('span', {});
  const status = h('p', { class: 'small', role: 'status' });
  const url = h('input', {
    class: 'input mono', name: 'url', type: 'url', required: true, maxlength: 255,
    value: link.url, 'aria-label': t('admin.website.address'),
  });
  const enabled = h('input', { type: 'checkbox', name: 'enabled', checked: link.enabled });
  const save = h('button', { class: 'btn btn-sm btn-primary', type: 'submit' }, t('admin.website.save'));
  const keyBox = h('div', {});

  const paintStatus = () => {
    tag.className = STATE_TAG[current.status.state] ?? 'tag';
    tag.textContent = t(`admin.website.states.${current.status.state}`);
    status.textContent = statusText(current);
  };

  const paint = () => {
    remember(current);
    paintStatus();
    if (!current.key) {
      keyBox.replaceChildren(h('p', { class: 'small muted' }, t('admin.website.keyLater')));
      return;
    }
    const copyKey = h('button', { class: 'btn btn-sm', type: 'button' }, t('admin.accounts.copy'));
    copyKey.addEventListener('click', () => copy(current.key, copyKey));
    const renew = h('button', { class: 'btn btn-sm btn-quiet', type: 'button' }, t('admin.website.newKey'));
    renew.addEventListener('click', () => newKey(renew));
    keyBox.replaceChildren(
      h('ol', { class: 'qr-steps' },
        h('li', {}, t('admin.website.step1'), h('div', { class: 'temp-password' }, h('code', { class: 'website-key' }, current.key), copyKey)),
        h('li', {}, t('admin.website.step2'), ' ', h('code', {}, 'WORKSHOP_KEY')),
        h('li', {}, t('admin.website.step3'))),
      h('div', { class: 'photo-actions' }, renew));
  };

  async function newKey(button) {
    const ok = await confirmDialog({
      title: t('admin.website.newKeyTitle'),
      message: t('admin.website.newKeyText'),
      confirmText: t('admin.website.newKey'),
      danger: true,
    });
    if (!ok) return;
    await withBusy(button, async () => {
      try {
        current = await api.post('/api/admin/website/key');
        toast(t('admin.website.newKeyDone'), 'success');
        paint();
      } catch (err) { toast(errorText(err), 'error'); }
    });
  }

  const onSave = (event) => {
    event.preventDefault();
    withBusy(save, async () => {
      try {
        current = await api.put('/api/admin/website', { url: url.value.trim(), enabled: enabled.checked });
        toast(t('admin.website.saved'), 'success');
        paint();
      } catch (err) { toast(errorText(err), 'error'); }
    });
  };

  const section = h('section', { class: 'website-link' },
    sectionHead(t('admin.website.title'), tag),
    h('p', { class: 'muted small section-note' }, t('admin.website.text')),
    h('form', { class: 'website-form', onsubmit: onSave },
      h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('admin.website.address')), url),
      h('label', { class: 'toggle' }, enabled, t('admin.website.enabled')),
      h('div', {}, save)),
    status,
    keyBox);

  // The state changes on its own (connected, dropped): look again while the page is open.
  const poll = async () => {
    if (!section.isConnected) return;
    try {
      const latest = await api.get('/api/admin/website');
      const keyChanged = latest.key !== current.key;
      current = latest;
      if (keyChanged) paint(); // a new key made in another tab
      else { remember(current); paintStatus(); }
    } catch { /* signed out or offline: the page says so elsewhere */ }
    setTimeout(poll, POLL_MS);
  };
  setTimeout(poll, POLL_MS);
  paint();
  return section;
}

/** Load the link for the System page: null for mentors and viewers. */
export function loadWebsite(signal) {
  return api.get('/api/admin/website', null, { signal }).catch((err) => {
    if (err?.code === 'admin_only') return null;
    throw err;
  });
}
