// Overview: the day at a glance — figures, approvals, who is inside, latest scans.
import { api, isAbort } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatStamp, formatTime, plural, timeAgo } from '../lib/format.js';
import { toast } from '../lib/ui.js';
import {
  emptyLine, eventKind, marker, personPortrait, sectionHead, typeTag,
} from './shared.js';

const REFRESH_MS = 15000;

function figure(label, value, note) {
  return h('div', { class: 'figure' },
    h('p', { class: 'eyebrow' }, label),
    h('p', { class: 'figure-value' }, String(value)),
    h('p', { class: 'figure-note' }, note));
}

function figures(stats) {
  const onFile = stats.users + stats.guests;
  return h('section', { class: 'figures', 'aria-label': 'Figures' },
    figure('In the building', stats.inside, `of ${plural(onFile, 'person', 'people')} on file`),
    figure('Users', stats.users, stats.pending
      ? h('span', { class: 'tone-danger' }, `${stats.pending} awaiting approval`)
      : 'All approved'),
    figure('Guests', stats.guests, stats.expired_guests
      ? h('span', { class: 'tone-danger' }, `${plural(stats.expired_guests, 'pass', 'passes')} expired`)
      : 'All passes valid'),
    figure('Scans, last 24 h', stats.events_24h, `${stats.granted_24h} admitted · ${stats.denied_24h} refused`));
}

function pendingSection(pending, onApprove) {
  if (!pending.length) return null;
  return h('section', {},
    sectionHead('Waiting for approval', h('span', { class: 'eyebrow' }, plural(pending.length, 'profile'))),
    h('ul', { class: 'roster' }, pending.map((p) => h('li', {},
      personPortrait(p, 36),
      h('div', { class: 'who' },
        h('strong', {}, p.full_name),
        h('span', {}, [p.job_title, p.department, `registered ${timeAgo(p.created_at)}`].filter(Boolean).join(' · '))),
      h('div', { class: 'actions' },
        h('a', { class: 'btn btn-sm btn-quiet', href: `#/people?view=pending&q=${encodeURIComponent(p.full_name)}` }, 'Review'),
        h('button', { class: 'btn btn-sm btn-primary', type: 'button', onclick: (e) => onApprove(p, e.currentTarget) }, 'Approve'))))));
}

function insideSection(inside) {
  return h('section', {},
    sectionHead('In the building now', h('span', { class: 'eyebrow' }, plural(inside.length, 'person', 'people'))),
    inside.length
      ? h('ul', { class: 'roster' }, inside.map((p) => h('li', {},
        personPortrait(p, 36),
        h('div', { class: 'who' },
          h('strong', {}, p.full_name),
          h('span', {}, [p.member_id, p.person_type === 'guest' ? p.host_name && `visiting ${p.host_name}` : p.job_title]
            .filter(Boolean).join(' · '))),
        h('div', { class: 'when' }, typeTag(p.person_type), h('div', {}, `since ${formatTime(p.last_seen_at)}`)))))
      : emptyLine('Nobody is signed in right now.'));
}

function latestSection(events) {
  return h('section', {},
    sectionHead('Latest scans', h('a', { class: 'link-action small', href: '#/log' }, 'Full access log')),
    events.length
      ? h('ol', { class: 'timeline' }, events.map((e) => {
        const kind = eventKind(e);
        return h('li', {},
          h('span', { class: 't' }, formatStamp(e.created_at).replace('Today, ', '')),
          marker(kind.cls),
          h('span', { class: 'what' }, h('strong', {}, e.person_name), e.reason && h('span', {}, ` — ${e.reason}`)),
          h('span', { class: `result ${kind.cls}` }, kind.label));
      }))
      : emptyLine('No scans recorded yet. They appear here as people use the kiosk.'));
}

export default {
  title: 'Overview',
  heading: 'Today at the front desk',
  lede: 'Refreshes every 15 seconds.',

  async render(view, { signal, setActions }) {
    setActions(h('a', { class: 'btn btn-primary', href: '#/people?new=1' }, 'Add a person'));

    const load = async () => {
      const opts = { signal };
      const [stats, system, inside, pending, events] = await Promise.all([
        api.get('/api/admin/stats', null, opts),
        api.get('/api/admin/system', null, opts),
        api.get('/api/admin/people', { inside: true }, opts),
        api.get('/api/admin/people', { status: 'pending' }, opts),
        api.get('/api/admin/events', { limit: 12 }, opts),
      ]);

      const approve = async (person, button) => {
        button.disabled = true;
        try {
          await api.patch(`/api/admin/people/${person.id}`, { status: 'active' });
          toast(`${person.full_name} can now sign in.`, 'success');
          await load();
        } catch (err) {
          button.disabled = false;
          toast(err.message, 'error');
        }
      };

      view.replaceChildren(...[
        system.default_admin_password && h('div', { class: 'notice', role: 'alert' },
          h('span', { class: 'sq' }),
          h('p', {}, h('strong', {}, 'The admin password is still the default. '),
            'Set ', h('code', {}, 'FC_ADMIN_PASSWORD'), ' and ', h('code', {}, 'FC_SECRET_KEY'),
            ' before this kiosk is used by the public.'),
          h('a', { class: 'btn btn-sm btn-danger', href: '#/system' }, 'See settings')),
        figures(stats),
        h('div', { class: 'columns' },
          h('div', { class: 'stack' }, pendingSection(pending, approve), insideSection(inside)),
          latestSection(events.items)),
      ].filter(Boolean));
    };

    await load();
    const timer = setInterval(() => {
      if (!document.hidden) load().catch((err) => { if (!isAbort(err)) console.warn('Refresh failed:', err.message); });
    }, REFRESH_MS);
    return () => clearInterval(timer);
  },
};
