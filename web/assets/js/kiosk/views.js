// Panel views. Each function clones a <template> from index.html, translates its static text
// and fills in the dynamic copy in the current language.
import { $, $$, fill, fromTemplate, h } from '../lib/dom.js';
import { firstName, formatDuration, formatHours, formatTime, formatWhen, greeting, percent } from '../lib/format.js';
import { t, tNodes, translateDom } from '../lib/i18n.js';
import { hydrateIcons } from '../lib/ui.js';

function view(templateId) {
  const node = fromTemplate(templateId);
  translateDom(node);
  hydrateIcons(node);
  return node;
}

const roleLabel = (person) => (person.role ? t(`team.roles.${person.role}`) : t(person.person_type === 'guest' ? 'common.guest' : 'team.member'));
const subteamLabel = (subteam) => (subteam ? t(`team.subteams.${subteam}`) : null);
const isMember = (person) => person.person_type === 'user';

/* ---------------------------------------------------------------- idle */

export function idleView(config, site) {
  const node = view('view-idle');
  fill(node, {
    kicker: t('kiosk.idle.kicker', { team: config.team_number }),
    'motto-label': t('team.mottoLabel', { team: config.team_number }),
  });
  renderSite(node, site);
  return node;
}

/** Fill (or refresh) the "In the workshop" strip inside `root`. */
export function renderSite(root, site) {
  const strip = $('[data-slot="site"]', root);
  if (!strip) return;
  if (!site) {
    strip.hidden = true;
    return;
  }
  strip.hidden = false;
  const someone = site.students_inside + site.mentors_inside + site.guests_inside > 0;
  fill(strip, {
    'site-label': t('kiosk.site.label'),
    'site-counts': someone
      ? t('team.counts', { students: site.students_inside, mentors: site.mentors_inside, guests: site.guests_inside })
      : t('kiosk.site.empty'),
  });
}

/* -------------------------------------------------------------- locked */

/** Shown instead of the camera when the server only serves paired kiosk screens. */
export const lockedView = () => view('view-locked');

/* -------------------------------------------------------------- result */

const REFUSALS = {
  expired: (person) => [
    t('kiosk.result.expiredTitle'),
    t('kiosk.result.expiredText', { when: person.valid_until ? formatWhen(person.valid_until) : '—' }),
  ],
  pending: () => [t('kiosk.result.pendingTitle'), t('kiosk.result.pendingText')],
  disabled: () => [t('kiosk.result.disabledTitle'), t('kiosk.result.disabledText')],
};

/** What to tell a recognised person: tone, kicker, greeting and verdict. */
function verdictCopy({ person, access }) {
  const time = formatTime(access.at);
  if (!access.granted) {
    const [title, text] = REFUSALS[access.code]?.(person)
      ?? [t('kiosk.result.refusedTitle'), t('kiosk.result.refusedText')];
    return { tone: 'refused', kicker: t('kiosk.result.refused', { time }), salutation: t('kiosk.result.sorry'), title, text };
  }
  if (access.direction === 'in') {
    return {
      tone: 'in',
      kicker: t('kiosk.result.entry', { time }),
      salutation: t('kiosk.result.salutation', { greeting: greeting() }),
      title: t(access.repeat ? 'kiosk.result.alreadyIn' : 'kiosk.result.checkedIn', { time }),
      text: t(access.repeat ? 'kiosk.result.noNeed' : 'kiosk.safety'),
    };
  }
  return {
    tone: 'out',
    kicker: t('kiosk.result.exit', { time }),
    salutation: t('kiosk.result.goodbye'),
    title: t(access.repeat ? 'kiosk.result.alreadyOut' : 'kiosk.result.checkedOut', { time }),
    text: t(access.repeat ? 'kiosk.result.noNeed' : 'kiosk.result.seeYou'),
  };
}

/**
 * The card for one recognised person (granted or refused). It stays while they are in view;
 * with a `duration`, a bar shows how long it has left.
 */
/** `camera`: which of the kiosk's cameras saw them, when it has several. */
export function resultView({ person, access, similarity, hours, points }, { duration = null, camera = null } = {}) {
  const node = view('view-result');
  const member = isMember(person);
  const { tone, kicker, salutation, title, text } = verdictCopy({ person, access });

  fill(node, {
    kicker,
    greeting: salutation,
    name: person.full_name,
    'member-id': person.member_id,
    position: person.job_title,
    'department-label': t(member ? (person.role === 'mentor' ? 'kiosk.register.organisation' : 'kiosk.register.department') : 'kiosk.register.org'),
    department: person.department,
    host: member ? null : person.host_name,
    'valid-until': !member && person.valid_until ? formatWhen(person.valid_until) : null,
    note: person.description,
    'verdict-title': title,
    'verdict-text': text,
    meta: [t('kiosk.result.meta', { type: roleLabel(person), percent: percent(similarity) }), camera].filter(Boolean).join(' · '),
  });

  $('[data-slot="chips"]', node).replaceChildren(...[
    h('span', { class: 'tag tag-fill' }, roleLabel(person)),
    member && person.subteam && h('span', { class: 'tag' }, subteamLabel(person.subteam)),
  ].filter(Boolean));

  if (hours) {
    $('[data-slot="hours"]', node).hidden = false;
    fill(node, {
      'hours-today': formatDuration(hours.today),
      'hours-week': formatDuration(hours.week),
      'hours-season': formatHours(hours.season),
    });
    if (points !== null && points !== undefined) {
      $('[data-slot="points"]', node).hidden = false;
      fill(node, { 'hours-points': String(points) });
      $('[data-slot="hours"]', node).classList.add('with-points');
    }
  }

  $('[data-slot="kicker-mark"]', node).dataset.tone = tone;
  const verdict = $('[data-slot="verdict"]', node);
  verdict.dataset.tone = tone;
  const countdown = $('[data-slot="countdown"]', node);
  if (duration) countdown.style.setProperty('--duration', `${duration}ms`);
  else countdown.parentElement.hidden = true;
  return node;
}

/* --------------------------------------------------------------- group */

/**
 * Several people in view at once: one row each, in the order they arrived. `cards` are tracks
 * from tracks.js: `result` (a recognised face) or `capture` (a stranger's saved face).
 * `cameraOf(card)`: which camera saw them, when the kiosk has several.
 */
export function groupView(cards, cameraOf = () => null) {
  const node = view('view-group');
  fill(node, { kicker: t('kiosk.group.kicker', { count: cards.length }) });
  $('[data-slot="list"]', node).replaceChildren(...cards.map((card) => {
    const item = groupItem(card);
    const camera = cameraOf(card);
    if (camera) $('.group-body', item).prepend(h('p', { class: 'group-camera eyebrow' }, camera));
    return item;
  }));
  // Several strangers: offer to register them together, one form each.
  const strangers = cards.filter((card) => !card.result && !card.spoof).length;
  if (strangers > 1) {
    $('[data-slot="group-register"]', node).hidden = false;
    fill(node, { 'group-register-kicker': t('kiosk.batch.groupKicker', { count: strangers }) });
  }
  return node;
}

function groupItem(card) {
  if (!card.result && card.spoof) {
    return h('li', { class: 'group-item', dataset: { tone: 'refused', track: card.id } },
      h('div', { class: 'group-photo' }),
      h('div', { class: 'group-body' },
        h('p', { class: 'group-name' }, t('kiosk.spoof.kicker')),
        h('p', { class: 'group-verdict' }, h('span', { class: 'verdict-mark', 'aria-hidden': 'true' }), t('kiosk.spoof.title')),
        h('p', { class: 'group-text' }, t('kiosk.spoof.text'))));
  }
  if (!card.result) {
    return h('li', { class: 'group-item', dataset: { tone: 'unknown', track: card.id } },
      h('div', { class: 'group-photo' },
        card.capture && h('img', { src: capturePhotoUrl(card.capture), alt: '' })),
      h('div', { class: 'group-body' },
        h('p', { class: 'group-name' }, t('kiosk.unknown.kicker')),
        h('p', { class: 'group-text' }, t('kiosk.group.register')),
        h('div', { class: 'group-actions' },
          h('button', { class: 'btn btn-sm', type: 'button', dataset: { action: 'register-user' } }, t('kiosk.unknown.userTitle')),
          h('button', { class: 'btn btn-sm', type: 'button', dataset: { action: 'register-guest' } }, t('kiosk.unknown.guestTitle')))));
  }
  const { person, hours } = card.result;
  const { tone, title, text } = verdictCopy(card.result);
  const about = [roleLabel(person), isMember(person) && subteamLabel(person.subteam)].filter(Boolean).join(' · ');
  return h('li', { class: 'group-item', dataset: { tone, track: card.id } },
    h('div', { class: 'group-photo' }, h('canvas', { width: 96, height: 120, 'aria-hidden': 'true' })),
    h('div', { class: 'group-body' },
      h('p', { class: 'group-name' }, person.full_name),
      h('p', { class: 'group-about' }, about),
      h('p', { class: 'group-verdict' }, h('span', { class: 'verdict-mark', 'aria-hidden': 'true' }), title),
      tone === 'refused' && h('p', { class: 'group-text' }, text),
      hours && h('p', { class: 'group-hours mono' }, t('kiosk.group.hours', {
        today: formatDuration(hours.today), week: formatDuration(hours.week),
      }))));
}

/* --------------------------------------------------------------- spoof */

/** A face that looks like a photo or a screen held up to the camera. */
export function spoofView() {
  return view('view-spoof');
}

/* ------------------------------------------------------------- unknown */

/** Where the kiosk serves a face it just saved (only for a short while after saving it). */
export const capturePhotoUrl = (capture) => `/api/kiosk/captures/${encodeURIComponent(capture.token)}/photo`;

export function unknownView(config, capture = null) {
  const node = view('view-unknown');
  fill(node, {
    timeout: null, // set by the caller when the screen counts down
    'guest-option': t('kiosk.unknown.guestText', { hours: config.guest_pass_hours }),
    'user-option': t(config.require_user_approval ? 'kiosk.unknown.userTextApproval' : 'kiosk.unknown.userText', { team: config.team_number }),
  });
  if (capture) {
    // The face the kiosk saved: so the person sees which photo is kept, and so a
    // registration can use it.
    $('[data-slot="capture"]', node).hidden = false;
    $('[data-field="capture-photo"]', node).src = capturePhotoUrl(capture);
    fill(node, {
      'capture-text': capture.new
        ? t('kiosk.unknown.savedNew')
        : t('kiosk.unknown.savedAgain', { when: formatWhen(capture.first_seen_at) }),
      'capture-retention': t('kiosk.unknown.retention', { days: config.unknown_retention_days }),
    });
  }
  return node;
}

/* ------------------------------------------------------------ register */

/**
 * The registration form. `batch` (several people registering one after another) is
 * { marks: ['done' | 'skipped' | 'current' | 'todo', ...], last: {name, skipped} | null,
 *   shared: {user, guest} | null }, where `shared` holds the sharedFields() last typed for each
 *   type; they are filled in.
 */
export function registerView(config, type, capture = null, batch = null) {
  const form = view('view-register');
  form.batch = batch;
  if (capture) {
    const source = $('[data-slot="photo-source"]', form);
    source.hidden = false;
    $('[data-field="saved-photo"]', form).src = capturePhotoUrl(capture);
    source.addEventListener('click', (event) => {
      const option = event.target.closest('.photo-option');
      if (option) setPhotoSource(form, config, option.dataset.source);
    });
    form.dataset.source = 'saved';
  }
  $$('.choice-row', form).forEach((row) => {
    row.addEventListener('click', (event) => {
      const button = event.target.closest('button[data-value]');
      if (button) selectChoice(form, row, button.dataset.value);
    });
  });
  selectChoice(form, $('[data-for="user"] .choice-row', form), 'student');
  selectChoice(form, $('[data-for="guest"] .choice-row', form), 'visitor');
  if (batch) {
    $('[data-slot="batch"]', form).hidden = false;
    $('[data-action="batch-skip"]', form).hidden = false;
    $('[data-slot="batch-dots"]', form).replaceChildren(
      ...batch.marks.map((mark) => h('li', { dataset: { mark } })),
    );
    if (batch.shared) prefill(form, batch.shared);
  }
  applyType(form, config, type);
  return form;
}

/** What one person typed that the next one in a group probably shares, per registration type. */
const SHARED_FIELDS = {
  user: ['subteam', 'department'],
  guest: ['department', 'host_name', 'visit_purpose'],
};

/** The fields of a submitted registration worth carrying over to the next person, and whose they were. */
export function sharedFields(fields, name) {
  const type = fields.person_type;
  const kept = Object.fromEntries(SHARED_FIELDS[type].map((key) => [key, fields[key] ?? '']));
  return { ...kept, role: fields.role, from: name };
}

function prefill(form, shared) {
  for (const type of ['user', 'guest']) {
    const values = shared[type];
    if (!values) continue;
    const row = $(`[data-for="${type}"] .choice-row`, form);
    if (values.role && $(`button[data-value="${values.role}"]`, row)) selectChoice(form, row, values.role);
    for (const key of SHARED_FIELDS[type]) {
      const input = $(`[data-for="${type}"] [name="${key}"]`, form);
      if (input && values[key]) input.value = values[key];
    }
  }
}

/** The group strip on the form: "Person 2 of 4", what happened to the previous one, carried fields. */
function fillBatch(form, type) {
  const { batch } = form;
  if (!batch) return;
  const values = batch.shared?.[type];
  const carried = values && SHARED_FIELDS[type].some((key) => values[key]);
  fill(form, {
    'batch-step': t('kiosk.batch.step', { position: batch.marks.indexOf('current') + 1, total: batch.marks.length }),
    'batch-done': batch.last
      ? (batch.last.skipped ? t('kiosk.batch.lastSkipped') : t('kiosk.batch.lastDone', { name: batch.last.name }))
      : null,
    'batch-carried': carried ? t('kiosk.batch.carried', { name: values.from }) : null,
  });
  // Once someone in the group is registered, "Cancel" keeps them and ends the round.
  const cancel = $('.form-actions [data-action="cancel"]', form);
  cancel.dataset.i18n = batch.marks.includes('done') ? 'kiosk.batch.stop' : 'common.cancel';
  cancel.textContent = t(cancel.dataset.i18n);
}

function selectChoice(form, row, value) {
  $$('button', row).forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.value === value)));
  if (row.closest('[data-for="user"]')) {
    // Students give their class, mentors their organisation.
    const mentor = value === 'mentor';
    const label = $('[data-field="class-label"]', form);
    label.dataset.key = mentor ? 'kiosk.register.organisation' : 'kiosk.register.department';
    label.textContent = t(label.dataset.key);
    $('[data-for="user"] input[name="department"]', form).placeholder = t(mentor ? 'kiosk.register.phOrganisation' : 'kiosk.register.phDepartment');
  }
}

/** 'saved' (register with the face the kiosk saved) or 'camera' (take new photos). */
export const photoSource = (form) => form.dataset.source ?? 'camera';

function setPhotoSource(form, config, source) {
  form.dataset.source = source;
  $$('.photo-option', form).forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.source === source)));
  applyType(form, config, form.dataset.type);
}

/** The role picked in the visible section of the form. */
export const chosenRole = (form) =>
  $('[data-for]:not([hidden]) .choice-row button[aria-pressed="true"]', form)?.dataset.value ?? null;

/**
 * Switch the registration form between team member and guest fields. Also re-fills the dynamic
 * copy, so it doubles as "re-translate this form" after a language change (typed values are kept).
 */
export function applyType(form, config, type) {
  form.dataset.type = type;
  $$('.type-tabs button', form).forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.type === type)));
  $$('[data-for]', form).forEach((field) => {
    const active = field.dataset.for === type;
    field.hidden = !active;
    $$('input, textarea, select', field).forEach((input) => { input.disabled = !active; });
  });
  form.elements.full_name.placeholder = t(type === 'guest' ? 'kiosk.register.phGuestName' : 'kiosk.register.phUserName');
  const classLabel = $('[data-field="class-label"]', form);
  classLabel.textContent = t(classLabel.dataset.key ?? 'kiosk.register.department');

  const seconds = Math.max(2, Math.round((config.registration_samples * 450 + 600) / 1000));
  const passEnds = new Date(Date.now() + config.guest_pass_hours * 3600 * 1000);
  const photoNote = t('kiosk.register.photoNote', { count: config.registration_samples, seconds });
  const choosing = !$('[data-slot="photo-source"]', form).hidden;
  const saved = photoSource(form) === 'saved';
  fill(form, {
    title: t(type === 'guest' ? 'kiosk.register.guestTitle' : 'kiosk.register.userTitle'),
    subtitle: type === 'guest'
      ? t('kiosk.register.guestSubtitle', { when: formatWhen(passEnds) })
      : t(config.require_user_approval ? 'kiosk.register.userSubtitleApproval' : 'kiosk.register.userSubtitle'),
    // With a saved face the choice says it all; otherwise explain the photos.
    'photo-note': choosing ? null : photoNote,
    'photo-note-option': photoNote,
  });
  const submit = $('button[type="submit"]', form);
  submit.dataset.i18n = saved ? 'kiosk.register.submitSaved' : 'kiosk.register.submit';
  submit.textContent = t(submit.dataset.i18n);
  $('[data-field="id-hint"]', form).replaceChildren(
    ...tNodes('kiosk.register.idHint', { example: h('span', { class: 'mono nobr' }, `${config.team_number}-S12`) }),
  );
  fillBatch(form, type);
}

/** Mark a field invalid with its inline message, or clear it. */
export function setFieldError(form, name, invalid) {
  const input = form.elements[name];
  input?.setAttribute('aria-invalid', String(invalid));
  const hint = $(`[data-error-for="${name}"]`, form);
  if (hint) hint.hidden = !invalid;
}

export function showFormError(form, message) {
  const el = $('[data-slot="error"]', form);
  el.textContent = message ?? '';
  el.hidden = !message;
}

/* ------------------------------------------------------------- success */

export function successView({ person, samples, photoUrl, config, access = null }) {
  const node = view('view-success');
  const member = isMember(person);
  const pending = person.status === 'pending';

  let message;
  if (access?.granted) {
    // Registered from the saved face at the door: already signed in.
    message = member
      ? t('kiosk.success.signedIn', { time: formatTime(access.at) })
      : t('kiosk.success.signedInGuest', { time: formatTime(access.at), when: formatWhen(person.valid_until) });
  } else if (!member) message = t('kiosk.success.guestMessage', { when: formatWhen(person.valid_until) });
  else if (pending) message = t('kiosk.success.pendingMessage');
  else message = t('kiosk.success.activeMessage');

  $('[data-slot="headline"]', node).replaceChildren(
    ...tNodes('kiosk.success.headline', { name: h('em', {}, firstName(person.full_name)) }),
  );
  fill(node, {
    message,
    'pass-kind': t(member ? 'kiosk.success.userProfile' : 'kiosk.success.guestPass'),
    name: person.full_name,
    'member-id': person.member_id,
    role: roleLabel(person),
    subteam: member ? subteamLabel(person.subteam) : null,
    'valid-until': member ? null : formatWhen(person.valid_until),
    host: member ? null : person.host_name,
    status: member ? t(pending ? 'kiosk.success.awaitingApproval' : 'kiosk.success.active') : null,
    samples: t('kiosk.success.samples', { saved: samples, total: config.registration_samples }),
  });
  if (photoUrl) $('[data-slot="photo"]', node).append(h('img', { src: photoUrl, alt: '' }));
  return node;
}

/* ----------------------------------------------------- group registered */

/** One line on how a newly registered person stands: signed in, waiting, or to look at the camera. */
function registeredLine({ person, access }) {
  const parts = [];
  if (access?.granted) parts.push(t('kiosk.batch.signedIn', { time: formatTime(access.at) }));
  else if (person.status === 'pending') parts.push(t('kiosk.success.awaitingApproval'));
  else parts.push(t('kiosk.batch.lookToSignIn'));
  if (!isMember(person) && person.valid_until) parts.push(t('kiosk.batch.passUntil', { when: formatWhen(person.valid_until) }));
  return parts.join(' · ');
}

/**
 * Everyone registered in one round. `entries` are {person, access, samples}; `photos` holds an
 * image URL (or null) for each.
 */
export function batchDoneView(entries, photos, skipped) {
  const node = view('view-batch-done');
  const count = entries.length;
  fill(node, {
    kicker: t('kiosk.batch.kicker', { count }),
    headline: t('kiosk.batch.headline', { count }),
    message: [t('kiosk.batch.message'), skipped ? t('kiosk.batch.skipped', { count: skipped }) : null].filter(Boolean).join(' '),
  });
  $('[data-slot="list"]', node).replaceChildren(...entries.map((entry, i) => {
    const { person, access } = entry;
    const tone = access?.granted ? 'in' : person.status === 'pending' ? 'refused' : 'out';
    const about = [roleLabel(person), isMember(person) && subteamLabel(person.subteam), person.member_id].filter(Boolean).join(' · ');
    return h('li', { class: 'group-item', dataset: { tone } },
      h('div', { class: 'group-photo' }, photos[i] && h('img', { src: photos[i], alt: '' })),
      h('div', { class: 'group-body' },
        h('p', { class: 'group-name' }, person.full_name),
        h('p', { class: 'group-about' }, about),
        h('p', { class: 'group-verdict' }, h('span', { class: 'verdict-mark', 'aria-hidden': 'true' }), registeredLine(entry))));
  }));
  return node;
}
