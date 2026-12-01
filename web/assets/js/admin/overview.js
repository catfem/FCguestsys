// Overview: the day at a glance — figures, approvals, who is inside, latest scans.
import { api, isAbort } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatStamp, formatTime, timeAgo } from '../lib/format.js';
import { errorText, t, tNodes } from '../lib/i18n.js';
import { toast } from '../lib/ui.js';
import {
  emptyLine, eventKind, eventReason, marker, personPortrait, sectionHead, typeTag,
} from './shared.js';

const REFRESH_MS = 15000;

function figure(label, value, note) {
  return h('div', { class: 'figure' },
    h('p', { class: 'eyebrow' }, label),
    h('p', { class: 'figure-value' }, String(value)),
    h('p', { class: 'figure-note' }, note));
}

function figures(stats) {
  return h('section', { class: 'figures', 'aria-label': t('admin.overview.figures') },
    figure(t('admin.overview.inBuilding'), stats.inside, t('admin.overview.onFile', { count: stats.users + stats.guests })),
    figure(t('admin.overview.users'), stats.users, stats.pending
      ? h('span', { class: 'tone-danger' }, t('admin.overview.awaiting', { count: stats.pending }))
      : t('admin.overview.allApproved')),
    figure(t('admin.overview.guests'), stats.guests, stats.expired_guests
      ? h('span', { class: 'tone-danger' }, t('admin.overview.passesExpired', { count: stats.expired_guests }))
      : t('admin.overview.allValid')),
    figure(t('admin.overview.scans24h'), stats.events_24h,
      t('admin.overview.admittedRefused', { granted: stats.granted_24h, denied: stats.denied_24h })));
}

function pendingSection(pending, onApprove) {
  if (!pending.length) return null;
  return h('section', {},
    sectionHead(t('admin.overview.waiting'), h('span', { class: 'eyebrow' }, t('admin.overview.profiles', { count: pending.length }))),
    h('ul', { class: 'roster' }, pending.map((p) => h('li', {},
      personPortrait(p, 36),
      h('div', { class: 'who' },
        h('strong', {}, p.full_name),
        h('span', {}, [p.job_title, p.department, t('admin.overview.registeredAgo', { ago: timeAgo(p.created_at) })].filter(Boolean).join(' · '))),
      h('div', { class: 'actions' },
        h('a', { class: 'btn btn-sm btn-quiet', href: `#/people?view=pending&q=${encodeURIComponent(p.full_name)}` }, t('admin.overview.review')),
        h('button', { class: 'btn btn-sm btn-primary', type: 'button', onclick: (e) => onApprove(p, e.currentTarget) }, t('admin.overview.approve')))))));
}

function insideSection(inside) {
  return h('section', {},
    sectionHead(t('admin.overview.insideNow'), h('span', { class: 'eyebrow' }, t('admin.overview.peopleCount', { count: inside.length }))),
    inside.length
      ? h('ul', { class: 'roster' }, inside.map((p) => h('li', {},
        personPortrait(p, 36),
        h('div', { class: 'who' },
          h('strong', {}, p.full_name),
          h('span', {}, [
            p.member_id,
            p.person_type === 'guest' ? p.host_name && t('admin.overview.visitingHost', { host: p.host_name }) : p.job_title,
          ].filter(Boolean).join(' · '))),
        h('div', { class: 'when' }, typeTag(p.person_type), h('div', {}, t('admin.overview.since', { time: formatTime(p.last_seen_at) }))))))
      : emptyLine(t('admin.overview.nobodyInside')));
}

function latestSection(events) {
  return h('section', {},
    sectionHead(t('admin.overview.latest'), h('a', { class: 'link-action small', href: '#/log' }, t('admin.overview.fullLog'))),
    events.length
      ? h('ol', { class: 'timeline' }, events.map((e) => {
        const kind = eventKind(e);
        const reason = eventReason(e);
        const stamp = new Date(e.created_at).toDateString() === new Date().toDateString()
          ? formatTime(e.created_at)
          : formatStamp(e.created_at);
        return h('li', {},
          h('span', { class: 't' }, stamp),
          marker(kind.cls),
          h('span', { class: 'what' }, h('strong', {}, e.person_name), reason && h('span', {}, ` — ${reason}`)),
          h('span', { class: `result ${kind.cls}` }, kind.label));
      }))
      : emptyLine(t('admin.overview.noScans')));
}

export default {
  titleKey: 'admin.nav.overview',
  headingKey: 'admin.overview.heading',
  ledeKey: 'admin.overview.lede',

  async render(view, { signal, setActions }) {
    setActions(h('a', { class: 'btn btn-primary', href: '#/people?new=1' }, t('admin.overview.addPerson')));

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
          toast(t('admin.overview.approved', { name: person.full_name }), 'success');
          await load();
        } catch (err) {
          button.disabled = false;
          toast(errorText(err), 'error');
        }
      };

      view.replaceChildren(...[
        system.default_admin_password && h('div', { class: 'notice', role: 'alert' },
          h('span', { class: 'sq' }),
          h('p', {}, h('strong', {}, t('admin.overview.defaultPassword')), ' ',
            ...tNodes('admin.overview.defaultPasswordText', {
              a: h('code', {}, 'FC_ADMIN_PASSWORD'),
              b: h('code', {}, 'FC_SECRET_KEY'),
            })),
          h('a', { class: 'btn btn-sm btn-danger', href: '#/system' }, t('admin.overview.seeSettings'))),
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
