// Panel views. Each function clones a <template> from index.html, translates its static text
// and fills in the dynamic copy in the current language.
import { $, $$, fill, fromTemplate, h } from '../lib/dom.js';
import { firstName, formatTime, formatWhen, greeting, percent } from '../lib/format.js';
import { t, tNodes, translateDom } from '../lib/i18n.js';
import { hydrateIcons } from '../lib/ui.js';

function view(templateId) {
  const node = fromTemplate(templateId);
  translateDom(node);
  hydrateIcons(node);
  return node;
}

export const idleView = () => view('view-idle');

const REFUSALS = {
  expired: (person) => [
    t('kiosk.result.expiredTitle'),
    t('kiosk.result.expiredText', { when: person.valid_until ? formatWhen(person.valid_until) : '—' }),
  ],
  pending: () => [t('kiosk.result.pendingTitle'), t('kiosk.result.pendingText')],
  disabled: () => [t('kiosk.result.disabledTitle'), t('kiosk.result.disabledText')],
};

/** The greeting after a successful match (granted or refused). */
export function resultView({ person, access, similarity }, { duration }) {
  const node = view('view-result');
  const time = formatTime(access.at);
  const guest = person.person_type === 'guest';
  let tone; let kicker; let salutation; let title; let text;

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
    text = t(access.repeat ? 'kiosk.result.noNeed' : 'kiosk.result.goodDay');
  } else {
    tone = 'out';
    kicker = t('kiosk.result.exit', { time });
    salutation = t('kiosk.result.goodbye');
    title = t(access.repeat ? 'kiosk.result.alreadyOut' : 'kiosk.result.checkedOut', { time });
    text = t(access.repeat ? 'kiosk.result.noNeed' : 'kiosk.result.seeYou');
  }

  fill(node, {
    kicker,
    greeting: salutation,
    name: person.full_name,
    'member-id': person.member_id,
    position: person.job_title,
    'department-label': t(guest ? 'kiosk.result.company' : 'kiosk.result.department'),
    department: person.department,
    host: guest ? person.host_name : null,
    'valid-until': guest && person.valid_until ? formatWhen(person.valid_until) : null,
    note: person.description,
    'verdict-title': title,
    'verdict-text': text,
    meta: t('kiosk.result.meta', { type: t(guest ? 'common.guest' : 'common.user'), percent: percent(similarity) }),
  });
  $('[data-slot="kicker-mark"]', node).dataset.tone = tone;
  $('[data-slot="verdict"]', node).dataset.tone = tone;
  $('[data-slot="countdown"]', node).style.setProperty('--duration', `${duration}ms`);
  return node;
}

export function unknownView(config) {
  const node = view('view-unknown');
  fill(node, {
    'guest-option': t('kiosk.unknown.guestText', { hours: config.guest_pass_hours }),
    'user-option': t(config.require_user_approval ? 'kiosk.unknown.userTextApproval' : 'kiosk.unknown.userText'),
  });
  return node;
}

export function registerView(config, type) {
  const form = view('view-register');
  applyType(form, config, type);
  return form;
}

/**
 * Switch the registration form between guest and user fields. Also re-fills the dynamic copy,
 * so it doubles as "re-translate this form" after a language change (typed values are kept).
 */
export function applyType(form, config, type) {
  form.dataset.type = type;
  $$('.type-tabs button', form).forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.type === type)));
  $$('[data-for]', form).forEach((field) => {
    const active = field.dataset.for === type;
    field.hidden = !active;
    $$('input, textarea', field).forEach((input) => { input.disabled = !active; });
  });
  form.elements.full_name.placeholder = t(type === 'guest' ? 'kiosk.register.phGuestName' : 'kiosk.register.phUserName');

  const seconds = Math.max(2, Math.round((config.registration_samples * 450 + 600) / 1000));
  const passEnds = new Date(Date.now() + config.guest_pass_hours * 3600 * 1000);
  fill(form, {
    title: t(type === 'guest' ? 'kiosk.register.guestTitle' : 'kiosk.register.userTitle'),
    subtitle: type === 'guest'
      ? t('kiosk.register.guestSubtitle', { when: formatWhen(passEnds) })
      : t(config.require_user_approval ? 'kiosk.register.userSubtitleApproval' : 'kiosk.register.userSubtitle'),
    'photo-note': t('kiosk.register.photoNote', { count: config.registration_samples, seconds }),
  });
  $('[data-field="id-hint"]', form).replaceChildren(
    ...tNodes('kiosk.register.idHint', { example: h('span', { class: 'mono nobr' }, 'U-00012') }),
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

export function successView({ person, samples, photoUrl, config }) {
  const node = view('view-success');
  const guest = person.person_type === 'guest';
  const pending = person.status === 'pending';

  let message;
  if (guest) message = t('kiosk.success.guestMessage', { when: formatWhen(person.valid_until) });
  else if (pending) message = t('kiosk.success.pendingMessage');
  else message = t('kiosk.success.activeMessage');

  $('[data-slot="headline"]', node).replaceChildren(
    ...tNodes('kiosk.success.headline', { name: h('em', {}, firstName(person.full_name)) }),
  );
  fill(node, {
    message,
    'pass-kind': t(guest ? 'kiosk.success.guestPass' : 'kiosk.success.userProfile'),
    'pass-site': config.location_name,
    name: person.full_name,
    'member-id': person.member_id,
    'valid-until': guest ? formatWhen(person.valid_until) : null,
    host: guest ? person.host_name : null,
    position: guest ? null : person.job_title,
    status: guest ? null : t(pending ? 'kiosk.success.awaitingApproval' : 'kiosk.success.active'),
    samples: t('kiosk.success.samples', { saved: samples, total: config.registration_samples }),
  });
  if (photoUrl) $('[data-slot="photo"]', node).append(h('img', { src: photoUrl, alt: '' }));
  return node;
}
