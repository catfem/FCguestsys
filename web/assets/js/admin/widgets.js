// Small presentational helpers shared by admin views.
import { icon } from '../icons.js';
import { avatar, h } from '../ui.js';

export const STATUS_LABELS = { active: 'Active', pending: 'Pending', disabled: 'Disabled' };

export function typeBadge(type) {
  return type === 'guest'
    ? h('span', { class: 'badge badge-warning' }, 'Guest')
    : h('span', { class: 'badge badge-primary' }, 'User');
}

export function isExpired(person) {
  return person.person_type === 'guest' && person.valid_until && new Date(person.valid_until) < new Date();
}

export function statusBadge(person) {
  if (isExpired(person)) return h('span', { class: 'badge badge-danger badge-dot' }, 'Expired');
  const tone = { active: 'success', pending: 'warning', disabled: 'danger' }[person.status];
  return h('span', { class: `badge badge-${tone} badge-dot` }, STATUS_LABELS[person.status]);
}

export function presence(isInside) {
  return h('span', { class: 'presence', dataset: { inside: String(isInside) } }, isInside ? 'Inside' : 'Outside');
}

export function personAvatar(person, size = 36) {
  const src = person.photo_sample_id ? `/api/admin/samples/${person.photo_sample_id}/image` : null;
  return avatar(person.full_name, { size, src });
}

export function eventIcon(event) {
  if (!event.granted) return h('span', { class: 'event-icon', dataset: { tone: 'denied' } }, icon('xCircle'));
  const name = event.direction === 'in' ? 'logIn' : 'logOut';
  return h('span', { class: 'event-icon', dataset: { tone: event.direction } }, icon(name));
}

export function eventLabel(event) {
  if (!event.granted) return 'Denied';
  return event.direction === 'in' ? 'Checked in' : 'Checked out';
}

export function emptyState(iconName, title, text) {
  return h('div', { class: 'empty' }, icon(iconName), h('strong', {}, title), text && h('span', {}, text));
}

export const loading = () => h('div', { class: 'loading' }, h('span', { class: 'spinner' }));

export function card(title, body, ...headerExtras) {
  return h('section', { class: 'card' },
    h('div', { class: 'card-header' }, h('h3', {}, title), ...headerExtras),
    body,
  );
}

export function debounce(fn, wait = 250) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}
