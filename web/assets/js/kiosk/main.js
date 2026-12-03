// Kiosk controller.
//
// Phases:  idle ──match──▶ result ──timer──▶ idle
//            │  └─unknown×2─▶ unknown ──choose──▶ register ──photos──▶ success ──▶ idle
//            └──────────────── "Register" links ──▶ register
//
// Every phase owns its timers; leaving a phase clears them, so stale timers can never
// navigate away from a screen someone is using.
//
// Status texts (caption, camera state, connection) are kept as message keys, so a language
// switch can re-render them instead of leaving stale text behind.
import { api, buildForm } from '../lib/api.js';
import { Camera } from '../lib/camera.js';
import { $, $$ } from '../lib/dom.js';
import { formatLongDay, formatTime, percent } from '../lib/format.js';
import {
  applyServerDefault, errorText, getLanguage, initLanguage, languageSwitch, onLanguageChange, t,
} from '../lib/i18n.js';
import { startClock } from '../lib/ui.js';
import { keepScreenAwake } from '../lib/wakelock.js';
import { drawSnapshot, FaceOverlay } from './overlay.js';
import { Scanner } from './scanner.js';
import { FaceTracker } from './tracker.js';
import {
  applyType, capturePhotoUrl, chosenRole, idleView, lockedView, photoSource, registerView, renderSite, resultView,
  setFieldError, showFormError, successView, unknownView,
} from './views.js';

const TIMING = {
  resultGranted: 7000,
  resultRefused: 11000,
  unknownIdle: 30000,
  registerIdle: 120000,
  successIdle: 15000,
  cameraRetry: 5000,
  statusPoll: 20000,
};
const UNKNOWN_CONFIRMATIONS = 2; // consecutive unknown frames before offering registration
const MODES = ['auto', 'in', 'out'];

const els = {
  panel: $('#panel'),
  stage: $('#stage'),
  video: $('#video'),
  caption: $('#caption'),
  cameraDot: $('#camera-dot'),
  cameraState: $('#camera-state'),
  capture: $('#capture'),
  captureDone: $('#capture-done'),
  captureTotal: $('#capture-total'),
  captureBar: $('#capture-bar'),
  cameraError: $('#camera-error'),
  cameraErrorText: $('#camera-error-text'),
  connection: $('#connection'),
  connectionText: $('#connection-text'),
  location: $('#location'),
  openNote: $('#open-note'),
};

const state = {
  config: {
    app_name: '8806 Workshop',
    team_number: '8806',
    team_name: 'OLPDL',
    location_name: 'Our Lady of Providence High School · Robotics workshop',
    location_name_zh: '崇光高中 · 機器人工作室',
    default_language: 'auto',
    closing_time: '21:00',
    require_mentor: true,
    registration_samples: 5,
    guest_pass_hours: 24,
    require_user_approval: false,
    scan_cooldown_seconds: 15,
    unknown_retention_days: 30,
  },
  mode: 'auto',
  phase: 'boot',
  unknownStreak: 0,
  capture: null, // the unrecognised face the server saved for this visitor
  timers: [],
  objectUrls: [],
  site: null, // who is in the workshop: from /api/kiosk/status and every scan
  // Last status messages as [key, vars], re-rendered on language change.
  caption: ['kiosk.caption.starting', {}],
  cameraState: ['kiosk.cameraStarting', {}],
  cameraError: null,
  connection: null,
};

const camera = new Camera(els.video, { onLost: (err) => cameraFailed(err) });
const overlay = new FaceOverlay($('#overlay'), els.video, els.stage);
const scanner = new Scanner({
  camera,
  getMode: () => state.mode,
  // Save the face on the scan that brings up "guest or team member?" (not on a passer-by).
  getCapture: () => state.unknownStreak + 1 >= UNKNOWN_CONFIRMATIONS,
  onResult: handleScan,
  onConnection: showConnection,
  onLocked: () => lock(),
});
// Keeps the box on the face between scans, in every phase while the camera is on.
const tracker = new FaceTracker({ camera, onDetection: (detection, at) => overlay.track(detection, at) });

/* =================================================================== phases */

function enter(phase, view) {
  state.timers.forEach(clearTimeout);
  state.timers.forEach(clearInterval);
  state.timers = [];
  state.objectUrls.forEach((url) => URL.revokeObjectURL(url));
  state.objectUrls = [];
  state.phase = phase;
  if (phase === 'idle') scanner.resume();
  else scanner.pause();
  if (view) els.panel.replaceChildren(view);
}

const later = (ms, fn) => state.timers.push(setTimeout(fn, ms));

/** Show "Returning to the start in 28 s" in `el` and go idle when it reaches zero. */
function countdownToIdle(el, ms) {
  const ends = Date.now() + ms;
  const tick = () => {
    const left = Math.max(0, Math.ceil((ends - Date.now()) / 1000));
    if (el) el.textContent = t('kiosk.returning', { s: left });
    if (left === 0) goIdle();
  };
  tick();
  state.timers.push(setInterval(tick, 1000));
}

function goIdle() {
  state.unknownStreak = 0;
  state.capture = null;
  overlay.clear();
  enter('idle', idleView(state.config, state.site));
  if (camera.active) setCaption('kiosk.caption.looking');
}

function goResult(result, frame) {
  if (result.site) state.site = result.site;
  const refused = !result.access.granted;
  const duration = refused ? TIMING.resultRefused : TIMING.resultGranted;
  const view = resultView(result, { duration });
  enter('result', view);
  drawSnapshot($('[data-slot="snapshot"] canvas', view), frame.blob, result.face.box);
  setCaption('kiosk.caption.matched', {
    name: result.person.full_name,
    percent: percent(result.similarity),
    time: formatTime(result.access.at),
  });
  later(duration, goIdle);
}

function goUnknown() {
  const view = unknownView(state.config, state.capture);
  enter('unknown', view);
  setCaption('kiosk.caption.notOnFile');
  countdownToIdle($('[data-field="timeout"]', view), TIMING.unknownIdle);
}

function goRegister(type) {
  const form = registerView(state.config, type, state.capture);
  enter('register', form);
  overlay.clear();
  setCaption('kiosk.caption.registering');
  const keepAlive = () => {
    state.timers.forEach(clearTimeout);
    state.timers = [];
    later(TIMING.registerIdle, goIdle);
  };
  form.addEventListener('input', (event) => {
    keepAlive();
    if (event.target.name === 'full_name' && event.target.value.trim()) setFieldError(form, 'full_name', false);
  });
  form.addEventListener('click', (event) => {
    const tab = event.target.closest('.type-tabs button');
    if (tab) applyType(form, state.config, tab.dataset.type);
  });
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    submitRegistration(form);
  });
  keepAlive();
  form.elements.full_name.focus({ preventScroll: true });
}

function goSuccess(person, blobs, { savedPhotoUrl = null, samples = blobs.length, access = null } = {}) {
  const photoUrl = savedPhotoUrl ?? (blobs[0] ? URL.createObjectURL(blobs[0]) : null);
  const view = successView({ person, samples, photoUrl, config: state.config, access });
  enter('success', view);
  if (photoUrl && !savedPhotoUrl) state.objectUrls.push(photoUrl);
  setCaption('kiosk.caption.registered', { name: person.full_name, count: samples });
  countdownToIdle($('[data-field="timeout"]', view), TIMING.successIdle);
}

/* ============================================================ scan results */

function handleScan(result, frame) {
  if (state.phase !== 'idle') return;

  if (result.status === 'no_face') {
    state.unknownStreak = 0;
    overlay.clear();
    setCaption('kiosk.caption.looking');
    return;
  }

  if (result.status === 'unknown') {
    state.unknownStreak += 1;
    if (result.capture) state.capture = result.capture;
    overlay.draw(result.face, 'unknown', t('kiosk.labelUnknown'));
    setCaption('kiosk.caption.holdStill');
    if (state.unknownStreak >= UNKNOWN_CONFIRMATIONS) goUnknown();
    return;
  }

  state.unknownStreak = 0;
  const { person, access, similarity } = result;
  const label = `${person.full_name.toUpperCase()} · ${percent(similarity)}`;
  overlay.draw(result.face, access.granted ? 'granted' : 'refused', label);
  goResult(result, frame);
}

/* ============================================================ registration */

function registrationErrorText(err) {
  if (err.code === 'face_registered') return t('kiosk.register.alreadyYou', { message: errorText(err) });
  if (err.code === 'no_face') return t('kiosk.register.unclear');
  return errorText(err);
}

async function submitRegistration(form) {
  const submit = $('button[type="submit"]', form);
  if (submit.disabled) return;
  showFormError(form, null);

  const fields = Object.fromEntries(new FormData(form)); // disabled (hidden) fields are excluded
  fields.full_name = (fields.full_name ?? '').trim();
  fields.person_type = form.dataset.type;
  fields.role = chosenRole(form);
  setFieldError(form, 'full_name', !fields.full_name);
  if (!fields.full_name) {
    form.elements.full_name.focus();
    return;
  }
  if (state.capture && photoSource(form) === 'saved') {
    await registerSavedFace(form, fields);
    return;
  }
  if (!camera.active) {
    showFormError(form, t('kiosk.register.cameraDown'));
    return;
  }

  enter('capturing');
  setFormDisabled(form, true);
  submit.textContent = t('kiosk.register.taking');
  try {
    const blobs = await captureWithProgress(state.config.registration_samples);
    if (!blobs.length) {
      backToForm(form, t('kiosk.register.noPhotos'));
      return;
    }
    submit.textContent = t('kiosk.register.saving');
    setCaption('kiosk.caption.saving');
    const result = await api.postForm('/api/kiosk/register', buildForm(fields, blobs));
    goSuccess(result.person, blobs);
  } catch (err) {
    backToForm(form, registrationErrorText(err));
  } finally {
    els.capture.hidden = true;
  }
}

/** Register with the face saved at "guest or team member?": no camera needed. */
async function registerSavedFace(form, fields) {
  const submit = $('button[type="submit"]', form);
  enter('capturing');
  setFormDisabled(form, true);
  submit.textContent = t('kiosk.register.saving');
  setCaption('kiosk.caption.saving');
  try {
    const capture = state.capture;
    const result = await api.postForm('/api/kiosk/register', buildForm({ ...fields, capture_token: capture.token }, []));
    goSuccess(result.person, [], { savedPhotoUrl: capturePhotoUrl(capture), samples: result.samples_saved, access: result.access });
  } catch (err) {
    backToForm(form, registrationErrorText(err));
    submit.textContent = t('kiosk.register.submitSaved');
  }
}

function backToForm(form, message) {
  state.phase = 'register';
  setFormDisabled(form, false);
  $('button[type="submit"]', form).textContent = t('kiosk.register.submit');
  showFormError(form, message);
  setCaption('kiosk.caption.registering');
  later(TIMING.registerIdle, goIdle);
}

function setFormDisabled(form, disabled) {
  $$('button, input', form).forEach((el) => {
    if (el.closest('[data-for]')?.hidden) return; // hidden fields stay disabled
    el.disabled = disabled;
  });
}

async function captureWithProgress(count) {
  els.captureTotal.textContent = String(count);
  els.captureBar.replaceChildren(...Array.from({ length: count }, () => document.createElement('li')));
  const update = (done) => {
    els.captureDone.textContent = String(done);
    [...els.captureBar.children].forEach((li, i) => li.classList.toggle('done', i < done));
  };
  update(0);
  els.capture.hidden = false;
  setCaption('kiosk.caption.capturing');
  await new Promise((r) => setTimeout(r, 700)); // a moment to look at the camera
  return camera.captureSeries(count, { interval: 450, onProgress: update });
}

/* ================================================================== camera */

async function startCamera() {
  els.cameraError.hidden = true;
  els.stage.classList.remove('no-video');
  state.cameraError = null;
  setCameraState('kiosk.cameraStarting', null);
  try {
    await camera.start();
    setCameraState('kiosk.cameraLive', 'live');
    if (state.phase === 'idle') setCaption('kiosk.caption.looking');
  } catch (err) {
    cameraFailed(err);
  }
}

function cameraFailed(err) {
  els.stage.classList.add('no-video');
  overlay.reset();
  setCameraState('kiosk.cameraUnavailable', 'error');
  state.cameraError = err.code ?? 'unknown';
  renderCameraError();
  els.cameraError.hidden = false;
  setCaption('kiosk.caption.cameraDown');
  // Temporary problems (unplugged, busy) are retried automatically; permission problems are not.
  if (['lost', 'busy', 'missing', 'unknown'].includes(err.code)) {
    setTimeout(() => { if (!camera.active) startCamera(); }, TIMING.cameraRetry);
  }
}

const renderCameraError = () => {
  if (state.cameraError) els.cameraErrorText.textContent = t(`camera.errors.${state.cameraError}`);
};

function setCameraState(key, tone) {
  state.cameraState = [key, {}];
  els.cameraState.textContent = t(key);
  if (tone) els.cameraDot.dataset.tone = tone;
  else delete els.cameraDot.dataset.tone;
}

function setCaption(key, vars = {}) {
  state.caption = [key, vars];
  els.caption.textContent = t(key, vars);
}

/* ============================================================== connection */

function showConnection(status) {
  state.connection = status;
  renderConnection();
  if (status.state !== 'ok' && state.phase === 'idle') setCaption('kiosk.caption.waitingServer');
}

function renderConnection() {
  const status = state.connection;
  if (!status) return;
  const s = Math.round((status.retryIn ?? 0) / 1000);
  els.connection.dataset.state = status.state;
  els.connectionText.textContent = {
    ok: () => t('kiosk.connected', { ms: status.latency }),
    retrying: () => t('kiosk.retrying', { s }),
    offline: () => t('kiosk.offline', { s }),
  }[status.state]();
}

/* ===================================================================== mode */

function setupMode() {
  const buttons = $$('#mode button');
  const select = (mode, persist = true) => {
    state.mode = mode;
    buttons.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.mode === mode)));
    if (persist) {
      try { localStorage.setItem('fc.kiosk.mode', mode); } catch { /* storage blocked */ }
    }
  };
  buttons.forEach((b) => b.addEventListener('click', () => select(b.dataset.mode)));

  // A dedicated door can be pinned with /?mode=in or /?mode=out.
  const fromUrl = new URLSearchParams(location.search).get('mode');
  let saved = null;
  try { saved = localStorage.getItem('fc.kiosk.mode'); } catch { /* storage blocked */ }
  if (MODES.includes(fromUrl)) select(fromUrl, false);
  else select(MODES.includes(saved) ? saved : 'auto', false);
}

/* ========================================================== workshop status */

async function pollStatus() {
  try {
    state.site = await api.get('/api/kiosk/status', null, { timeout: 8000 });
    if (state.phase === 'idle') renderSite(els.panel, state.site);
  } catch { /* the scan loop reports connection problems */ }
}

function renderLocation() {
  const { location_name: en, location_name_zh: zh } = state.config;
  els.location.textContent = getLanguage() === 'zh-Hant' && zh ? zh : en;
}

/** "Open until 21:00", or "Closed at 21:00" once closing time has passed (local time). */
function renderOpenNote(now = new Date()) {
  const closing = state.config.closing_time;
  const current = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
  const closed = current >= closing;
  els.openNote.textContent = t(closed ? 'kiosk.closedAt' : 'kiosk.openUntil', { time: closing });
  els.openNote.toggleAttribute('data-closed', closed);
}

/* ================================================================ language */

function onLanguage() {
  // Static text (data-i18n) is already re-translated; refresh everything built from keys.
  renderLocation();
  renderOpenNote();
  document.title = t('kiosk.pageTitle', { location: els.location.textContent });
  const [captionKey, captionVars] = state.caption;
  els.caption.textContent = t(captionKey, captionVars);
  els.cameraState.textContent = t(state.cameraState[0]);
  renderCameraError();
  renderConnection();

  if (state.phase === 'locked') {
    enter('locked', lockedView());
  } else if (state.phase === 'register') {
    const form = $('form', els.panel);
    applyType(form, state.config, form.dataset.type); // keeps what was typed
  } else if (state.phase !== 'capturing') {
    goIdle(); // other screens are short-lived; start over in the new language
  }
}

/* ================================================================== config */

async function loadConfig(attempt = 0) {
  try {
    state.config = { ...state.config, ...(await api.get('/api/kiosk/config')) };
    $$('[data-config]').forEach((el) => { el.textContent = state.config[el.dataset.config] ?? el.textContent; });
    renderLocation();
    renderOpenNote();
    document.title = t('kiosk.pageTitle', { location: els.location.textContent });
    applyServerDefault(state.config.default_language);
  } catch {
    // Keep the defaults and try again; the scanner works without config.
    setTimeout(() => loadConfig(attempt + 1), Math.min(30000, 2000 * 2 ** attempt));
  }
}

/* ============================================================ kiosk access */

/**
 * Whether this browser may run the kiosk. With FC_KIOSK_ACCESS=paired the server answers only
 * screens an admin paired (a cookie), so the camera is never started anywhere else.
 */
async function allowed() {
  try {
    const started = performance.now();
    const access = await api.get('/api/kiosk/access', null, { timeout: 8000 });
    showConnection({ state: 'ok', latency: Math.round(performance.now() - started) });
    return access.allowed;
  } catch {
    return true; // offline or an older server: let the scan loop report the connection
  }
}

function lock() {
  if (state.phase === 'locked') return;
  scanner.stop();
  tracker.stop();
  camera.stop();
  overlay.clear();
  enter('locked', lockedView());
  setCaption('kiosk.caption.locked');
  setCameraState('kiosk.cameraOff', 'error');
}

async function recheck() {
  if (await allowed()) location.reload();
}

/* ==================================================================== boot */

function bindPanelActions() {
  const actions = {
    'register-guest': () => goRegister('guest'),
    'register-user': () => goRegister('user'),
    retry: goIdle,
    recheck,
    done: goIdle,
    cancel: goIdle,
  };
  // One delegated listener survives every view swap.
  els.panel.addEventListener('click', (event) => {
    const button = event.target.closest('[data-action]');
    if (!button || button.disabled) return;
    actions[button.dataset.action]?.();
  });
}

async function init() {
  initLanguage();
  $('#lang-slot').replaceWith(languageSwitch());
  onLanguageChange(onLanguage);
  setCaption('kiosk.caption.starting');

  const clock = $('#clock');
  const date = $('#date');
  startClock((now) => {
    clock.textContent = formatTime(now);
    date.textContent = formatLongDay(now);
    renderOpenNote(now);
  });
  renderLocation();
  setupMode();
  bindPanelActions();
  $('#camera-retry').addEventListener('click', startCamera);
  navigator.mediaDevices?.addEventListener?.('devicechange', () => { if (!camera.active) startCamera(); });
  keepScreenAwake();

  loadConfig();
  if (!(await allowed())) {
    lock();
    return;
  }
  goIdle();
  scanner.start();
  tracker.start();
  startCamera();
  pollStatus();
  setInterval(() => { if (!document.hidden) pollStatus(); }, TIMING.statusPoll);
}

init();
