// Overview: the day at a glance — figures, approvals, who is inside, latest scans.
import { api, isAbort } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatStamp, formatTime, timeAgo } from '../lib/format.js';
import { errorText, t, tNodes } from '../lib/i18n.js';
import { confirmDialog, toast, withBusy } from '../lib/ui.js';
import {
  emptyLine, eventKind, eventName, eventReason, marker, personPortrait, roleTag, sectionHead, subteamLabel,
} from './shared.js';
import { downloadExport } from './system.js';

const REFRESH_MS = 15000;

function figure(label, value, note) {
  return h('div', { class: 'figure' },
    h('p', { class: 'eyebrow' }, label),
    h('p', { class: 'figure-value' }, value instanceof Node ? value : String(value)),
    h('p', { class: 'figure-note' }, note));
}

function figures(stats) {
  const { site } = stats;
  const hours = Math.round(stats.team_hours_week / 3600);
  return h('section', { class: 'figures', 'aria-label': t('admin.overview.figures') },
    figure(t('admin.overview.inWorkshop'), stats.inside, site.mentor_needed
      ? h('span', { class: 'tone-danger' }, t('kiosk.site.noMentor'))
      : t('team.counts', { students: site.students_inside, mentors: site.mentors_inside, guests: site.guests_inside })),
    figure(t('admin.overview.members'), stats.users, stats.pending
      ? h('span', { class: 'tone-danger' }, t('admin.overview.awaiting', { count: stats.pending }))
      : t('admin.overview.membersNote', { students: stats.students, mentors: stats.mentors })),
    figure(t('admin.overview.guests'), stats.guests, stats.expired_guests
      ? h('span', { class: 'tone-danger' }, t('admin.overview.passesExpired', { count: stats.expired_guests }))
      : t('admin.overview.allValid')),
    figure(t('admin.overview.teamHours'), h('span', {}, String(hours), h('small', {}, 'h')), t('admin.overview.teamHoursNote')));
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
        h('button', { class: 'btn btn-sm btn-primary', dataset: { requires: 'mentor' }, type: 'button', onclick: (e) => onApprove(p, e.currentTarget) }, t('admin.overview.approve')))))));
}

function insideSection(inside, onSignOutAll) {
  return h('section', {},
    sectionHead(t('admin.overview.insideNow'),
      inside.length
        ? h('button', { class: 'btn btn-sm btn-quiet', dataset: { requires: 'mentor' }, type: 'button', onclick: (e) => onSignOutAll(e.currentTarget) }, t('admin.overview.signOutAll'))
        : h('span', { class: 'eyebrow' }, t('admin.overview.peopleCount', { count: 0 }))),
    inside.length
      ? h('ul', { class: 'roster' }, inside.map((p) => h('li', {},
        personPortrait(p, 36),
        h('div', { class: 'who' },
          h('strong', {}, p.full_name),
          h('span', {}, [
            p.member_id,
            p.person_type === 'guest'
              ? p.host_name && t('admin.overview.visitingHost', { host: p.host_name })
              : subteamLabel(p.subteam) ?? p.job_title,
          ].filter(Boolean).join(' · '))),
        h('div', { class: 'when' }, roleTag(p), h('div', {}, t('admin.overview.since', { time: formatTime(p.last_seen_at) }))))))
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
          h('span', { class: 'what' }, h('strong', {}, eventName(e)), reason && h('span', {}, ` — ${reason}`)),
          h('span', { class: `result ${kind.cls}` }, kind.label));
      }))
      : emptyLine(t('admin.overview.noScans')));
}

export default {
  titleKey: 'admin.nav.overview',
  headingKey: 'admin.overview.heading',
  ledeKey: 'admin.overview.lede',

  async render(view, { signal, setActions }) {
    setActions(
      h('button', {
        class: 'btn',
        type: 'button',
        onclick: (event) => withBusy(event.currentTarget, async () => {
          try {
            toast(t('admin.system.exported', { name: await downloadExport() }), 'success');
          } catch (err) { toast(errorText(err), 'error'); }
        }),
      }, t('admin.system.export')),
      h('a', { class: 'btn btn-primary', dataset: { requires: 'mentor' }, href: '#/people?new=1' }, t('admin.overview.addPerson')),
    );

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

      const signOutAll = async (button) => {
        const ok = await confirmDialog({
          title: t('admin.overview.signOutTitle'),
          message: t('admin.overview.signOutText'),
          confirmText: t('admin.overview.signOutAll'),
          danger: true,
        });
        if (!ok) return;
        await withBusy(button, async () => {
          try {
            const result = await api.post('/api/admin/maintenance/sign-out-everyone');
            toast(t('admin.overview.signedOut', { count: result.count ?? 0 }), 'success');
            await load();
          } catch (err) {
            toast(errorText(err), 'error');
          }
        });
      };

      view.replaceChildren(...[
        stats.late_night_names.length > 0 && h('div', { class: 'notice notice-night', role: 'alert' },
          h('span', { class: 'sq' }),
          h('p', {}, h('strong', {}, t('admin.inout.lateTitle', { count: stats.late_night_names.length })), ' ',
            stats.late_night_names.join(t('common.listSeparator'))),
          h('a', { class: 'btn btn-sm btn-danger', href: '#/presence' }, t('admin.inout.open'))),
        stats.site.mentor_needed && h('div', { class: 'notice', role: 'alert' },
          h('span', { class: 'sq' }),
          h('p', {}, h('strong', {}, t('admin.overview.noMentor')), ' ',
            t('admin.overview.noMentorText', { count: stats.site.students_inside }))),
        system.default_admin_password && h('div', { class: 'notice', role: 'alert' },
          h('span', { class: 'sq' }),
          h('p', {}, h('strong', {}, t('admin.overview.defaultPassword')), ' ',
            ...tNodes('admin.overview.defaultPasswordText', {
              a: h('code', {}, 'FC_ADMIN_PASSWORD'),
              b: h('code', {}, 'FC_SECRET_KEY'),
            })),
          h('a', { class: 'btn btn-sm btn-danger', href: '#/system' }, t('admin.overview.seeSettings'))),
        stats.unregistered_today > 0 && h('div', { class: 'notice notice-info' },
          h('span', { class: 'sq' }),
          h('p', {}, h('strong', {}, t('admin.captures.todayTitle', { count: stats.unregistered_today })), ' ',
            t('admin.captures.todayText')),
          h('a', { class: 'btn btn-sm', href: '#/presence' }, t('admin.captures.review'))),
        figures(stats),
        h('div', { class: 'columns' },
          h('div', { class: 'stack' }, pendingSection(pending, approve), insideSection(inside, signOutAll)),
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
