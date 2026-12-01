// Kiosk controller.
//
// Phases:  idle ──match──▶ result ──timer──▶ idle
//            │  └─unknown×2─▶ unknown ──choose──▶ register ──photos──▶ success ──▶ idle
//            └──────────────── "Register" links ──▶ register
//
// Every phase owns its timers; leaving a phase clears them, so stale timers can never
// navigate away from a screen someone is using.
import { api, buildForm } from '../lib/api.js';
import { Camera } from '../lib/camera.js';
import { $, $$ } from '../lib/dom.js';
import { formatLongDay, formatTime, percent } from '../lib/format.js';
import { startClock } from '../lib/ui.js';
import { keepScreenAwake } from '../lib/wakelock.js';
import { drawSnapshot, FaceOverlay } from './overlay.js';
import { Scanner } from './scanner.js';
import {
  applyType, idleView, registerView, resultView, setFieldError, showFormError, successView, unknownView,
} from './views.js';

const TIMING = {
  resultGranted: 7000,
  resultRefused: 11000,
  unknownIdle: 30000,
  registerIdle: 120000,
  successIdle: 15000,
  cameraRetry: 5000,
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
};

const state = {
  config: {
    app_name: 'FCguestsys',
    location_name: 'Main entrance',
    registration_samples: 5,
    guest_pass_hours: 24,
    require_user_approval: false,
    scan_cooldown_seconds: 15,
  },
  mode: 'auto',
  phase: 'boot',
  unknownStreak: 0,
  timers: [],
  objectUrls: [],
};

const camera = new Camera(els.video, { onLost: (err) => cameraFailed(err) });
const overlay = new FaceOverlay($('#overlay'), els.video, els.stage);
const scanner = new Scanner({
  camera,
  getMode: () => state.mode,
  onResult: handleScan,
  onConnection: showConnection,
});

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
    if (el) el.textContent = `Returning to the start in ${left} s`;
    if (left === 0) goIdle();
  };
  tick();
  state.timers.push(setInterval(tick, 1000));
}

function goIdle() {
  state.unknownStreak = 0;
  overlay.clear();
  enter('idle', idleView());
  setCaption(camera.active ? 'Looking for a face.' : els.caption.textContent);
}

function goResult(result, frame) {
  const refused = !result.access.granted;
  const duration = refused ? TIMING.resultRefused : TIMING.resultGranted;
  const view = resultView(result, { duration });
  enter('result', view);
  drawSnapshot($('[data-slot="snapshot"] canvas', view), frame.blob, result.face.box);
  setCaption(`${result.person.full_name}, matched at ${percent(result.similarity)} on ${formatTime(result.access.at)}.`);
  later(duration, goIdle);
}

function goUnknown() {
  const view = unknownView(state.config);
  enter('unknown', view);
  setCaption('Face found, but not on file.');
  countdownToIdle($('[data-field="timeout"]', view), TIMING.unknownIdle);
}

function goRegister(type) {
  const form = registerView(state.config, type);
  enter('register', form);
  overlay.clear();
  setCaption('Registration. Fill in your details, then look at the camera.');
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

function goSuccess(person, blobs) {
  const photoUrl = blobs[0] ? URL.createObjectURL(blobs[0]) : null;
  const view = successView({ person, samples: blobs.length, photoUrl, config: state.config });
  enter('success', view);
  if (photoUrl) state.objectUrls.push(photoUrl);
  setCaption(`Registered ${person.full_name} with ${blobs.length} photos.`);
  countdownToIdle($('[data-field="timeout"]', view), TIMING.successIdle);
}

/* ============================================================ scan results */

function handleScan(result, frame) {
  if (state.phase !== 'idle') return;

  if (result.status === 'no_face') {
    state.unknownStreak = 0;
    overlay.clear();
    setCaption('Looking for a face.');
    return;
  }

  if (result.status === 'unknown') {
    state.unknownStreak += 1;
    overlay.draw(result.face, 'unknown', 'NOT ON FILE');
    setCaption('Face found. Hold still for a moment.');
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

async function submitRegistration(form) {
  const submit = $('button[type="submit"]', form);
  if (submit.disabled) return;
  showFormError(form, null);

  const fields = Object.fromEntries(new FormData(form)); // disabled (hidden) fields are excluded
  fields.full_name = (fields.full_name ?? '').trim();
  fields.person_type = form.dataset.type;
  setFieldError(form, 'full_name', !fields.full_name);
  if (!fields.full_name) {
    form.elements.full_name.focus();
    return;
  }
  if (!camera.active) {
    showFormError(form, 'The camera is not working, so we cannot take your photos. Please ask reception for help.');
    return;
  }

  enter('capturing');
  setFormDisabled(form, true);
  submit.textContent = 'Taking photos…';
  let blobs = [];
  try {
    blobs = await captureWithProgress(state.config.registration_samples);
    if (!blobs.length) throw new Error('The camera did not return any photos. Please try again.');
    submit.textContent = 'Saving…';
    setCaption('Saving your profile.');
    const result = await api.postForm('/api/kiosk/register', buildForm(fields, blobs));
    goSuccess(result.person, blobs);
  } catch (err) {
    let message = err.message;
    if (err.status === 409 && /already registered/i.test(message)) {
      message = `${message} If that is you, press Cancel and look at the camera to sign in.`;
    } else if (err.status === 422 && /face/i.test(message)) {
      message = 'We could not see your face clearly in the photos. Face the camera in good light and try again.';
    }
    state.phase = 'register';
    setFormDisabled(form, false);
    submit.textContent = 'Take photos and register';
    showFormError(form, message);
    setCaption('Registration. Fill in your details, then look at the camera.');
    later(TIMING.registerIdle, goIdle);
  } finally {
    els.capture.hidden = true;
  }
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
  setCaption('Taking photos. Turn your head slightly between photos.');
  await new Promise((r) => setTimeout(r, 700)); // a moment to look at the camera
  return camera.captureSeries(count, { interval: 450, onProgress: update });
}

/* ================================================================== camera */

async function startCamera() {
  els.cameraError.hidden = true;
  els.stage.classList.remove('no-video');
  setCameraState('Starting', null);
  try {
    await camera.start();
    setCameraState('Live', 'live');
    if (state.phase === 'idle') setCaption('Looking for a face.');
  } catch (err) {
    cameraFailed(err);
  }
}

function cameraFailed(err) {
  els.stage.classList.add('no-video');
  overlay.clear();
  setCameraState('Unavailable', 'error');
  els.cameraErrorText.textContent = err.message;
  els.cameraError.hidden = false;
  setCaption('The camera is not available. Reception can help you sign in.');
  // Temporary problems (unplugged, busy) are retried automatically; permission problems are not.
  if (['lost', 'busy', 'missing', 'unknown'].includes(err.code)) {
    setTimeout(() => { if (!camera.active) startCamera(); }, TIMING.cameraRetry);
  }
}

function setCameraState(text, tone) {
  els.cameraState.textContent = text;
  if (tone) els.cameraDot.dataset.tone = tone;
  else delete els.cameraDot.dataset.tone;
}

const setCaption = (text) => { els.caption.textContent = text; };

/* ============================================================== connection */

function showConnection({ state: status, latency, retryIn }) {
  els.connection.dataset.state = status;
  if (status === 'ok') els.connectionText.textContent = `Server connected · ${latency} ms`;
  else if (status === 'retrying') els.connectionText.textContent = `Server not answering · retrying in ${Math.round(retryIn / 1000)} s`;
  else els.connectionText.textContent = `Server offline · retrying every ${Math.round(retryIn / 1000)} s`;
  if (status !== 'ok' && state.phase === 'idle') setCaption('Waiting for the server. Scanning resumes on its own.');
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

/* ================================================================== config */

async function loadConfig(attempt = 0) {
  try {
    state.config = { ...state.config, ...(await api.get('/api/kiosk/config')) };
    $$('[data-config]').forEach((el) => { el.textContent = state.config[el.dataset.config] ?? el.textContent; });
    document.title = `Sign in · ${state.config.location_name}`;
  } catch {
    // Keep the defaults and try again; the scanner works without config.
    setTimeout(() => loadConfig(attempt + 1), Math.min(30000, 2000 * 2 ** attempt));
  }
}

/* ==================================================================== boot */

function bindPanelActions() {
  const actions = {
    'register-guest': () => goRegister('guest'),
    'register-user': () => goRegister('user'),
    retry: goIdle,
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

function init() {
  const clock = $('#clock');
  const date = $('#date');
  startClock((now) => {
    clock.textContent = formatTime(now);
    date.textContent = formatLongDay(now);
  });
  setupMode();
  bindPanelActions();
  $('#camera-retry').addEventListener('click', startCamera);
  navigator.mediaDevices?.addEventListener?.('devicechange', () => { if (!camera.active) startCamera(); });
  window.addEventListener('resize', () => { if (state.phase === 'idle') overlay.clear(); });
  keepScreenAwake();

  loadConfig();
  goIdle();
  scanner.start();
  startCamera();
}

init();
