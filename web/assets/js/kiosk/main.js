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
// The kiosk can use several webcams (cameras.js), say one facing the way in and one facing the
// way out. Each runs as a feed of its own (feeds.js); the panel shows the cards of all of them,
// one per person, and photos for a registration come from the camera that saw the person.
//
// Every phase owns its timers; leaving a phase clears them, so stale timers can never
// navigate away from a screen someone is using.
//
// Status texts (caption, camera state, connection) are kept as message keys, so a language
// switch can re-render them instead of leaving stale text behind.
import { api, buildForm } from '../lib/api.js';
import { listCameras } from '../lib/camera.js';
import { $, $$ } from '../lib/dom.js';
import { formatLongDay, formatTime, percent, setTimeZone, wallClock } from '../lib/format.js';
import {
  applyServerDefault, errorText, getLanguage, initLanguage, languageSwitch, onLanguageChange, t,
} from '../lib/i18n.js';
import { startClock } from '../lib/ui.js';
import { keepScreenAwake } from '../lib/wakelock.js';
import { chooseCameras, fromServer, loadCameras } from './cameras.js';
import { Feed } from './feeds.js';
import { drawSnapshot } from './overlay.js';
import {
  applyType, batchDoneView, capturePhotoUrl, chosenRole, groupView, idleView, lockedView, photoSource, registerView,
  renderSite, resultView, setFieldError, sharedFields, showFormError, spoofView, successView, unknownView,
} from './views.js';

const TIMING = {
  registerIdle: 120000,
  successIdle: 15000,
  groupIdle: 30000,
  statusPoll: 20000,
  screenPoll: 20000, // a paired screen checks for camera changes made in the admin panel
};
const MODES = ['auto', 'in', 'out'];

const els = {
  panel: $('#panel'),
  frames: $('#frames'),
  caption: $('#caption'),
  cameraDot: $('#camera-dot'),
  cameraName: $('#camera-name'),
  cameraState: $('#camera-state'),
  camerasButton: $('#cameras-button'),
  capture: $('#capture'),
  captureDone: $('#capture-done'),
  captureTotal: $('#capture-total'),
  captureBar: $('#capture-bar'),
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
  registerFeed: null, // the camera that saw the person registering (photos come from it)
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
  connection: null,
  // A paired screen keeps its cameras on the server (see cameras.js): {managed, device}.
  screen: { managed: false, device: null },
  reported: false, // this screen's webcams were reported since its cameras last changed
};

/** One per webcam in use (see feeds.js); the first is the one people face to register. */
let feeds = [];

/** Replace the feeds with one per camera in `setups` (see cameras.js), and start them. */
function useCameras(setups, { start = true } = {}) {
  feeds.forEach((feed) => feed.stop());
  state.reported = false;
  feeds = setups.map((setup, index) => new Feed({
    index,
    count: setups.length,
    setup,
    kioskMode: () => state.mode,
    describe,
    onChange: () => renderLive(),
    onResult: handleScan,
    onConnection: showConnection,
    onLocked: () => lock(),
    onState: feedState,
  }));
  els.frames.replaceChildren(...feeds.map((feed) => feed.tile));
  els.frames.dataset.count = String(feeds.length);
  feeds[0].tile.append(els.capture);
  renderCameraState();
  if (start) feeds.forEach((feed) => feed.start());
}

const anyCamera = () => feeds.some((feed) => feed.camera.active);
const findTrack = (id) => feeds.map((feed) => feed.tracks.get(id)).find(Boolean) ?? null;

/**
 * The faces with a card, from every camera, in the order they arrived. Someone two cameras see
 * at once gets one card, and so does a stranger (the server saves their face once).
 */
function allCards() {
  const seen = new Set();
  return feeds.flatMap((feed) => feed.tracks.cards())
    .sort((a, b) => a.cardSince - b.cardSince) // stable: one camera's cards keep their order
    .filter((card) => {
      const key = card.result ? `person:${card.result.person.id}` : card.capture ? `face:${card.capture.token}` : `track:${card.id}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
}

/** Which camera a card came from, when there are several to tell apart. */
const cameraOf = (card) => (feeds.length > 1 ? card.feed?.title ?? null : null);

/* =================================================================== phases */

function enter(phase, view) {
  state.timers.forEach(clearTimeout);
  state.timers.forEach(clearInterval);
  state.timers = [];
  state.objectUrls.forEach((url) => URL.revokeObjectURL(url));
  state.objectUrls = [];
  state.phase = phase;
  for (const feed of feeds) {
    if (phase === 'live') feed.scanner.resume();
    else feed.scanner.pause();
    feed.overlay.wake(); // names on the boxes only show in the live phase
  }
  if (view) els.panel.replaceChildren(view);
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
  Object.assign(state, { capture: null, registerFeed: null, registered: [], marks: [], shared: null, batch: null });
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
  const cards = allCards();
  if (anyCamera()) setCaption(...liveCaption(cards));
  const key = [getLanguage(), feeds.length, ...cards.map(cardKey)].join('|');
  if (key === state.liveKey) return;
  state.liveKey = key;

  let view;
  if (!cards.length) view = idleView(state.config, state.site);
  else if (cards.length > 1) view = groupView(cards, cameraOf);
  else if (cards[0].result) view = resultView(cards[0].result, { camera: cameraOf(cards[0]) });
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
    if (feeds.some((feed) => feed.tracks.visible().length)) return ['kiosk.caption.holdStill'];
    return [feeds.some((feed) => feed.tracks.far()) ? 'kiosk.caption.closer' : 'kiosk.caption.looking'];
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

function goRegister(type, capture = null, feed = null) {
  state.capture = capture;
  state.registerFeed = feed;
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
  const strangers = allCards().filter((card) => !card.result);
  state.batch = { type, queue: strangers.map((card) => card.capture ?? null) };
  nextInBatch();
}

/**
 * "Register someone else": the strangers still in view whose saved face nobody has used yet,
 * or else one more person with new photos.
 */
function registerAnother() {
  const used = new Set(state.registered.map((entry) => entry.token).filter(Boolean));
  const waiting = allCards()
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
  if (token) feeds.forEach((feed) => feed.tracks.forgetCapture(token));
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

function handleScan(feed, result, frame) {
  if (state.phase !== 'live') return;
  if (result.site) { state.site = result.site; renderOpenNote(); }
  // `faces` lists everyone in the frame; an older server only describes the largest face.
  const faces = result.faces ?? (result.face ? [result] : []);
  feed.tracks.scanned(faces, frame);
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
  const feed = photoFeed();
  if (!feed) {
    showFormError(form, t('kiosk.register.cameraDown'));
    return;
  }

  enter('capturing');
  setFormDisabled(form, true);
  submit.textContent = t('kiosk.register.taking');
  try {
    const blobs = await captureWithProgress(feed, state.config.registration_samples);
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

/** The camera to take registration photos with: the one that saw the person, else the first working one. */
function photoFeed() {
  if (state.registerFeed?.camera.active && feeds.includes(state.registerFeed)) return state.registerFeed;
  return feeds.find((feed) => feed.camera.active) ?? null;
}

async function captureWithProgress(feed, count) {
  feed.tile.append(els.capture); // the countdown shows on the camera taking the photos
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
  return feed.camera.captureSeries(count, { interval: 450, onProgress: update });
}

/* ================================================================= cameras */

/** A camera started, failed or stopped: the state above the preview, and the caption. */
function feedState(feed) {
  renderCameraState();
  // Webcam names are only known once the browser may use the camera.
  if (feed.state === 'live' && !state.reported) reportCameras();
  if (feeds.every((f) => f.state === 'error')) setCaption('kiosk.caption.cameraDown');
  else if (feed.state === 'live' && state.phase === 'live') setCaption('kiosk.caption.looking');
}

/** "Camera 01 · Live", or with several cameras "3 cameras · 2 of 3 live". */
function renderCameraState() {
  const live = feeds.filter((feed) => feed.state === 'live').length;
  const failed = feeds.filter((feed) => feed.state === 'error').length;
  const several = feeds.length > 1;
  els.cameraName.textContent = several ? t('kiosk.cameras.count', { count: feeds.length })
    : feeds[0]?.setup.name || state.screen.device || t('kiosk.cameraName');
  let key = 'kiosk.cameraStarting';
  if (several && live) key = 'kiosk.cameras.live';
  else if (live) key = 'kiosk.cameraLive';
  else if (failed === feeds.length && feeds.length) key = 'kiosk.cameraUnavailable';
  else if (feeds.every((feed) => feed.state === 'off')) key = 'kiosk.cameraOff';
  els.cameraState.textContent = t(key, { live, count: feeds.length });
  const tone = live === feeds.length && live ? 'live' : failed ? 'error' : live ? 'live' : null;
  if (tone) els.cameraDot.dataset.tone = tone;
  else delete els.cameraDot.dataset.tone;
}

/** The cameras in use, by the device each one actually opened (the default one has no id yet). */
const camerasInUse = () => feeds.map((feed) => ({
  ...feed.setup,
  deviceId: feed.camera.device?.deviceId || feed.setup.deviceId,
  label: feed.camera.device?.label || feed.setup.label,
}));

/** What tells two choices of cameras apart: which webcams, their names and directions. */
const camerasKey = (setups) => JSON.stringify(setups.map((s) => [s.deviceId, s.name || '', s.mode]));

/** "Cameras": choose the webcams; the kiosk starts over with them. */
async function openCameras() {
  const save = state.screen.managed
    ? async (choice) => {
      const cameras = choice.map((c) => ({ key: c.deviceId, label: c.label.slice(0, 255), name: c.name || null, mode: c.mode, used: true }));
      const screen = await api.put('/api/kiosk/cameras', { cameras });
      state.screen.device = screen.device;
      return fromServer(screen.cameras);
    }
    : null;
  const chosen = await chooseCameras(camerasInUse(), { screen: state.screen.managed ? state.screen.device : null, save });
  if (!chosen || state.phase === 'locked') return;
  useCameras(chosen);
  goLive();
}

/**
 * A paired screen tells the server which webcams it can see and which it uses, so they can be
 * set up in the admin panel. The server answers with the screen's cameras as they are set up.
 */
async function reportCameras() {
  if (!state.screen.managed || state.phase === 'locked') return;
  state.reported = true;
  try {
    const webcams = (await listCameras()).slice(0, 16).map((d) => ({ key: d.deviceId, label: d.label.slice(0, 255) }));
    const using = camerasInUse().filter((c) => c.deviceId)
      .map((c) => ({ key: c.deviceId, label: (c.label || '').slice(0, 255), name: c.name || null, mode: c.mode }));
    applyScreen(await api.post('/api/kiosk/cameras/report', { webcams, using }, { timeout: 8000 }));
  } catch {
    state.reported = false; // try again when a camera next starts, or at the next check
  }
}

/**
 * The screen's cameras as the server has them. Changes made in the admin panel are picked up
 * while nobody is at the kiosk, never in the middle of someone signing in or registering.
 */
function applyScreen(screen) {
  const was = state.screen.device;
  state.screen = { managed: screen.managed, device: screen.device };
  if (!screen.managed) return; // unpaired: keep the cameras chosen in this browser
  const setups = fromServer(screen.cameras);
  const idle = state.phase === 'live' && !allCards().length;
  if (setups.length && idle && camerasKey(setups) !== camerasKey(camerasInUse())) {
    useCameras(setups);
    goLive();
  } else if (was !== screen.device) {
    renderCameraState();
  }
}

async function checkScreen() {
  if (!state.screen.managed || state.phase === 'locked') return;
  try {
    applyScreen(await api.get('/api/kiosk/cameras', null, { timeout: 8000 }));
    if (!state.reported) reportCameras();
  } catch { /* the scan loop reports connection problems */ }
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
    feeds.forEach((feed) => feed.renderLabel()); // cameras that follow the kiosk's mode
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
    if (state.phase === 'live' && !allCards().length) renderSite(els.panel, state.site);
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
  const { hour, minute } = wallClock(now);
  const past = state.site?.past_closing ?? (minutesIntoDay(hour, minute) >= minutesIntoDay(ch, cm));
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
  renderCameraState();
  feeds.forEach((feed) => feed.renderLabel());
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
    setTimeZone(state.config.timezone);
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
  feeds.forEach((feed) => feed.stop());
  enter('locked', lockedView());
  setCaption('kiosk.caption.locked');
  renderCameraState();
  els.cameraDot.dataset.tone = 'error';
}

async function recheck() {
  if (await allowed()) location.reload();
}

/* ==================================================================== boot */

function bindPanelActions() {
  // Buttons on a face's card act on that face.
  const trackOf = (button) => findTrack(Number(button.closest('[data-track]')?.dataset.track));
  const register = (type) => (button) => {
    const track = trackOf(button);
    goRegister(type, track?.capture ?? null, track?.feed ?? null);
  };
  const actions = {
    'register-guest': register('guest'),
    'register-user': register('user'),
    // "Scan again" on a stranger's card; "Continue" after registering.
    retry: (button) => (trackOf(button) ? trackOf(button).feed.tracks.rescan(trackOf(button).id) : goLive()),
    // "Done" on a person's card hides it while they stay.
    done: (button) => (trackOf(button) ? trackOf(button).feed.tracks.dismiss(trackOf(button).id) : goLive()),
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
  useCameras(loadCameras(), { start: false });
  els.camerasButton.addEventListener('click', openCameras);
  // A webcam plugged in or back in: start the cameras that are waiting for theirs, and tell
  // the server (a paired screen) which webcams there are now.
  navigator.mediaDevices?.addEventListener?.('devicechange', () => {
    feeds.forEach((feed) => { if (!feed.stopped && !feed.camera.active) feed.startCamera(); });
    reportCameras();
  });
  keepScreenAwake();

  loadConfig();
  if (!(await allowed())) {
    lock();
    return;
  }
  // A paired screen uses the cameras the server has for it, once it has any.
  const screen = await api.get('/api/kiosk/cameras', null, { timeout: 8000 }).catch(() => null);
  if (screen?.managed) {
    state.screen = { managed: true, device: screen.device };
    const setups = fromServer(screen.cameras);
    if (setups.length) useCameras(setups, { start: false });
    else renderCameraState();
  }
  goLive();
  feeds.forEach((feed) => feed.start());
  pollStatus();
  setInterval(() => { if (!document.hidden) pollStatus(); }, TIMING.statusPoll);
  setInterval(() => { if (!document.hidden) checkScreen(); }, TIMING.screenPoll);
}

init();
