// Dashboard: headline numbers, who is inside, and recent activity.
import { api } from '../api.js';
import { icon } from '../icons.js';
import { h, timeAgo } from '../ui.js';
import { card, emptyState, eventIcon, eventLabel, loading, personAvatar, typeBadge } from './widgets.js';

const REFRESH_MS = 10000;

function stat(label, value, iconName, tone, foot) {
  return h('div', { class: 'card stat' },
    h('div', { class: 'stat-top' }, label, h('span', { class: 'stat-icon', dataset: { tone } }, icon(iconName))),
    h('div', { class: 'stat-value' }, String(value)),
    h('div', { class: 'stat-foot' }, foot),
  );
}

function insideList(people) {
  if (!people.length) return emptyState('building', 'Nobody is inside', 'People appear here after checking in.');
  return h('ul', { class: 'list' }, people.map((p) =>
    h('li', { class: 'list-item' },
      personAvatar(p, 34),
      h('div', { class: 'grow' },
        h('strong', {}, p.full_name),
        h('span', {}, [p.job_title, p.member_id].filter(Boolean).join(' · ') || '—'),
      ),
      typeBadge(p.person_type),
      h('span', { class: 'faint hide-sm' }, timeAgo(p.last_seen_at)),
    )));
}

function activityList(events) {
  if (!events.length) return emptyState('clock', 'No activity yet', 'Scans at the kiosk will show up here.');
  return h('ul', { class: 'list' }, events.map((e) =>
    h('li', { class: 'list-item' },
      eventIcon(e),
      h('div', { class: 'grow' },
        h('strong', {}, e.person_name),
        h('span', {}, e.granted ? eventLabel(e) : e.reason ?? 'Denied'),
      ),
      h('span', { class: 'faint' }, timeAgo(e.created_at)),
    )));
}

export default {
  title: 'Dashboard',
  subtitle: 'Live overview of the space',

  async render(view, { setActions }) {
    view.append(loading());
    setActions(h('a', { class: 'btn', href: '#/people' }, icon('userPlus'), 'Add person'));

    const refresh = async () => {
      const [stats, system, inside, events] = await Promise.all([
        api.get('/api/admin/stats'),
        api.get('/api/admin/system'),
        api.get('/api/admin/people', { inside: true }),
        api.get('/api/admin/events', { limit: 8 }),
      ]);

      const nodes = [];
      if (system.default_admin_password) {
        nodes.push(h('div', { class: 'alert' }, icon('alert'),
          h('div', {}, h('strong', {}, 'Default admin password in use. '),
            'Set FC_ADMIN_PASSWORD (and FC_SECRET_KEY) in your environment before going live.')));
      }
      nodes.push(
        h('div', { class: 'stat-grid' },
          stat('Inside now', stats.inside, 'building', 'success', 'Currently checked in'),
          stat('Users', stats.users, 'badge', 'primary', stats.pending ? `${stats.pending} pending approval` : 'Registered users'),
          stat('Guests', stats.guests, 'ticket', 'warning', stats.expired_guests ? `${stats.expired_guests} expired passes` : 'All passes valid'),
          stat('Scans · 24h', stats.events_24h, 'scan', 'info', `${stats.granted_24h} granted · ${stats.denied_24h} denied`),
        ),
        h('div', { class: 'split' },
          card('Currently inside', insideList(inside), h('span', { class: 'badge' }, String(inside.length))),
          card('Recent activity', activityList(events.items), h('a', { class: 'btn btn-sm btn-ghost', href: '#/events' }, 'View all')),
        ),
      );
      view.replaceChildren(...nodes);
    };

    await refresh();
    const timer = setInterval(() => refresh().catch(() => {}), REFRESH_MS);
    return () => clearInterval(timer);
  },
};
