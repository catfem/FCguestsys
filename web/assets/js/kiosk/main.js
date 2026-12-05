// Kiosk controller.
//
// Phases:  live ──"I'm on the team" / "I'm visiting"──▶ register ──photos──▶ success ──▶ live
//
// Several people can register in one round: everyone new in view ("We're on the team" under
// the group list), or "Register someone else" after a registration. Each gets the form in turn,
// with their own saved photo and the details a group shares carried over; the round ends on a
// summary (phase "summary") listing everyone registered.
//
// In the live phase the camera signs in everyone in view, several people at a time, without
// anyone touching the screen. The panel shows a card for each recognised face (and for a
// stranger who stays, an offer to register); a card goes as soon as its face leaves the camera.
// tracks.js follows the faces; this file turns them into cards.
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
import { FaceTracks } from './tracks.js';
import {
  applyType, batchDoneView, capturePhotoUrl, chosenRole, groupView, idleView, lockedView, photoSource, registerView,
  renderSite, resultView, setFieldError, sharedFields, showFormError, spoofView, successView, unknownView,
} from './views.js';

const TIMING = {
  registerIdle: 120000,
  successIdle: 15000,
  groupIdle: 30000,
  cameraRetry: 5000,
  statusPoll: 20000,
};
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
    registration_samples: 5,
    guest_pass_hours: 24,
    require_user_approval: false,
    scan_cooldown_seconds: 15,
    unknown_retention_days: 30,
  },
  mode: 'auto',
  phase: 'boot',
  liveKey: null, // what the panel shows in the live phase, so it is only rebuilt on a change
  capture: null, // the unrecognised face the server saved for the person registering
  // A registration round (one person, or several one after another); reset when going live.
  registered: [], // {person, access, samples, photo: Blob|null, token}, in order
  marks: [], // 'done' or 'skipped' for each person so far, for the "Person 2 of 4" strip
  shared: null, // {user, guest}: details the next person probably shares
  batch: null, // {type, queue: [capture|null]}: the people still to come
  registerCaption: ['kiosk.caption.registering', {}],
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
const SCAN_WIDTH = 960; // px: wider finds faces farther away
const tracks = new FaceTracks({
  onChange: () => renderLive(),
  onMove: () => overlay.wake(),
  // Scans send frames this wide, or the camera's width if it is narrower (never upscaled).
  scanWidth: () => Math.min(SCAN_WIDTH, els.video.videoWidth || SCAN_WIDTH),
});
const overlay = new FaceOverlay($('#overlay'), els.video, els.stage, { tracks, describe });
const scanner = new Scanner({
  camera,
  getMode: () => state.mode,
  width: SCAN_WIDTH,
  // Save an unknown face once it has been seen clearly a few times (see tracks.js).
  getCapture: () => tracks.wantsCapture(),
  isEmpty: () => tracks.empty(),
  isUrgent: () => tracks.urgent(),
  onResult: handleScan,
  onConnection: showConnection,
  onLocked: () => lock(),
});
// Keeps the boxes on the faces between scans, in every phase while the camera is on.
const tracker = new FaceTracker({
  camera,
  onDetection: (detection, at) => {
    tracks.detected(detection, at);
    if (tracks.urgent()) scanner.wake(); // someone new: scan now, not at the next turn
  },
});

/* =================================================================== phases */

function enter(phase, view) {
  state.timers.forEach(clearTimeout);
  state.timers.forEach(clearInterval);
  state.timers = [];
  state.objectUrls.forEach((url) => URL.revokeObjectURL(url));
  state.objectUrls = [];
  state.phase = phase;
  if (phase === 'live') scanner.resume();
  else scanner.pause();
  if (view) els.panel.replaceChildren(view);
  overlay.wake(); // names on the boxes only show in the live phase
}

const later = (ms, fn) => state.timers.push(setTimeout(fn, ms));

/** Show "Returning to the start in 28 s" in `el` and go back to live when it reaches zero. */
function countdownToLive(el, ms) {
  const ends = Date.now() + ms;
  const tick = () => {
    const left = Math.max(0, Math.ceil((ends - Date.now()) / 1000));
    if (el) el.textContent = t('kiosk.returning', { s: left });
    if (left === 0) goLive();
  };
  tick();
  state.timers.push(setInterval(tick, 1000));
}

function goLive() {
  Object.assign(state, { capture: null, registered: [], marks: [], shared: null, batch: null });
  state.liveKey = null;
  enter('live');
  renderLive();
}

/* ============================================================= live panel */

const cardKey = (track) => (track.result
  ? `${track.id}:${track.result.person.id}:${track.result.access.at}:${track.result.access.granted}`
  : `${track.id}:?:${track.capture?.token ?? ''}:${track.spoof}`);

/** Build the panel from the faces in view: the start screen, one card, or a list. */
function renderLive() {
  if (state.phase !== 'live') return;
  const cards = tracks.cards();
  if (camera.active) setCaption(...liveCaption(cards));
  const key = [getLanguage(), ...cards.map(cardKey)].join('|');
  if (key === state.liveKey) return;
  state.liveKey = key;

  let view;
  if (!cards.length) view = idleView(state.config, state.site);
  else if (cards.length > 1) view = groupView(cards);
  else if (cards[0].result) view = resultView(cards[0].result);
  else if (cards[0].spoof) view = spoofView();
  else view = unknownView(state.config, cards[0].capture);
  if (cards.length === 1) view.dataset.track = cards[0].id;
  els.panel.replaceChildren(view);

  for (const card of cards) {
    if (!card.frame) continue;
    const slot = cards.length === 1 ? view : $(`[data-track="${card.id}"]`, view);
    drawSnapshot($('canvas', slot), card.frame.blob, card.frame.box);
  }
}

function liveCaption(cards) {
  if (!cards.length) {
    if (tracks.visible().length) return ['kiosk.caption.holdStill'];
    return [tracks.far() ? 'kiosk.caption.closer' : 'kiosk.caption.looking'];
  }
  if (cards.length > 1) return ['kiosk.caption.group', { count: cards.length }];
  const { result } = cards[0];
  if (!result) return [cards[0].spoof ? 'kiosk.caption.spoof' : 'kiosk.caption.notOnFile'];
  return ['kiosk.caption.matched', {
    name: result.person.full_name,
    percent: percent(result.similarity),
    time: formatTime(result.access.at),
  }];
}

/** Tone and label of a face's box. */
function describe(track) {
  if (state.phase !== 'live') return { tone: 'neutral', label: '' };
  const { result } = track;
  if (result) {
    return {
      tone: result.access.granted ? 'granted' : 'refused',
      label: `${result.person.full_name.toUpperCase()} · ${percent(result.similarity)}`,
    };
  }
  if (track.spoof) return { tone: 'refused', label: t('kiosk.labelSpoof') };
  // Not known yet is not "unknown": a passer-by caught turned away is often named a moment later.
  if (track.stranger) return { tone: 'unknown', label: t('kiosk.labelUnknown') };
  return { tone: 'neutral', label: '' };
}

/* ============================================================ other phases */

function goRegister(type, capture = null) {
  state.capture = capture;
  const batch = state.batch && {
    marks: [...state.marks, 'current', ...state.batch.queue.map(() => 'todo')],
    last: lastOutcome(),
    shared: state.shared,
  };
  const form = registerView(state.config, type, state.capture, batch);
  enter('register', form);
  state.registerCaption = batch
    ? ['kiosk.caption.registeringGroup', { position: state.marks.length + 1, total: batch.marks.length }]
    : ['kiosk.caption.registering', {}];
  setCaption(...state.registerCaption);
  const keepAlive = () => {
    state.timers.forEach(clearTimeout);
    state.timers = [];
    later(TIMING.registerIdle, endRegistration);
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

function goSuccess(entry) {
  const { person, samples, access } = entry;
  const photoUrl = entry.photo ? URL.createObjectURL(entry.photo) : null;
  const view = successView({ person, samples, photoUrl, config: state.config, access });
  enter('success', view);
  if (photoUrl) state.objectUrls.push(photoUrl);
  setCaption('kiosk.caption.registered', { name: person.full_name, count: samples });
  countdownToLive($('[data-field="timeout"]', view), TIMING.successIdle);
}

/* ===================================================== group registration */

/** Start a round for everyone new in view: their saved faces, in the order of their cards. */
function startBatch(type) {
  const strangers = tracks.cards().filter((card) => !card.result);
  state.batch = { type, queue: strangers.map((card) => card.capture ?? null) };
  nextInBatch();
}

/**
 * "Register someone else": the strangers still in view whose saved face nobody has used yet,
 * or else one more person with new photos.
 */
function registerAnother() {
  const used = new Set(state.registered.map((entry) => entry.token).filter(Boolean));
  const waiting = tracks.cards()
    .filter((card) => !card.result && card.capture && !used.has(card.capture.token))
    .map((card) => card.capture);
  const type = state.registered.at(-1)?.person.person_type ?? 'user';
  state.batch = { type, queue: waiting.length ? waiting : [null] };
  nextInBatch();
}

function nextInBatch() {
  if (!state.batch?.queue.length) {
    endRegistration();
    return;
  }
  goRegister(state.batch.type, state.batch.queue.shift());
}

function skipInBatch() {
  if (!state.batch) return;
  state.marks.push('skipped');
  nextInBatch();
}

/** What happened to the previous person in the round, for the next form. */
function lastOutcome() {
  const mark = state.marks.at(-1);
  if (mark === 'skipped') return { skipped: true };
  if (mark === 'done') return { name: state.registered.at(-1).person.full_name };
  return null;
}

/** Cancel, a timeout or the last person: show who was registered, or go back to the camera. */
function endRegistration() {
  state.batch = null;
  const skipped = state.marks.includes('skipped');
  if (!state.registered.length) goLive();
  else if (state.registered.length === 1 && !skipped) goSuccess(state.registered[0]);
  else showBatchDone();
}

function showBatchDone() {
  const photos = state.registered.map((entry) => (entry.photo ? URL.createObjectURL(entry.photo) : null));
  const skipped = state.marks.filter((mark) => mark === 'skipped').length;
  const view = batchDoneView(state.registered, photos, skipped);
  enter('summary', view);
  state.objectUrls.push(...photos.filter(Boolean));
  setCaption('kiosk.caption.groupRegistered', { count: state.registered.length });
  countdownToLive($('[data-field="timeout"]', view), TIMING.groupIdle);
}

/** A registration went through: next person in the round, or the success screen. */
function registered(fields, result, { photo = null, samples = 0, token = null } = {}) {
  const entry = { person: result.person, access: result.access ?? null, samples, photo, token };
  if (token) tracks.forgetCapture(token);
  state.registered.push(entry);
  state.marks.push('done');
  state.shared = { ...state.shared, [fields.person_type]: sharedFields(fields, result.person.full_name) };
  if (state.batch) {
    state.batch.type = fields.person_type; // the next person probably registers the same way
    nextInBatch();
  } else {
    goSuccess(entry);
  }
}

/** The saved face as a file, kept for the summary: the server forgets it once it is registered. */
async function savedPhoto(capture) {
  try {
    const response = await fetch(capturePhotoUrl(capture), { cache: 'no-store', signal: AbortSignal.timeout(5000) });
    return response.ok ? await response.blob() : null;
  } catch {
    return null;
  }
}

/* ============================================================ scan results */

function handleScan(result, frame) {
  if (state.phase !== 'live') return;
  if (result.site) { state.site = result.site; renderOpenNote(); }
  // `faces` lists everyone in the frame; an older server only describes the largest face.
  const faces = result.faces ?? (result.face ? [result] : []);
  tracks.scanned(faces, frame);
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
    registered(fields, result, { photo: blobs[0], samples: result.samples_saved ?? blobs.length });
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
    const photo = await savedPhoto(capture);
    const result = await api.postForm('/api/kiosk/register', buildForm({ ...fields, capture_token: capture.token }, []));
    registered(fields, result, { photo, samples: result.samples_saved, token: capture.token });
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
  setCaption(...state.registerCaption);
  later(TIMING.registerIdle, endRegistration);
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
    if (state.phase === 'live') setCaption('kiosk.caption.looking');
  } catch (err) {
    cameraFailed(err);
  }
}

function cameraFailed(err) {
  els.stage.classList.add('no-video');
  tracks.clear();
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
  if (status.state !== 'ok' && state.phase === 'live') setCaption('kiosk.caption.waitingServer');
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
    renderOpenNote();
    if (state.phase === 'live' && !tracks.cards().length) renderSite(els.panel, state.site);
  } catch { /* the scan loop reports connection problems */ }
}

function renderLocation() {
  const { location_name: en, location_name_zh: zh } = state.config;
  els.location.textContent = getLanguage() === 'zh-Hant' && zh ? zh : en;
}

/** Minutes since 06:00: a workshop day runs from 06:00 to 06:00 the next morning. */
const minutesIntoDay = (hours, minutes) => (((hours - 6) * 60 + minutes) % 1440 + 1440) % 1440;

/**
 * "Open until midnight". Past closing time the workshop stays open while anyone is in ("Open
 * until everyone leaves"; the mentors still there get a notice on their phone) and is closed
 * only once the last person has signed out. Like the server, a closing time before 06:00
 * (00:00 by default) ends the evening before it.
 */
function renderOpenNote(now = new Date()) {
  const closing = state.config.closing_time;
  const [ch, cm] = closing.split(':').map(Number);
  const past = state.site?.past_closing ?? (minutesIntoDay(now.getHours(), now.getMinutes()) >= minutesIntoDay(ch, cm));
  const site = state.site;
  const inside = site ? site.students_inside + site.mentors_inside + site.guests_inside : 0;
  const key = !past ? (closing === '00:00' ? 'kiosk.openUntilMidnight' : 'kiosk.openUntil')
    : inside > 0 ? 'kiosk.openLate' : 'kiosk.closed';
  els.openNote.textContent = t(key, { time: closing });
  els.openNote.toggleAttribute('data-closed', key === 'kiosk.closed');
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
    setCaption(...state.registerCaption);
  } else if (state.phase === 'success') {
    goSuccess(state.registered.at(-1));
  } else if (state.phase === 'summary') {
    showBatchDone();
  } else if (state.phase !== 'capturing') {
    goLive(); // the cards are rebuilt in the new language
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
  tracks.clear();
  overlay.reset();
  enter('locked', lockedView());
  setCaption('kiosk.caption.locked');
  setCameraState('kiosk.cameraOff', 'error');
}

async function recheck() {
  if (await allowed()) location.reload();
}

/* ==================================================================== boot */

function bindPanelActions() {
  // Buttons on a face's card act on that face.
  const trackOf = (button) => tracks.get(Number(button.closest('[data-track]')?.dataset.track));
  const actions = {
    'register-guest': (button) => goRegister('guest', trackOf(button)?.capture ?? null),
    'register-user': (button) => goRegister('user', trackOf(button)?.capture ?? null),
    // "Scan again" on a stranger's card; "Continue" after registering.
    retry: (button) => (trackOf(button) ? tracks.rescan(trackOf(button).id) : goLive()),
    // "Done" on a person's card hides it while they stay.
    done: (button) => (trackOf(button) ? tracks.dismiss(trackOf(button).id) : goLive()),
    recheck,
    cancel: endRegistration,
    // Several people registering one after another.
    'batch-user': () => startBatch('user'),
    'batch-guest': () => startBatch('guest'),
    'batch-skip': skipInBatch,
    'register-another': registerAnother,
  };
  // One delegated listener survives every view swap.
  els.panel.addEventListener('click', (event) => {
    const button = event.target.closest('[data-action]');
    if (!button || button.disabled) return;
    actions[button.dataset.action]?.(button);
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
  goLive();
  tracks.start();
  scanner.start();
  tracker.start();
  startCamera();
  pollStatus();
  setInterval(() => { if (!document.hidden) pollStatus(); }, TIMING.statusPoll);
}

init();
