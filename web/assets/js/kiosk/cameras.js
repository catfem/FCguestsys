// Which webcams the kiosk uses, chosen on the kiosk itself ("Cameras" above the preview). A paired
// kiosk screen keeps its choice on the server, where the admin panel can change it too (see
// main.js); any other kiosk keeps it in this browser. Without a choice the kiosk uses one camera,
// the one the browser picks.
//
// Each camera has a name ("Front door"), which the access log keeps, and records what the top
// of the page says (entry and exit, entry only, exit only) or always entries or always exits:
// say, one camera facing people as they come in and another facing them as they leave.
import { listCameras } from '../lib/camera.js';
import { h } from '../lib/dom.js';
import { errorText, t } from '../lib/i18n.js';

export const MAX_CAMERAS = 4; // each one adds work for the server, and webcams share USB
const NAME_MAX = 40; // as on the server
const KEY = 'fc.kiosk.cameras';
const MODES = ['kiosk', 'in', 'out'];
const MODE_KEYS = { kiosk: 'kiosk.cameras.modeKiosk', in: 'kiosk.modeIn', out: 'kiosk.modeOut' };
const ONE_CAMERA = { deviceId: null, label: '', name: '', mode: 'kiosk' };

const clean = (setup) => ({
  deviceId: typeof setup.deviceId === 'string' && setup.deviceId ? setup.deviceId : null,
  label: typeof setup.label === 'string' ? setup.label : '',
  name: typeof setup.name === 'string' ? setup.name.trim().slice(0, NAME_MAX) : '',
  mode: MODES.includes(setup.mode) ? setup.mode : 'kiosk',
});

/** The cameras chosen in this browser: [{deviceId, label, name, mode}], at least one. */
export function loadCameras() {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? 'null');
    if (Array.isArray(saved)) {
      const setups = saved.filter((setup) => setup && typeof setup === 'object').map(clean).slice(0, MAX_CAMERAS);
      if (setups.length) return setups;
    }
  } catch { /* storage blocked, or not ours */ }
  return [{ ...ONE_CAMERA }];
}

/** The cameras a paired screen uses, from the server's list of its webcams. */
export const fromServer = (cameras) => cameras.filter((camera) => camera.used).map((camera) => clean({
  deviceId: camera.key, label: camera.label, name: camera.name ?? '', mode: camera.mode,
}));

function saveCameras(setups) {
  try {
    localStorage.setItem(KEY, JSON.stringify(setups));
  } catch { /* storage blocked: the choice lasts until the page reloads */ }
}

/**
 * Let whoever is at the kiosk choose its cameras. `inUse` are the cameras running now, with the
 * device each one opened. `screen` is the paired screen's name, if this is one, and
 * `save(choice)` keeps the choice (on the server for a paired screen) and resolves with the
 * cameras to use; if it fails, the dialog stays open with the error. Without it the choice is
 * kept in this browser. Resolves with the cameras to use, or null if cancelled.
 */
export async function chooseCameras(inUse, { screen = null, save = null } = {}) {
  const devices = await listCameras();
  const rows = devices.map((device, i) => cameraRow(device, i, inUse));
  const error = h('p', { class: 'form-error', role: 'alert', hidden: true });
  const ok = h('button', { class: 'btn btn-primary', value: 'ok', disabled: !devices.length }, t('kiosk.cameras.save'));
  const dialog = h('dialog', { class: 'dialog dialog-cameras', 'aria-labelledby': 'cameras-title' },
    h('form', { method: 'dialog' },
      h('div', { class: 'dialog-body' },
        h('h3', { id: 'cameras-title' }, t('kiosk.cameras.title')),
        h('p', { class: 'muted' }, screen ? t('kiosk.cameras.ledeScreen', { name: screen }) : t('kiosk.cameras.lede')),
        devices.length
          ? h('div', { class: 'camera-choices' }, rows.map((row) => row.node))
          : h('p', { class: 'camera-none' }, t('kiosk.cameras.none')),
        h('p', { class: 'field-hint' }, t('kiosk.cameras.note', { max: MAX_CAMERAS })),
        error),
      h('div', { class: 'dialog-actions' },
        // Not a submit button, so Enter in a name field saves rather than cancels.
        h('button', { class: 'btn btn-quiet', type: 'button', onclick: () => dialog.close() }, t('common.cancel')), ok)));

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

  const keep = save ?? ((choice) => {
    saveCameras(choice);
    return choice;
  });
  return new Promise((resolve) => {
    let result = null;
    ok.addEventListener('click', async (event) => {
      event.preventDefault();
      const chosen = rows.filter((row) => row.use.checked);
      if (!chosen.length) {
        error.textContent = t('kiosk.cameras.atLeastOne');
        error.hidden = false;
        return;
      }
      ok.disabled = true;
      try {
        result = await keep(chosen.map((row) => row.value(chosen.length > 1)));
        dialog.close();
      } catch (err) {
        error.textContent = errorText(err);
        error.hidden = false;
      } finally {
        ok.disabled = false;
      }
    });
    dialog.addEventListener('close', () => {
      dialog.remove();
      resolve(result);
    });
    document.body.append(dialog);
    dialog.showModal();
  });
}

/** One webcam in the dialog: use it or not, its name, what it records. */
function cameraRow(device, index, inUse) {
  const current = inUse.find((setup) => setup.deviceId === device.deviceId);
  const fallback = t('kiosk.cameras.defaultName', { n: index + 1 });
  const id = `camera-${index}`;
  const use = h('input', { type: 'checkbox', id: `${id}-use`, checked: Boolean(current) });
  const name = h('input', {
    class: 'input', id: `${id}-name`, maxlength: NAME_MAX, autocomplete: 'off', placeholder: fallback,
    value: current?.name ?? '',
  });
  const mode = h('select', { class: 'select', id: `${id}-mode` },
    MODES.map((value) => h('option', { value, selected: (current?.mode ?? 'kiosk') === value }, t(MODE_KEYS[value]))));
  const node = h('fieldset', { class: 'camera-choice' },
    h('label', { class: 'camera-use', for: `${id}-use` }, use,
      h('span', {}, device.label || fallback)),
    h('label', { class: 'field', for: `${id}-name` }, h('span', { class: 'field-label' }, t('kiosk.cameras.name')), name),
    h('label', { class: 'field', for: `${id}-mode` }, h('span', { class: 'field-label' }, t('kiosk.cameras.records')), mode));
  return {
    node,
    use,
    // With several cameras each needs a name for the access log: "Camera 2" if none was given.
    value: (several) => clean({
      deviceId: device.deviceId,
      label: device.label,
      name: name.value.trim() || (several ? fallback : ''),
      mode: mode.value,
    }),
  };
}
