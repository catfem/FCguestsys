// Panel views. Each function clones a <template> from index.html and fills in the copy.
import { $, $$, fill, fromTemplate, h } from '../lib/dom.js';
import { firstName, formatTime, formatWhen, greeting, percent } from '../lib/format.js';
import { hydrateIcons } from '../lib/ui.js';

export const idleView = () => fromTemplate('view-idle');

const REFUSALS = {
  expired: (person) => [
    'Guest pass expired',
    `Your pass ended ${person.valid_until ? `at ${formatWhen(person.valid_until)}` : 'earlier'}. Ask reception to extend it.`,
  ],
  pending: () => [
    'Waiting for approval',
    'An administrator has not approved your profile yet. Reception can approve it now.',
  ],
  disabled: () => [
    'Access switched off',
    'Your access to this building has been turned off. Please speak to reception.',
  ],
};

/** The greeting after a successful match (granted or refused). */
export function resultView({ person, access, similarity }, { duration }) {
  const view = fromTemplate('view-result');
  const time = formatTime(access.at);
  const guest = person.person_type === 'guest';
  let tone; let kicker; let salutation; let title; let text;

  if (!access.granted) {
    tone = 'refused';
    kicker = `Not admitted · ${time}`;
    salutation = 'Sorry,';
    [title, text] = REFUSALS[access.code]?.(person) ?? ['Not admitted', access.reason ?? 'Please speak to reception.'];
  } else if (access.direction === 'in') {
    tone = 'in';
    kicker = `Entry · ${time}`;
    salutation = `${greeting()},`;
    title = access.repeat ? `You checked in at ${time}.` : `Checked in at ${time}.`;
    text = access.repeat ? 'No need to scan again.' : 'Have a good day.';
  } else {
    tone = 'out';
    kicker = `Exit · ${time}`;
    salutation = 'Goodbye,';
    title = access.repeat ? `You checked out at ${time}.` : `Checked out at ${time}.`;
    text = access.repeat ? 'No need to scan again.' : 'See you next time.';
  }

  fill(view, {
    kicker,
    greeting: salutation,
    name: person.full_name,
    'member-id': person.member_id,
    position: person.job_title,
    'department-label': guest ? 'Company' : 'Department',
    department: person.department,
    host: guest ? person.host_name : null,
    'valid-until': guest && person.valid_until ? formatWhen(person.valid_until) : null,
    note: person.description,
    'verdict-title': title,
    'verdict-text': text,
    meta: `${guest ? 'Guest' : 'User'} · match ${percent(similarity)}`,
  });
  $('[data-slot="kicker-mark"]', view).dataset.tone = tone;
  $('[data-slot="verdict"]', view).dataset.tone = tone;
  $('[data-slot="countdown"]', view).style.setProperty('--duration', `${duration}ms`);
  return view;
}

export function unknownView(config) {
  const view = fromTemplate('view-unknown');
  fill(view, {
    'guest-option': `Guest pass for ${config.guest_pass_hours} hours. Takes about 30 seconds.`,
    'user-option': config.require_user_approval
      ? 'Profile with your ID and position. An administrator approves it before you can sign in.'
      : 'Profile with your ID and position. You can sign in straight away.',
  });
  return view;
}

export function registerView(config, type) {
  const form = fromTemplate('view-register');
  hydrateIcons(form);
  const seconds = Math.max(2, Math.round((config.registration_samples * 450 + 600) / 1000));
  fill(form, {
    'photo-note': `We take ${config.registration_samples} photos over about ${seconds} seconds. `
      + 'Keep your face inside the dashed frame and turn your head slightly between photos.',
  });
  applyType(form, config, type);
  return form;
}

/** Switch the registration form between guest and user fields. */
export function applyType(form, config, type) {
  form.dataset.type = type;
  $$('.type-tabs button', form).forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.type === type)));
  $$('[data-for]', form).forEach((field) => {
    const active = field.dataset.for === type;
    field.hidden = !active;
    $$('input, textarea', field).forEach((input) => { input.disabled = !active; });
  });
  const name = form.elements.full_name;
  name.placeholder = name.dataset[type === 'guest' ? 'placeholderGuest' : 'placeholderUser'];

  const passEnds = new Date(Date.now() + config.guest_pass_hours * 3600 * 1000);
  fill(form, type === 'guest'
    ? {
      title: 'Guest registration',
      subtitle: `Your pass will work until ${formatWhen(passEnds)}.`,
    }
    : {
      title: 'New user profile',
      subtitle: config.require_user_approval
        ? 'An administrator approves new profiles before the door lets you in.'
        : 'You can sign in as soon as you are registered.',
    });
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
  const view = fromTemplate('view-success');
  const guest = person.person_type === 'guest';
  const pending = person.status === 'pending';

  let message;
  if (guest) message = `Your pass works until ${formatWhen(person.valid_until)}. Look at the camera to sign in.`;
  else if (pending) message = 'An administrator needs to approve your profile before you can sign in. Ask reception if you need access today.';
  else message = 'Look at the camera to sign in.';

  fill(view, {
    'first-name': firstName(person.full_name),
    message,
    'pass-kind': guest ? 'Guest pass' : 'User profile',
    'pass-site': config.location_name,
    name: person.full_name,
    'member-id': person.member_id,
    'valid-until': guest ? formatWhen(person.valid_until) : null,
    host: guest ? person.host_name : null,
    position: guest ? null : person.job_title,
    status: guest ? null : pending ? 'Awaiting approval' : 'Active',
    samples: `${samples} of ${config.registration_samples}`,
  });
  if (photoUrl) $('[data-slot="photo"]', view).append(h('img', { src: photoUrl, alt: '' }));
  return view;
}
