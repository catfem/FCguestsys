// System: how recognition is configured, and database maintenance.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { errorText, t } from '../lib/i18n.js';
import { confirmDialog, toast, withBusy } from '../lib/ui.js';
import { formatDate, formatStamp } from '../lib/format.js';
import { downloadBlob, emptyLine, sectionHead } from './shared.js';
import { loadWebsite, websiteSection } from './website.js';

const fileSize = (bytes) => (bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);

/** Download a file the server builds (a ZIP); returns its name. */
async function downloadFile(url, fallbackName) {
  const response = await fetch(url, { credentials: 'same-origin' });
  if (!response.ok) {
    if (response.status === 401) window.dispatchEvent(new CustomEvent('fc:unauthorized'));
    const code = { 401: 'login_required', 403: 'admin_only' }[response.status] ?? 'offline';
    throw new Error(t(`errors.${code}`));
  }
  const name = /filename="([^"]+)"/.exec(response.headers.get('content-disposition') ?? '')?.[1] ?? fallbackName;
  downloadBlob(name, await response.blob());
  return name;
}

/** Download everything as a ZIP of CSV files (built on the server). */
export const downloadExport = () => downloadFile('/api/admin/export', 'fcguestsys-export.zip');

// Restoring a large backup can take a while: wait for it.
const RESTORE_TIMEOUT_MS = 10 * 60 * 1000;

/**
 * Backups: everything, faces and accounts included, in one file that can be restored (after
 * reinstalling, or on a new server). Admins only; null `backups` (not an admin): no section.
 */
function backupSection(info, backups, reload) {
  if (!backups) return null;

  const restored = async (result) => {
    const tables = result.tables ?? {};
    toast(t('admin.backup.restored', {
      people: tables.people ?? 0,
      photos: tables.face_samples ?? 0,
      when: result.made_at ? formatStamp(result.made_at) : '—',
    }), 'success', 8000);
    if (!result.signed_in) {
      toast(t('admin.backup.signInAgain'), 'info', 10000);
      window.dispatchEvent(new CustomEvent('fc:unauthorized'));
      return;
    }
    await reload();
  };

  const confirmRestore = (name) => confirmDialog({
    title: t('admin.backup.confirmTitle', { name }),
    message: t('admin.backup.confirmText'),
    confirmText: t('admin.backup.confirm'),
    danger: true,
  });

  const file = h('input', { type: 'file', accept: '.zip,application/zip', hidden: true });
  const choose = h('button', { class: 'btn btn-sm btn-danger', type: 'button' }, t('admin.backup.restoreButton'));
  choose.addEventListener('click', () => file.click());
  file.addEventListener('change', async () => {
    const [picked] = file.files;
    file.value = '';
    if (!picked || !(await confirmRestore(picked.name))) return;
    await withBusy(choose, async () => {
      try {
        const form = new FormData();
        form.append('file', picked, picked.name);
        await restored(await api.postForm('/api/admin/backups/restore', form, { timeout: RESTORE_TIMEOUT_MS }));
      } catch (err) { toast(errorText(err), 'error', 10000); }
    });
  });

  const restoreSaved = async (name, button) => {
    if (!(await confirmRestore(name))) return;
    await withBusy(button, async () => {
      try {
        const url = `/api/admin/backups/${encodeURIComponent(name)}/restore`;
        await restored(await api.post(url, undefined, { timeout: RESTORE_TIMEOUT_MS }));
      } catch (err) { toast(errorText(err), 'error', 10000); }
    });
  };

  return h('section', {},
    sectionHead(t('admin.backup.title'), h('span', { class: 'eyebrow' }, backups.keep_days
      ? t('admin.backup.auto', { days: backups.keep_days })
      : t('admin.backup.autoOff'))),
    h('p', { class: 'muted small section-note' }, t('admin.backup.note')),
    h('ul', { class: 'actions-list' },
      action({
        title: t('admin.backup.downloadTitle'),
        text: t('admin.backup.downloadText'),
        button: t('admin.backup.downloadButton'),
        run: () => downloadFile('/api/admin/backup', 'fcguestsys-backup.zip'),
        done: async (name) => { toast(t('admin.system.exported', { name }), 'success'); },
      }),
      h('li', {}, h('div', {}, h('strong', {}, t('admin.backup.restoreTitle')), h('span', {}, t('admin.backup.restoreText'))), choose, file)),
    backups.archives.length
      ? h('ul', { class: 'export-list backup-list' }, backups.archives.map((a) => h('li', {},
        h('a', { class: 'link-action mono', href: `/api/admin/backups/${encodeURIComponent(a.name)}`, download: a.name }, a.name),
        h('span', { class: 'mono small muted' }, fileSize(a.size)),
        h('button', {
          class: 'btn btn-sm btn-quiet', type: 'button', onclick: (e) => restoreSaved(a.name, e.currentTarget),
        }, t('admin.backup.restoreThis')))))
      : emptyLine(backups.keep_days ? t('admin.backup.none', { time: info.auto_sign_out_time }) : t('admin.backup.autoOff')));
}

const shortCommit = (commit) => (commit ? commit.slice(0, 7) : '—');
const versionText = (version) => (version
  ? [shortCommit(version.commit), version.date && formatStamp(version.date)].filter(Boolean).join(' · ')
  : t('admin.update.unknown'));
const blockedText = (update, reason) => t(`admin.update.blocked.${reason}`, { branch: update.branch });
const BLOCKED = ['docker', 'local_changes', 'other_branch', 'diverged', 'git_missing'];

/** What the last update did: "Updated from a1b2c3d to e4f5a6b today 03:12 (automatically)." */
function lastUpdateText(update) {
  const last = update.last;
  if (!last) return null;
  const when = last.at ? formatStamp(last.at) : '';
  if (last.result === 'updated') {
    const how = last.automatic ? t('admin.update.automatically') : t('admin.update.byName', { name: last.by ?? '—' });
    return t('admin.update.lastUpdated', { from: shortCommit(last.from_commit), to: shortCommit(last.to_commit), when, how });
  }
  if (last.result === 'rolled_back') return t('admin.update.lastRolledBack', { to: shortCommit(last.to_commit), when });
  const why = BLOCKED.includes(last.reason)
    ? blockedText(update, last.reason)
    : (['unreachable', 'none', 'backup', 'code'].includes(last.reason) ? t(`admin.update.reason.${last.reason}`) : last.message ?? '');
  return t('admin.update.lastFailed', { when, why });
}

/** After "Update now": wait until the server has gone down and come back, then reload. */
async function reloadWhenBack() {
  const started = Date.now();
  let wentDown = false;
  while (Date.now() - started < 15 * 60 * 1000) {
    await new Promise((resolve) => { setTimeout(resolve, 3000); });
    let up = false;
    try { up = (await fetch('/api/health', { cache: 'no-store' })).ok; } catch { up = false; }
    if (!up) wentDown = true;
    if (up && (wentDown || Date.now() - started > 90 * 1000)) break;
  }
  window.location.reload();
}

/**
 * Updating the server itself from GitHub (scripts/update.py): what is installed, what is new,
 * "Update now" and automatic updates at night. Admins only; null `update`: no section.
 */
function updateSection(update, reload) {
  if (!update) return null;
  const blocked = update.kind === 'docker' ? 'docker' : update.blocked;
  const notes = [];
  if (!update.supervised && update.kind !== 'docker') notes.push(t('admin.update.unsupervised'));
  if (blocked) notes.push(blockedText(update, blocked));
  if (update.check_error) notes.push(t('admin.update.checkError', { error: update.check_error }));

  const stateText = update.state === 'available'
    ? t('admin.update.available', { count: update.changes.length })
    : t({ up_to_date: 'admin.update.upToDate', newer: 'admin.update.newer', diverged: 'admin.update.diverged' }[update.state] ?? 'admin.update.unknownState');

  const check = h('button', { class: 'btn btn-sm btn-quiet', type: 'button' }, t('admin.update.checkButton'));
  check.addEventListener('click', () => withBusy(check, async () => {
    try { await reload(await api.post('/api/admin/update/check')); } catch (err) { toast(errorText(err), 'error'); }
  }));

  const canUpdate = update.state === 'available' && !blocked && update.supervised && !update.pending;
  const start = canUpdate && h('button', { class: 'btn btn-sm btn-primary', type: 'button' }, t('admin.update.updateButton'));
  const restarting = h('p', { class: 'update-restarting', role: 'status', hidden: !update.pending }, t('admin.update.restarting'));
  if (start) {
    start.addEventListener('click', async () => {
      const yes = await confirmDialog({
        title: t('admin.update.confirmTitle', { commit: shortCommit(update.latest?.commit) }),
        message: t('admin.update.confirmText'),
        confirmText: t('admin.update.confirm'),
      });
      if (!yes) return;
      await withBusy(start, async () => {
        try {
          await api.post('/api/admin/update');
          restarting.hidden = false;
          start.disabled = true;
          check.disabled = true;
          reloadWhenBack();
        } catch (err) { toast(errorText(err), 'error', 10000); }
      });
    });
  }
  if (update.pending) reloadWhenBack();

  const auto = h('input', { type: 'checkbox', id: 'update-auto', checked: update.auto });
  auto.addEventListener('change', async () => {
    auto.disabled = true;
    try {
      await reload(await api.patch('/api/admin/update', { auto: auto.checked }));
      toast(t('admin.update.autoSaved'), 'success');
    } catch (err) {
      auto.checked = !auto.checked;
      toast(errorText(err), 'error');
    } finally { auto.disabled = false; }
  });

  const last = lastUpdateText(update);
  return h('section', {},
    sectionHead(t('admin.update.title'), h('span', { class: 'eyebrow' }, update.auto
      ? t('admin.update.autoOn', { time: update.auto_time })
      : t('admin.update.autoOff'))),
    h('p', { class: 'muted small section-note' }, t('admin.update.note', { repo: update.repo, branch: update.branch })),
    facts([
      [t('admin.update.current'), null, versionText(update.current)],
      [t('admin.update.latest'), null, versionText(update.latest)],
      [t('admin.update.checked'), null, update.checked_at ? formatStamp(update.checked_at) : t('admin.update.never')],
    ]),
    h('div', { class: 'update-status' },
      h('strong', {}, stateText),
      h('div', { class: 'update-buttons' }, check, start)),
    restarting,
    notes.map((note) => h('p', { class: 'update-note small' }, note)),
    update.state === 'available' && update.changes.length > 0 && h('div', {},
      h('h4', { class: 'eyebrow update-changes-title' }, t('admin.update.changes')),
      h('ul', { class: 'update-changes' }, update.changes.map((change) => h('li', {},
        h('span', { class: 'mono small muted' }, shortCommit(change.commit)),
        h('span', {}, change.title))))),
    last && h('p', { class: 'muted small update-last' }, last,
      update.last?.result === 'rolled_back' && update.last.message ? ` ${update.last.message}` : ''),
    h('div', { class: 'update-auto' },
      h('label', { class: 'toggle', for: 'update-auto' }, auto, t('admin.update.autoToggle')),
      h('p', { class: 'field-hint' }, t('admin.update.autoHint', { time: update.auto_time }))));
}

const facts = (rows) => h('dl', { class: 'facts-list' },
  rows.filter(Boolean).map(([label, env, value]) => h('div', {},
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

const MAX_CAMERAS = 4; // as the server and the kiosk allow
const MODES = ['kiosk', 'in', 'out'];
const modeText = (mode) => t({ kiosk: 'admin.kiosks.modeKiosk', in: 'kiosk.modeIn', out: 'kiosk.modeOut' }[mode]);
const cameraTitle = (camera, index) => camera.name || t('kiosk.cameras.defaultName', { n: index + 1 });

/** "Front door · Entry only, Camera 2 · The kiosk's mode · 1 not used", or that none were reported. */
function cameraSummary(cameras) {
  if (!cameras.length) return h('span', { class: 'small muted' }, t('admin.kiosks.noCameras'));
  const used = cameras.map((camera, index) => [camera, index]).filter(([camera]) => camera.used);
  const unused = cameras.length - used.length;
  return h('span', { class: 'screen-cameras small' },
    h('span', { class: 'eyebrow' }, t('admin.kiosks.cameras')),
    used.map(([camera, index]) => h('span', { class: 'tag tag-quiet' }, `${cameraTitle(camera, index)} · ${modeText(camera.mode)}`)),
    unused > 0 && h('span', { class: 'muted' }, t('admin.kiosks.notUsed', { count: unused })));
}

/**
 * Set up a paired screen: its name, which of its webcams it uses, their names in the access log
 * and what each records. Resolves with the saved screen, or null if cancelled.
 */
function setUpScreen(device) {
  return new Promise((resolve) => {
    let saved = null;
    const name = h('input', { class: 'input', id: 'screen-name', maxlength: 80, required: true, value: device.name, autocomplete: 'off' });
    const rows = device.cameras.map((camera, index) => {
      const id = `screen-camera-${index}`;
      const use = h('input', { type: 'checkbox', id: `${id}-use`, checked: camera.used });
      const cameraName = h('input', {
        class: 'input', id: `${id}-name`, maxlength: 40, autocomplete: 'off', value: camera.name ?? '',
        placeholder: t('kiosk.cameras.defaultName', { n: index + 1 }),
      });
      const mode = h('select', { class: 'select', id: `${id}-mode` },
        MODES.map((value) => h('option', { value, selected: camera.mode === value }, modeText(value))));
      const node = h('fieldset', { class: 'camera-choice' },
        h('label', { class: 'camera-use', for: `${id}-use` }, use,
          h('span', {}, camera.label || t('kiosk.cameras.defaultName', { n: index + 1 }),
            camera.seen_at && h('span', { class: 'camera-seen small' }, ` · ${t('admin.kiosks.cameraSeen', { when: formatStamp(camera.seen_at) })}`))),
        h('label', { class: 'field', for: `${id}-name` }, h('span', { class: 'field-label' }, t('kiosk.cameras.name')), cameraName),
        h('label', { class: 'field', for: `${id}-mode` }, h('span', { class: 'field-label' }, t('kiosk.cameras.records')), mode));
      return { camera, index, use, cameraName, mode, node };
    });
    const error = h('p', { class: 'form-error', role: 'alert', hidden: true });
    const save = h('button', { class: 'btn btn-primary', type: 'submit' }, t('admin.kiosks.save'));
    const form = h('form', {},
      h('div', { class: 'dialog-body' },
        h('h3', { id: 'screen-title' }, t('admin.kiosks.setUpTitle', { name: device.name })),
        h('p', { class: 'muted' }, t('admin.kiosks.setUpLede')),
        h('label', { class: 'field', for: 'screen-name' }, h('span', { class: 'field-label req' }, t('admin.kiosks.name')), name),
        rows.length
          ? h('div', { class: 'camera-choices' }, rows.map((row) => row.node))
          : h('p', { class: 'camera-none' }, t('admin.kiosks.noCameras')),
        rows.length > 0 && h('p', { class: 'field-hint' }, t('kiosk.cameras.note', { max: MAX_CAMERAS })),
        error),
      h('div', { class: 'dialog-actions' },
        h('button', { class: 'btn btn-quiet', type: 'button', onclick: () => dialog.close() }, t('common.cancel')),
        save));
    const dialog = h('dialog', { class: 'dialog dialog-cameras', 'aria-labelledby': 'screen-title' }, form);

    // No more than MAX_CAMERAS at once: the other boxes wait until one is unticked.
    const limit = () => {
      const chosen = rows.filter((row) => row.use.checked).length;
      for (const row of rows) {
        row.use.disabled = !row.use.checked && chosen >= MAX_CAMERAS;
        row.node.toggleAttribute('data-off', !row.use.checked);
      }
      error.hidden = true;
    };
    rows.forEach((row) => row.use.addEventListener('change', limit));
    limit();

    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const chosen = rows.filter((row) => row.use.checked);
      if (rows.length && !chosen.length) {
        error.textContent = t('errors.camera_needed');
        error.hidden = false;
        return;
      }
      // With several cameras each needs a name for the access log: "Camera 2" if none was given.
      const cameras = rows.map((row) => ({
        id: row.camera.id,
        used: row.use.checked,
        name: row.cameraName.value.trim() || (row.use.checked && chosen.length > 1 ? cameraTitle({}, row.index) : null),
        mode: row.mode.value,
      }));
      await withBusy(save, async () => {
        try {
          saved = await api.patch(`/api/admin/kiosk-devices/${device.id}`, { name: name.value.trim(), cameras });
          dialog.close();
        } catch (err) {
          error.textContent = errorText(err);
          error.hidden = false;
        }
      });
    });
    dialog.addEventListener('close', () => { dialog.remove(); resolve(saved); });
    document.body.append(dialog);
    dialog.showModal();
    name.focus();
  });
}

/**
 * Kiosk screens. With FC_KIOSK_ACCESS=paired only browsers paired here may use the camera and
 * see names, which is what keeps a public (Cloudflare Tunnel) address safe. Each paired screen
 * keeps its cameras here, so it can be set up from any computer.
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

  const onSetUp = async (device) => {
    const saved = await setUpScreen(device);
    if (!saved) return;
    toast(t('admin.kiosks.saved', { name: saved.name }), 'success');
    await reload();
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
    h('p', { class: 'muted small section-note' }, t('admin.kiosks.camerasNote')),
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
          ].join(' · ')),
          cameraSummary(d.cameras ?? [])),
        h('div', { class: 'device-actions' },
          h('button', { class: 'btn btn-sm', type: 'button', dataset: { requires: 'mentor' }, onclick: () => onSetUp(d) }, t('admin.kiosks.setUp')),
          h('button', { class: 'btn btn-sm btn-quiet', type: 'button', dataset: { requires: 'admin' }, onclick: (e) => onRemove(d, e.currentTarget) }, t('admin.kiosks.remove'))))))
      : emptyLine(t(paired ? 'admin.kiosks.noneLocked' : 'admin.kiosks.none')));
}

// Language names are written in their own language, whatever the interface language is.
const LANGUAGE_NAMES = { en: 'English', 'zh-Hant': '繁體中文' };

export default {
  titleKey: 'admin.system.title',
  ledeKey: 'admin.system.lede',

  async render(view, { signal }) {
    const listBackups = () => api.get('/api/admin/backups', null, { signal }).catch((err) => {
      if (err?.code === 'admin_only') return null; // mentors and viewers: no backups
      throw err;
    });
    const [info, config, exports] = await Promise.all([
      api.get('/api/admin/system', null, { signal }),
      api.get('/api/kiosk/config', null, { signal }),
      api.get('/api/admin/exports', null, { signal }),
    ]);
    let backups = await listBackups();
    let update = await api.get('/api/admin/update', null, { signal }).catch((err) => {
      if (err?.code === 'admin_only') return null; // mentors and viewers: no updates
      throw err;
    });
    const reloadUpdate = async (latest) => {
      update = latest;
      render();
    };
    let devices = await api.get('/api/admin/kiosk-devices', null, { signal });
    let website = await loadWebsite(signal);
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
    const reloadBackups = async () => {
      backups = await listBackups();
      await paint();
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
            [t('admin.system.liveness'), 'FC_LIVENESS_MODELS', info.liveness ?? t('admin.system.livenessOff')],
            info.liveness && [t('admin.system.livenessThreshold'), 'FC_LIVENESS_THRESHOLD', info.liveness_threshold.toFixed(2)],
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
          [t('admin.system.seasonStart'), 'FC_SEASON_START', formatDate(info.season_start)],
          [t('admin.system.timezone'), 'FC_TIMEZONE', info.timezone],
        ])),
      kioskSection(info, devices, reloadDevices),
      websiteSection(website, (latest) => { website = latest; }),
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
      backupSection(info, backups, reloadBackups),
      updateSection(update, reloadUpdate),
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
