// Kiosk controller: continuous face scanning, greeting, and self-registration.
import { api, buildForm } from './api.js';
import { Camera, mapBoxToElement } from './camera.js';
import { hydrateIcons, icon } from './icons.js';
import { $, $$, avatar, formatDateTime, formatTime, greeting, h, startClock, toast } from './ui.js';

const SCAN_INTERVAL_MS = 700;      // pause between scan requests
const RESULT_DISPLAY_MS = 6000;    // how long a greeting stays on screen
const UNKNOWN_CONFIRMATIONS = 2;   // consecutive "unknown" frames before offering registration
const UNKNOWN_TIMEOUT_MS = 30000;  // unattended "unknown" / form screens return to idle
const NO_FACE_TO_IDLE = 3;         // frames without a face before the stage status resets

const els = {
  stage: $('#stage'),
  video: $('#video'),
  overlay: $('#overlay'),
  panel: $('#panel'),
  status: $('#stage-status'),
  statusText: $('#stage-status-text'),
  captureOverlay: $('#capture-overlay'),
  captureRing: $('#capture-ring'),
  captureCount: $('#capture-count'),
  cameraError: $('#camera-error'),
  cameraErrorText: $('#camera-error-text'),
};

const camera = new Camera(els.video);

const state = {
  config: { registration_samples: 5, guest_pass_hours: 24, require_user_approval: false },
  mode: 'auto',
  phase: 'idle', // idle | result | unknown | register | capturing | success
  unknownStreak: 0,
  noFaceStreak: 0,
  timer: null,
};

/* =============================================================== views */

function render(templateId, setup) {
  const node = $(`#${templateId}`).content.firstElementChild.cloneNode(true);
  hydrateIcons(node);
  setup?.(node);
  els.panel.replaceChildren(node);
  return node;
}

const field = (root, name) => $(`[data-field="${name}"]`, root);
const slot = (root, name) => $(`[data-slot="${name}"]`, root);

function setPhase(phase, { timeout } = {}) {
  clearTimeout(state.timer);
  state.phase = phase;
  els.stage.classList.toggle('scanning', phase === 'idle');
  if (timeout) state.timer = setTimeout(showIdle, timeout);
}

function showIdle() {
  setPhase('idle');
  state.unknownStreak = 0;
  clearOverlay();
  setStatus('Looking for a face…', 'scanning');
  render('view-idle', bindActions);
}

function typeBadge(person) {
  return person.person_type === 'guest'
    ? h('span', { class: 'badge badge-warning' }, icon('ticket'), 'Guest')
    : h('span', { class: 'badge badge-primary' }, icon('badge'), 'User');
}

function showResult({ person, access, similarity }) {
  setPhase('result', { timeout: RESULT_DISPLAY_MS });
  const entering = access.direction === 'in';

  render('view-result', (view) => {
    slot(view, 'avatar').replaceWith(avatar(person.full_name, { size: 76 }));
    field(view, 'greeting').textContent = !access.granted
      ? 'Access denied'
      : entering ? `${greeting()},` : 'Goodbye,';
    field(view, 'name').textContent = person.full_name;

    const chips = [typeBadge(person)];
    if (person.member_id) chips.push(h('span', { class: 'badge mono' }, person.member_id));
    if (person.job_title) chips.push(h('span', { class: 'badge' }, icon('briefcase'), person.job_title));
    if (person.department) chips.push(h('span', { class: 'badge' }, icon('building'), person.department));
    slot(view, 'chips').replaceChildren(...chips);

    field(view, 'description').textContent = person.description ?? '';

    const details = [];
    if (person.person_type === 'guest') {
      if (person.host_name) details.push(['Visiting', person.host_name]);
      if (person.valid_until) details.push(['Pass valid until', formatDateTime(person.valid_until)]);
    }
    slot(view, 'details').replaceChildren(...details.flatMap(([k, v]) => [h('dt', {}, k), h('dd', {}, v)]));

    const banner = slot(view, 'banner');
    const at = formatTime(access.at);
    let tone; let iconName; let title; let text;
    if (!access.granted) {
      [tone, iconName, title, text] = ['danger', 'xCircle', 'Access denied', access.reason];
    } else if (entering) {
      [tone, iconName, title] = ['success', 'logIn', access.repeat ? 'Already checked in' : 'Checked in'];
      text = `${at} · Have a great day!`;
    } else {
      [tone, iconName, title] = ['info', 'logOut', access.repeat ? 'Already checked out' : 'Checked out'];
      text = `${at} · See you next time!`;
    }
    banner.dataset.tone = tone;
    slot(view, 'banner-icon').replaceWith(icon(iconName));
    field(view, 'banner-title').textContent = title;
    field(view, 'banner-text').textContent = text;

    field(view, 'confidence').textContent = `Match confidence ${Math.round(similarity * 100)}%`;
    slot(view, 'countdown').style.setProperty('--duration', `${RESULT_DISPLAY_MS}ms`);
  });

  setStatus(access.granted ? `Recognized · ${person.full_name}` : 'Access denied', access.granted ? 'success' : 'danger');
}

function showUnknown() {
  setPhase('unknown', { timeout: UNKNOWN_TIMEOUT_MS });
  setStatus('Face not recognized', 'warning');
  render('view-unknown', bindActions);
}

function showRegister(type) {
  setPhase('register', { timeout: UNKNOWN_TIMEOUT_MS * 4 });
  setStatus('Registration', 'idle');
  clearOverlay();

  const form = render('view-register', (view) => {
    bindActions(view);
    $$('.type-switch button', view).forEach((btn) => btn.addEventListener('click', () => applyType(view, btn.dataset.type)));
    field(view, 'capture-note').textContent =
      `When you continue, we'll take ${state.config.registration_samples} quick photos of your face.`;
    // Any interaction keeps the form open.
    view.addEventListener('input', () => setPhase('register', { timeout: UNKNOWN_TIMEOUT_MS * 4 }));
  });
  applyType(form, type);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    submitRegistration(form);
  });
  $('input[name="full_name"]', form).focus();
}

function applyType(form, type) {
  form.dataset.type = type;
  $$('.type-switch button', form).forEach((btn) => btn.setAttribute('aria-pressed', String(btn.dataset.type === type)));
  $$('[data-for]', form).forEach((label) => {
    const active = label.dataset.for === type;
    label.hidden = !active;
    $$('input, textarea', label).forEach((input) => { input.disabled = !active; });
  });
  const approval = type === 'user' && state.config.require_user_approval;
  field(form, 'subtitle').textContent = type === 'guest'
    ? `Get a guest pass valid for ${state.config.guest_pass_hours} hours.`
    : approval ? 'Create your profile. An administrator will approve it.' : 'Create your profile to be recognized automatically.';
}

function showSuccess(result) {
  setPhase('success', { timeout: 8000 });
  setStatus('Registered', 'success');
  const { person } = result;
  render('view-success', (view) => {
    bindActions(view);
    field(view, 'title').textContent = `Welcome, ${person.full_name.split(' ')[0]}!`;
    field(view, 'message').textContent = result.message;
    slot(view, 'avatar').replaceWith(avatar(person.full_name, { size: 48 }));
    field(view, 'name').textContent = person.full_name;
    field(view, 'member-id').textContent = person.member_id ?? '';
    slot(view, 'type-badge').replaceWith(typeBadge(person));
  });
}

function bindActions(root) {
  const actions = {
    'register-guest': () => showRegister('guest'),
    'register-user': () => showRegister('user'),
    retry: showIdle,
    cancel: showIdle,
  };
  $$('[data-action]', root).forEach((btn) => btn.addEventListener('click', actions[btn.dataset.action]));
}

/* ========================================================= registration */

async function submitRegistration(form) {
  const data = Object.fromEntries(new FormData(form));
  data.person_type = form.dataset.type;
  if (!data.full_name?.trim()) {
    toast('Please enter your full name.', 'error');
    $('input[name="full_name"]', form).focus();
    return;
  }
  if (!camera.active) {
    toast('The camera is not available.', 'error');
    return;
  }

  const submit = $('button[type="submit"]', form);
  submit.disabled = true;
  setPhase('capturing');
  try {
    const images = await captureWithProgress(state.config.registration_samples);
    setStatus('Saving…', 'scanning');
    const result = await api.postForm('/api/kiosk/register', buildForm(data, images));
    showSuccess(result);
  } catch (err) {
    toast(err.message, 'error', 6000);
    setPhase('register', { timeout: UNKNOWN_TIMEOUT_MS * 4 });
    setStatus('Registration', 'idle');
    submit.disabled = false;
  } finally {
    els.captureOverlay.hidden = true;
  }
}

async function captureWithProgress(count) {
  const circumference = 2 * Math.PI * 52;
  const update = (done) => {
    els.captureCount.textContent = `${done}/${count}`;
    els.captureRing.style.strokeDashoffset = String(circumference * (1 - done / count));
  };
  update(0);
  els.captureOverlay.hidden = false;
  setStatus('Capturing…', 'scanning');
  await new Promise((r) => setTimeout(r, 600)); // let the user settle
  return camera.captureSeries(count, { interval: 450, onProgress: update });
}

/* ================================================================ scanning */

function setStatus(text, tone) {
  els.statusText.textContent = text;
  els.status.dataset.tone = tone;
}

function clearOverlay() {
  const ctx = els.overlay.getContext('2d');
  ctx.clearRect(0, 0, els.overlay.width, els.overlay.height);
  els.stage.classList.remove('has-face');
}

function drawFace(face, tone) {
  const canvas = els.overlay;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = canvas.clientWidth * dpr;
  canvas.height = canvas.clientHeight * dpr;
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  if (!face) {
    els.stage.classList.remove('has-face');
    return;
  }
  els.stage.classList.add('has-face');
  const colors = { success: '#34d399', danger: '#f87171', warning: '#fbbf24', scanning: '#7c74ff' };
  const { x, y, w, h: height } = mapBoxToElement(face.box, face.image_size, els.video, canvas);
  const pad = w * 0.12;
  ctx.strokeStyle = colors[tone] ?? colors.scanning;
  ctx.lineWidth = 3;
  ctx.shadowColor = ctx.strokeStyle;
  ctx.shadowBlur = 12;
  ctx.beginPath();
  ctx.roundRect(x - pad, y - pad, w + pad * 2, height + pad * 2, 18);
  ctx.stroke();
}

async function scanOnce() {
  const frame = await camera.capture({ maxWidth: 640 });
  if (!frame) return;
  const form = new FormData();
  form.append('image', frame.blob, 'frame.jpg');
  form.append('mode', state.mode);

  const result = await api.postForm('/api/kiosk/scan', form);
  if (state.phase !== 'idle') return; // the user moved on while we were waiting

  if (result.status === 'no_face') {
    state.unknownStreak = 0;
    state.noFaceStreak += 1;
    drawFace(null);
    if (state.noFaceStreak >= NO_FACE_TO_IDLE) setStatus('Looking for a face…', 'scanning');
    return;
  }
  state.noFaceStreak = 0;

  if (result.status === 'unknown') {
    state.unknownStreak += 1;
    drawFace(result.face, 'warning');
    setStatus('Hold still…', 'warning');
    if (state.unknownStreak >= UNKNOWN_CONFIRMATIONS) showUnknown();
    return;
  }

  state.unknownStreak = 0;
  drawFace(result.face, result.access.granted ? 'success' : 'danger');
  showResult(result);
}

async function scanLoop() {
  for (;;) {
    if (state.phase === 'idle' && camera.active && !document.hidden) {
      try {
        await scanOnce();
      } catch (err) {
        setStatus(err.status === 0 ? 'Server offline — retrying…' : 'Scan error — retrying…', 'danger');
        await new Promise((r) => setTimeout(r, 2000));
      }
    }
    await new Promise((r) => setTimeout(r, SCAN_INTERVAL_MS));
  }
}

/* ================================================================== setup */

async function startCamera() {
  els.cameraError.hidden = true;
  setStatus('Starting camera…', 'idle');
  try {
    await camera.start();
    if (state.phase === 'idle') setStatus('Looking for a face…', 'scanning');
  } catch (err) {
    els.cameraErrorText.textContent = err.message;
    els.cameraError.hidden = false;
    setStatus('Camera off', 'danger');
  }
}

function setupModeSwitch() {
  const buttons = $$('#mode button');
  const select = (mode) => {
    state.mode = mode;
    buttons.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.mode === mode)));
    try { localStorage.setItem('fc.kiosk.mode', mode); } catch { /* storage unavailable */ }
  };
  buttons.forEach((b) => b.addEventListener('click', () => select(b.dataset.mode)));
  let saved = null;
  try { saved = localStorage.getItem('fc.kiosk.mode'); } catch { /* storage unavailable */ }
  select(['auto', 'in', 'out'].includes(saved) ? saved : 'auto');
}

async function init() {
  hydrateIcons();
  startClock($('#clock-time'), $('#clock-date'));
  setupModeSwitch();
  $('#camera-retry').addEventListener('click', startCamera);

  try {
    state.config = await api.get('/api/kiosk/config');
    $$('[data-app-name]').forEach((el) => { el.textContent = state.config.app_name; });
  } catch (err) {
    toast(`Could not load configuration: ${err.message}`, 'error');
  }

  showIdle();
  await startCamera();
  scanLoop();
}

init();
