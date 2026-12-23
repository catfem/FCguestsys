// In & out: who is in the workshop right now, which team members are not, faces the kiosk did
// not recognise, and anyone still signed in after midnight (local time, Asia/Taipei = GMT+8).
import { api, isAbort } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatDate, formatDuration, formatStamp, formatTime, timeAgo, zoneOffset } from '../lib/format.js';
import { errorText, t } from '../lib/i18n.js';
import { confirmDialog, toast, withBusy } from '../lib/ui.js';
import { assignFace } from './assign-face.js';
import { openPersonEditor } from './person-editor.js';
import { captureUrl, emptyLine, filterTabs, personPortrait, roleTag, sectionHead, subteamLabel } from './shared.js';

const REFRESH_MS = 15000;
const FACE_VIEWS = [['today', 'admin.inout.todayTab'], ['all', 'admin.inout.allTab']];

const secondsSince = (iso, now) => Math.max(0, (now - new Date(iso)) / 1000);

function nightNotice(report) {
  const count = report.inside.length;
  if (!count || !report.after_closing) return null;
  const night = report.is_night;
  return h('div', { class: `notice ${night ? 'notice-night' : 'notice-info'}`, role: night ? 'alert' : null },
    h('span', { class: 'sq' }),
    h('p', {},
      h('strong', {}, night
        ? t('admin.inout.lateTitle', { count })
        : t('admin.inout.afterClosingTitle', { time: report.closing_time, count })),
      ' ', t(night ? 'admin.inout.lateText' : 'admin.inout.afterClosingText')));
}

function detailLine(p) {
  return [p.member_id, p.person_type === 'guest' ? t(`team.roles.${p.role ?? 'visitor'}`) : subteamLabel(p.subteam)]
    .filter(Boolean).join(' · ');
}

function insideSection(report, onSignOut) {
  const now = new Date(report.now);
  return h('section', { class: 'presence-in' },
    sectionHead(t('admin.inout.inside'), h('span', { class: 'eyebrow' }, t('admin.overview.peopleCount', { count: report.inside.length }))),
    report.inside.length
      ? h('ul', { class: 'roster roster-in' }, report.inside.map((p) => h('li', { class: p.late_night ? 'is-late' : null },
        personPortrait(p, 40),
        h('div', { class: 'who' },
          h('strong', {}, p.full_name),
          h('span', {}, detailLine(p))),
        h('div', { class: 'when' },
          h('div', { class: 'flags' },
            p.late_night && h('span', { class: 'tag tag-danger' }, t('admin.inout.flagLate')),
            !p.late_night && p.after_closing && h('span', { class: 'tag' }, t('admin.inout.flagAfterClosing')),
            roleTag(p)),
          h('div', { class: 'mono small' }, p.since
            ? t('admin.inout.sinceFor', { time: formatStamp(p.since), duration: formatDuration(secondsSince(p.since, now)) })
            : '—')),
        h('div', { class: 'actions' },
          h('button', { class: 'btn btn-sm btn-quiet', dataset: { requires: 'mentor' }, type: 'button', onclick: (e) => onSignOut(p, e.currentTarget) }, t('admin.inout.signOut'))))))
      : emptyLine(t('admin.inout.nobodyIn')));
}

function outSection(report) {
  return h('section', { class: 'presence-out' },
    sectionHead(t('admin.inout.out'), h('span', { class: 'eyebrow' }, t('admin.overview.peopleCount', { count: report.members_out.length }))),
    report.members_out.length
      ? h('ul', { class: 'out-list' }, report.members_out.map((p) => h('li', {},
        personPortrait(p, 28),
        h('span', { class: 'out-name' }, p.full_name),
        h('span', { class: 'out-when mono' }, p.last_seen_at ? t('admin.inout.lastIn', { when: timeAgo(p.last_seen_at) }) : t('admin.inout.neverIn')))))
      : emptyLine(t('admin.inout.everyoneIn')));
}

function faceCard(face, { onRegister, onAssign, onDelete }) {
  return h('li', { class: 'face-card' },
    h('div', { class: 'face-photo' }, h('img', { src: captureUrl(face.id), alt: t('admin.captures.photoAlt', { n: face.id }), loading: 'lazy' })),
    h('div', { class: 'face-body' },
      h('strong', {}, t('admin.captures.name', { n: face.id })),
      h('span', { class: 'mono small' }, t('admin.captures.lastSeen', { when: formatStamp(face.last_seen_at) })),
      h('span', { class: 'small muted' }, [
        t('admin.captures.sightings', { count: face.sightings }),
        t('admin.captures.firstSeen', { when: formatDate(face.first_seen_at) }),
      ].join(' · ')),
      face.suggestion && h('span', { class: 'face-suggestion small' },
        t('admin.captures.mayBe', { name: face.suggestion.full_name })),
      h('div', { class: 'face-actions' },
        h('button', { class: 'btn btn-sm btn-primary', dataset: { requires: 'admin' }, type: 'button', onclick: () => onRegister(face) }, t('admin.captures.register')),
        h('button', { class: 'btn btn-sm', dataset: { requires: 'admin' }, type: 'button', onclick: () => onAssign(face) },
          face.suggestion ? t('admin.captures.isName', { name: face.suggestion.full_name }) : t('admin.captures.assign')),
        h('button', { class: 'btn btn-sm btn-quiet', dataset: { requires: 'admin' }, type: 'button', onclick: (e) => onDelete(face, e.currentTarget) }, t('admin.captures.delete')))));
}

function lateNightsSection(report) {
  return h('section', {},
    sectionHead(t('admin.inout.lateNights'), h('span', { class: 'eyebrow' }, t('admin.inout.lateNightsNote'))),
    report.late_nights.length
      ? h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
        h('thead', {}, h('tr', {},
          h('th', {}, t('admin.inout.colNight')),
          h('th', {}, t('admin.inout.colName')),
          h('th', { class: 'hide-sm' }, t('admin.inout.colEntered')),
          h('th', {}, t('admin.inout.colNoted')))),
        h('tbody', {}, report.late_nights.map((row) => h('tr', {},
          h('td', { class: 'mono nowrap' }, formatDate(row.night)),
          h('td', {}, h('strong', {}, row.person_name)),
          h('td', { class: 'mono nowrap hide-sm' }, row.entered_at ? formatStamp(row.entered_at) : '—'),
          h('td', { class: 'mono nowrap' }, h('span', { class: 'tone-danger' }, formatTime(row.noted_at))))))))
      : emptyLine(t('admin.inout.noLateNights')));
}

export default {
  titleKey: 'admin.nav.presence',
  headingKey: 'admin.inout.heading',

  async render(view, { signal, params, setParams, setLede }) {
    const state = { faces: params.faces === 'all' ? 'all' : 'today', report: null, allFaces: null };
    const faceTabs = filterTabs('admin.show', FACE_VIEWS, state.faces, (value) => {
      state.faces = value;
      setParams({ faces: value === 'today' ? '' : value });
      load().catch(showError);
    });
    const showError = (err) => { if (!isAbort(err)) toast(errorText(err), 'error'); };

    const signOut = async (person, button) => {
      const ok = await confirmDialog({
        title: t('admin.inout.signOutTitle', { name: person.full_name }),
        message: t('admin.inout.signOutText'),
        confirmText: t('admin.inout.signOut'),
      });
      if (!ok) return;
      await withBusy(button, async () => {
        try {
          await api.patch(`/api/admin/people/${person.id}`, { is_inside: false });
          toast(t('admin.inout.signedOut', { name: person.full_name }), 'success');
          await load();
        } catch (err) { showError(err); }
      });
    };
    const registerFace = (face) => openPersonEditor({ capture: face, onChange: () => load().catch(showError) });
    const assign = async (face) => {
      if (await assignFace(face)) await load().catch(showError);
    };
    const deleteFace = async (face, button) => {
      const ok = await confirmDialog({
        title: t('admin.captures.deleteTitle', { n: face.id }),
        message: t('admin.captures.deleteText'),
        confirmText: t('admin.captures.delete'),
        danger: true,
      });
      if (!ok) return;
      await withBusy(button, async () => {
        try {
          await api.del(`/api/admin/captures/${face.id}`);
          toast(t('admin.captures.deleted', { n: face.id }), 'success');
          await load();
        } catch (err) { showError(err); }
      });
    };

    async function load() {
      // The captures list says who each face may be; the report says which were seen today.
      const [report, allFaces] = await Promise.all([
        api.get('/api/admin/presence', null, { signal }),
        api.get('/api/admin/captures', null, { signal }),
      ]);
      state.report = report;
      setLede(t('admin.inout.lede', { timezone: report.timezone, offset: zoneOffset() }));
      const today = new Set(report.unregistered_today.map((face) => face.id));
      const faces = state.faces === 'all' ? allFaces : allFaces.filter((face) => today.has(face.id));
      faceTabs.render(state.faces, { today: report.unregistered_today.length, all: allFaces.length });

      view.replaceChildren(...[
        nightNotice(report),
        h('div', { class: 'presence-board' }, insideSection(report, signOut), outSection(report)),
        h('section', {},
          sectionHead(t('admin.inout.unregistered'), h('span', { class: 'eyebrow' }, t('admin.captures.retentionNote'))),
          h('div', { class: 'toolbar' }, faceTabs.el),
          faces.length
            ? h('ul', { class: 'face-grid' }, faces.map((face) => faceCard(face, { onRegister: registerFace, onAssign: assign, onDelete: deleteFace })))
            : emptyLine(t(state.faces === 'all' ? 'admin.inout.noneSaved' : 'admin.inout.noneToday'))),
        lateNightsSection(report),
      ].filter(Boolean));
    }

    await load();
    const timer = setInterval(() => {
      // Don't redraw under an open dialog or editor.
      if (!document.hidden && !document.querySelector('dialog[open]')) load().catch(showError);
    }, REFRESH_MS);
    return () => clearInterval(timer);
  },
};
