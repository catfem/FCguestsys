// System: how recognition is configured, and database maintenance.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { errorText, t } from '../lib/i18n.js';
import { confirmDialog, toast, withBusy } from '../lib/ui.js';
import { formatDate, formatStamp } from '../lib/format.js';
import { downloadBlob, emptyLine, sectionHead } from './shared.js';

const fileSize = (bytes) => (bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);

/** Download everything as a ZIP of CSV files (built on the server). */
export async function downloadExport() {
  const response = await fetch('/api/admin/export', { credentials: 'same-origin' });
  if (!response.ok) {
    if (response.status === 401) window.dispatchEvent(new CustomEvent('fc:unauthorized'));
    throw new Error(t(response.status === 401 ? 'errors.login_required' : 'errors.offline'));
  }
  const name = /filename="([^"]+)"/.exec(response.headers.get('content-disposition') ?? '')?.[1] ?? 'fcguestsys-export.zip';
  downloadBlob(name, await response.blob());
  return name;
}

const facts = (rows) => h('dl', { class: 'facts-list' },
  rows.map(([label, env, value]) => h('div', {},
    h('dt', {}, label, env && h('code', {}, env)),
    h('dd', {}, String(value)))));

function action({ title, text, button, run, confirm, danger = false, done, requires = null }) {
  const btn = h('button', { class: `btn btn-sm ${danger ? 'btn-danger' : ''}`, type: 'button' }, button);
  btn.addEventListener('click', async () => {
    if (confirm && !(await confirmDialog({ ...confirm, danger }))) return;
    await withBusy(btn, async () => {
      try {
        await done(await run());
      } catch (err) {
        toast(errorText(err), 'error');
      }
    });
  });
  return h('li', { dataset: requires ? { requires } : {} }, h('div', {}, h('strong', {}, title), h('span', {}, text)), btn);
}

/**
 * Kiosk screens. With FC_KIOSK_ACCESS=paired only browsers paired here may use the camera and
 * see names, which is what keeps a public (Cloudflare Tunnel) address safe.
 */
function kioskSection(info, devices, reload) {
  const paired = info.kiosk_access === 'paired';
  const here = devices.find((d) => d.this_device);
  const name = h('input', {
    class: 'input', name: 'name', maxlength: 80, required: true,
    placeholder: t('admin.kiosks.namePlaceholder'), 'aria-label': t('admin.kiosks.name'),
  });
  const pair = h('button', { class: 'btn btn-sm btn-primary', type: 'submit' }, t('admin.kiosks.pair'));

  const onPair = (event) => {
    event.preventDefault();
    if (!name.value.trim()) return;
    withBusy(pair, async () => {
      try {
        await api.post('/api/admin/kiosk-devices', { name: name.value.trim() });
        toast(t('admin.kiosks.paired'), 'success');
        await reload();
      } catch (err) { toast(errorText(err), 'error'); }
    });
  };

  const onRemove = async (device, button) => {
    const ok = await confirmDialog({
      title: t('admin.kiosks.removeTitle', { name: device.name }),
      message: t(device.this_device ? 'admin.kiosks.removeThisText' : 'admin.kiosks.removeText'),
      confirmText: t('admin.kiosks.remove'),
      danger: true,
    });
    if (!ok) return;
    await withBusy(button, async () => {
      try {
        await api.del(`/api/admin/kiosk-devices/${device.id}`);
        toast(t('admin.kiosks.removed', { name: device.name }), 'success');
        await reload();
      } catch (err) { toast(errorText(err), 'error'); }
    });
  };

  return h('section', {},
    sectionHead(t('admin.kiosks.title'), h('span', { class: `tag ${paired ? 'tag-fill' : ''}` },
      t(paired ? 'admin.kiosks.modePaired' : 'admin.kiosks.modeOpen'))),
    h('p', { class: 'muted small section-note' },
      t(paired ? 'admin.kiosks.pairedText' : 'admin.kiosks.openText'), ' ',
      h('code', {}, 'FC_KIOSK_ACCESS')),
    info.public_url && h('dl', { class: 'facts-list' }, h('div', {},
      h('dt', {}, t('admin.kiosks.publicUrl'), h('code', {}, 'FC_PUBLIC_URL')),
      h('dd', {}, h('a', { class: 'link-action mono', href: info.public_url, target: '_blank', rel: 'noopener' }, info.public_url)))),
    h('div', { dataset: { requires: 'admin' } },
      here
        ? h('p', { class: 'notice notice-info' }, h('span', { class: 'sq' }),
          h('span', {}, t('admin.kiosks.thisOne', { name: here.name }), ' ', h('a', { class: 'link-action', href: '/' }, t('admin.kiosks.openKiosk'))))
        : h('form', { class: 'kiosk-pair', onsubmit: onPair },
          h('span', { class: 'field-label' }, t('admin.kiosks.useThis')), name, pair)),
    devices.length
      ? h('ul', { class: 'device-list' }, devices.map((d) => h('li', {},
        h('div', { class: 'who' },
          h('strong', {}, d.name, d.this_device && h('span', { class: 'tag tag-quiet' }, t('admin.kiosks.thisBrowser'))),
          h('span', { class: 'mono small muted' }, [
            t('admin.kiosks.pairedBy', { name: d.created_by || '—', when: formatDate(d.created_at) }),
            d.last_seen_at ? t('admin.kiosks.lastSeen', { when: formatStamp(d.last_seen_at) }) : t('admin.kiosks.neverSeen'),
          ].join(' · '))),
        h('button', { class: 'btn btn-sm btn-quiet', type: 'button', dataset: { requires: 'admin' }, onclick: (e) => onRemove(d, e.currentTarget) }, t('admin.kiosks.remove')))))
      : emptyLine(t(paired ? 'admin.kiosks.noneLocked' : 'admin.kiosks.none')));
}

// Language names are written in their own language, whatever the interface language is.
const LANGUAGE_NAMES = { en: 'English', 'zh-Hant': '繁體中文' };

export default {
  titleKey: 'admin.system.title',
  ledeKey: 'admin.system.lede',

  async render(view, { signal }) {
    const [info, config, exports] = await Promise.all([
      api.get('/api/admin/system', null, { signal }),
      api.get('/api/kiosk/config', null, { signal }),
      api.get('/api/admin/exports', null, { signal }),
    ]);
    let devices = await api.get('/api/admin/kiosk-devices', null, { signal });
    const reloadDevices = async () => {
      devices = await api.get('/api/admin/kiosk-devices', null, { signal });
      render();
    };
    const language = config.default_language;
    const languageLabel = language === 'auto' ? t('admin.system.languageAuto') : LANGUAGE_NAMES[language] ?? language;

    const paint = async () => {
      const latest = await api.get('/api/admin/system', null, { signal });
      Object.assign(info, latest);
      render();
    };

    const render = () => view.replaceChildren(
      h('div', { class: 'columns' },
        h('section', {},
          sectionHead(t('admin.system.recognition'), h('span', { class: 'eyebrow' }, info.engine)),
          facts([
            [t('admin.system.samples'), null, info.indexed_samples],
            [t('admin.system.people'), null, info.indexed_people],
            [t('admin.system.threshold'), 'FC_MATCH_THRESHOLD', info.match_threshold.toFixed(2)],
            [t('admin.system.detector'), 'FC_DETECTION_SCORE_THRESHOLD', info.detection_score_threshold.toFixed(2)],
            [t('admin.system.minFace'), 'FC_MIN_FACE_SIZE', t('admin.system.pxWide', { px: info.min_face_size })],
          ])),
        h('section', {},
          sectionHead(t('admin.system.rules'), h('span', { class: 'eyebrow' }, t('admin.system.version', { version: info.version }))),
          facts([
            [t('admin.system.cooldown'), 'FC_SCAN_COOLDOWN_SECONDS', t('admin.system.seconds', { s: info.scan_cooldown_seconds })],
            [t('admin.system.passLength'), 'FC_GUEST_PASS_HOURS', t('admin.system.hours', { h: info.guest_pass_hours })],
            [t('admin.system.approval'), 'FC_REQUIRE_USER_APPROVAL', t(info.require_user_approval ? 'common.yes' : 'common.no')],
            [t('admin.system.language'), 'FC_DEFAULT_LANGUAGE', languageLabel],
            [t('admin.system.password'), null, t(info.default_admin_password ? 'admin.system.passwordDefault' : 'admin.system.passwordCustom')],
          ]))),
      h('section', {},
        sectionHead(t('admin.system.workshop'), h('span', { class: 'eyebrow' }, `${config.team_number} · ${config.team_name}`)),
        facts([
          [t('admin.system.closing'), 'FC_CLOSING_TIME', info.closing_time],
          [t('admin.system.autoSignOut'), 'FC_AUTO_SIGN_OUT', t(info.auto_sign_out ? 'common.yes' : 'common.no')],
          [t('admin.system.autoSignOutTime'), 'FC_AUTO_SIGN_OUT_TIME', info.auto_sign_out_time],
          [t('admin.system.retention'), 'FC_UNKNOWN_RETENTION_DAYS', t('admin.system.retentionDays', { days: info.unknown_retention_days })],
          [t('admin.system.requireMentor'), 'FC_REQUIRE_MENTOR', t(info.require_mentor ? 'common.yes' : 'common.no')],
          [t('admin.system.seasonStart'), 'FC_SEASON_START', formatDate(info.season_start)],
          [t('admin.system.timezone'), 'FC_TIMEZONE', info.timezone],
        ])),
      kioskSection(info, devices, reloadDevices),
      h('section', {},
        sectionHead(t('admin.system.export'), h('span', { class: 'eyebrow' }, exports.keep_days
          ? t('admin.system.exportAuto', { days: exports.keep_days })
          : t('admin.system.exportAutoOff'))),
        h('ul', { class: 'actions-list' },
          action({
            title: t('admin.system.exportAll'),
            text: t('admin.system.exportText'),
            button: t('admin.system.exportButton'),
            run: downloadExport,
            done: async (name) => { toast(t('admin.system.exported', { name }), 'success'); },
          })),
        exports.archives.length
          ? h('ul', { class: 'export-list' }, exports.archives.map((a) => h('li', {},
            h('a', { class: 'link-action mono', href: `/api/admin/exports/${encodeURIComponent(a.name)}`, download: a.name }, a.name),
            h('span', { class: 'mono small muted' }, fileSize(a.size)))))
          : emptyLine(exports.keep_days ? t('admin.system.exportNone', { time: info.auto_sign_out_time }) : t('admin.system.exportAutoOff'))),
      h('section', {},
        sectionHead(t('admin.system.maintenance')),
        h('ul', { class: 'actions-list' },
          action({
            title: t('admin.overview.signOutAll'),
            text: t('admin.overview.signOutText'),
            button: t('admin.overview.signOutAll'),
            danger: true,
            confirm: {
              title: t('admin.overview.signOutTitle'),
              message: t('admin.overview.signOutText'),
              confirmText: t('admin.overview.signOutAll'),
            },
            requires: 'mentor',
            run: () => api.post('/api/admin/maintenance/sign-out-everyone'),
            done: async (result) => {
              toast(t('admin.overview.signedOut', { count: result.count ?? 0 }), 'success');
            },
          }),
          action({
            title: t('admin.system.purgeTitle'),
            text: t('admin.system.purgeText'),
            button: t('admin.system.purgeButton'),
            danger: true,
            confirm: {
              title: t('admin.system.purgeConfirmTitle'),
              message: t('admin.system.purgeConfirmText'),
              confirmText: t('admin.system.purgeConfirm'),
            },
            requires: 'admin',
            run: () => api.post('/api/admin/maintenance/purge-expired-guests'),
            done: async (result) => {
              toast(t('admin.system.purged', { count: result.count ?? 0 }), 'success');
              await paint();
            },
          }),
          action({
            title: t('admin.system.reloadTitle'),
            text: t('admin.system.reloadText'),
            button: t('admin.system.reloadButton'),
            requires: 'admin',
            run: () => api.post('/api/admin/maintenance/reload-index'),
            done: async (result) => {
              toast(t('admin.system.reloaded', { count: result.count ?? 0 }), 'success');
              await paint();
            },
          }),
        )),
    );
    render();
  },
};
