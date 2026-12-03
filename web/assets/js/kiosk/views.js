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
const clearanceList = (keys) => keys.map((key) => t(`team.clearances.${key}`)).join(' · ');
const isMember = (person) => person.person_type === 'user';
const isStudent = (person) => isMember(person) && person.role !== 'mentor';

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
  strip.dataset.tone = site.mentor_needed ? 'danger' : '';
  fill(strip, {
    'site-label': site.mentor_needed ? t('kiosk.site.noMentor') : t('kiosk.site.label'),
    'site-counts': someone
      ? t('team.counts', { students: site.students_inside, mentors: site.mentors_inside, guests: site.guests_inside })
      : t('kiosk.site.empty'),
    'site-warning': site.mentor_needed ? t('kiosk.site.noMentorText') : null,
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

/** The greeting after a successful match (granted or refused). */
export function resultView({ person, access, similarity, hours, points, site }, { duration }) {
  const node = view('view-result');
  const time = formatTime(access.at);
  const member = isMember(person);
  let tone; let kicker; let salutation; let title; let text; let warn = false;

  if (!access.granted) {
    tone = 'refused';
    kicker = t('kiosk.result.refused', { time });
    salutation = t('kiosk.result.sorry');
    [title, text] = REFUSALS[access.code]?.(person)
      ?? [t('kiosk.result.refusedTitle'), t('kiosk.result.refusedText')];
  } else if (access.direction === 'in') {
    tone = 'in';
    kicker = t('kiosk.result.entry', { time });
    salutation = t('kiosk.result.salutation', { greeting: greeting() });
    title = t(access.repeat ? 'kiosk.result.alreadyIn' : 'kiosk.result.checkedIn', { time });
    // A student walking into a workshop with no mentor is told to keep off the machines.
    warn = isStudent(person) && Boolean(site?.mentor_needed);
    text = warn ? t('kiosk.noMentorEntry') : t(access.repeat ? 'kiosk.result.noNeed' : 'kiosk.safety');
  } else {
    tone = 'out';
    kicker = t('kiosk.result.exit', { time });
    salutation = t('kiosk.result.goodbye');
    title = t(access.repeat ? 'kiosk.result.alreadyOut' : 'kiosk.result.checkedOut', { time });
    text = t(access.repeat ? 'kiosk.result.noNeed' : 'kiosk.result.seeYou');
  }

  const clearances = person.clearances ?? [];
  let cleared = null;
  if (member && clearances.length) cleared = clearanceList(clearances);
  else if (isStudent(person)) cleared = t('kiosk.notCleared');

  fill(node, {
    kicker,
    greeting: salutation,
    name: person.full_name,
    'member-id': person.member_id,
    position: person.job_title,
    cleared,
    'department-label': t(member ? (person.role === 'mentor' ? 'kiosk.register.organisation' : 'kiosk.register.department') : 'kiosk.register.org'),
    department: person.department,
    host: member ? null : person.host_name,
    'valid-until': !member && person.valid_until ? formatWhen(person.valid_until) : null,
    note: person.description,
    'verdict-title': title,
    'verdict-text': text,
    meta: t('kiosk.result.meta', { type: roleLabel(person), percent: percent(similarity) }),
  });
  if (isStudent(person) && !clearances.length) $('[data-field="cleared"]', node).classList.add('warn');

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
  if (warn) verdict.dataset.warn = '';
  $('[data-slot="countdown"]', node).style.setProperty('--duration', `${duration}ms`);
  return node;
}

/* ------------------------------------------------------------- unknown */

/** Where the kiosk serves a face it just saved (only for a short while after saving it). */
export const capturePhotoUrl = (capture) => `/api/kiosk/captures/${encodeURIComponent(capture.token)}/photo`;

export function unknownView(config, capture = null) {
  const node = view('view-unknown');
  fill(node, {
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

export function registerView(config, type, capture = null) {
  const form = view('view-register');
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
  applyType(form, config, type);
  return form;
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
