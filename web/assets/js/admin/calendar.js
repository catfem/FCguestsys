// Calendar: who came in on each day of the month, who did not, and which days are team days.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatDuration, formatHours, formatTime } from '../lib/format.js';
import { errorText, intlLocale, t } from '../lib/i18n.js';
import { icon, toast, withBusy } from '../lib/ui.js';
import { classChip, classMeta, openClassAttendance, openClassEditor } from './classes.js';
import { emptyLine, personPortrait, sectionHead, subteamLabel } from './shared.js';

/** 'YYYY-MM-DD' as a local date (never shifted by the browser's time zone). */
function dayDate(iso) {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d);
}
const isoDay = (date) => [date.getFullYear(), date.getMonth() + 1, date.getDate()]
  .map((n, i) => String(n).padStart(i ? 2 : 4, '0')).join('-');
const monthOf = (iso) => iso.slice(0, 7);
function shiftMonth(month, by) {
  const [y, m] = month.split('-').map(Number);
  const date = new Date(y, m - 1 + by, 1);
  return isoDay(date).slice(0, 7);
}

const fmt = (options) => new Intl.DateTimeFormat(intlLocale(), options);

function weekdayNames() {
  const format = fmt({ weekday: 'short' });
  return Array.from({ length: 7 }, (_, i) => format.format(new Date(2024, 0, 1 + i))); // 1 Jan 2024 was a Monday
}

function monthGrid(data, selected, onPick) {
  const first = dayDate(data.days[0].date);
  const lead = (first.getDay() + 6) % 7; // Monday first
  const cells = [];
  for (let i = 0; i < lead; i += 1) cells.push(h('span', { class: 'cal-cell is-pad', 'aria-hidden': 'true' }));
  for (const day of data.days) {
    const date = dayDate(day.date);
    const future = day.date > data.today;
    const share = data.members ? Math.min(1, day.present / data.members) : 0;
    const states = [
      day.date === data.today && 'is-today',
      day.date === selected && 'is-selected',
      future && 'is-future',
      [0, 6].includes(date.getDay()) && 'is-weekend',
      day.team_day && 'is-team-day',
    ].filter(Boolean).join(' ');
    cells.push(h('button', {
      class: `cal-cell ${states}`,
      type: 'button',
      'aria-pressed': String(day.date === selected),
      'aria-label': [
        fmt({ dateStyle: 'full' }).format(date),
        t('admin.calendar.attendanceLabel', { present: day.present, members: data.members }),
        day.classes > 0 && t('admin.calendar.classesLabel', { count: day.classes }),
        day.absences > 0 && t('admin.calendar.absencesLabel', { count: day.absences }),
      ].filter(Boolean).join(' · '),
      onclick: () => onPick(day.date),
    },
    h('span', { class: 'cal-num' }, String(date.getDate())),
    day.team_day && h('span', { class: 'cal-team' }, day.team_day),
    day.classes > 0 && h('span', { class: 'cal-classes', 'aria-hidden': 'true' },
      h('span', { class: 'sq' }), h('span', { class: 'cal-classes-text' }, t('admin.calendar.classCount', { count: day.classes }))),
    !future && h('span', { class: 'cal-foot' },
      h('span', { class: 'cal-count mono' }, t('admin.calendar.attendance', { present: day.present, members: data.members })),
      day.late_nights > 0 && h('span', { class: 'cal-late', title: t('admin.calendar.lateNight') }, h('span', { class: 'sq' }), String(day.late_nights))),
    !future && h('span', { class: 'cal-bar', 'aria-hidden': 'true' }, h('span', { style: { width: `${Math.round(share * 100)}%` } }))));
  }
  return h('div', { class: 'cal-grid', role: 'group', 'aria-label': fmt({ month: 'long', year: 'numeric' }).format(first) },
    ...weekdayNames().map((name) => h('span', { class: 'cal-weekday eyebrow', 'aria-hidden': 'true' }, name)),
    ...cells);
}

function timeRange(m) {
  if (!m.first_in) return '—';
  return m.last_out
    ? t('admin.calendar.timeRange', { from: formatTime(m.first_in), to: formatTime(m.last_out) })
    : t('admin.calendar.stillIn', { from: formatTime(m.first_in) });
}

function classesSection(detail, { onAddClass, onOpenClass }) {
  return h('section', {},
    sectionHead(t('admin.calendar.classes'),
      h('button', { class: 'btn btn-sm btn-quiet', type: 'button', dataset: { requires: 'mentor' }, onclick: onAddClass }, t('admin.calendar.addClass'))),
    detail.classes.length
      ? h('ul', { class: 'class-rows' }, detail.classes.map((c) => h('li', {},
        h('button', { type: 'button', class: `class-row${c.skipped ? ' is-skipped' : ''}`, onclick: (e) => onOpenClass(c, e.currentTarget) },
          h('span', { class: 'class-row-text' },
            h('strong', {}, c.title),
            h('span', { class: 'mono small' }, classMeta(c))),
          classChip(c, detail.is_future)))))
      : emptyLine(t('admin.calendar.noClasses')));
}

function absencesSection(detail) {
  if (!detail.absences.length) return null;
  return h('section', {},
    sectionHead(t('admin.calendar.cantCome'), h('span', { class: 'eyebrow' }, String(detail.absences.length))),
    h('ul', { class: 'cant-come' }, detail.absences.map((a) => h('li', {},
      h('strong', {}, a.full_name),
      a.subteam && h('span', { class: 'muted small' }, subteamLabel(a.subteam)),
      a.reason && h('span', { class: 'small' }, a.reason)))));
}

function dayPanel(detail, members, { onTeamDay, onClearTeamDay, onAddClass, onOpenClass }) {
  const date = dayDate(detail.date);
  const hours = detail.present.reduce((sum, m) => sum + m.seconds, 0);
  const input = h('input', { class: 'input', name: 'title', maxlength: 80, placeholder: t('admin.calendar.teamDayPlaceholder'), required: true });

  const teamDay = detail.team_day
    ? h('div', { class: 'team-day is-set' },
      h('span', { class: 'tag tag-fill' }, t('admin.calendar.teamDay')),
      h('strong', {}, detail.team_day),
      h('button', { class: 'btn btn-sm btn-quiet', dataset: { requires: 'mentor' }, type: 'button', onclick: (e) => onClearTeamDay(e.currentTarget) }, t('admin.calendar.removeTeamDay')))
    : h('form', {
      class: 'team-day',
      dataset: { requires: 'mentor' },
      onsubmit: (e) => {
        e.preventDefault();
        if (input.value.trim()) onTeamDay(input.value.trim(), e.submitter ?? e.currentTarget.querySelector('button'));
      },
    }, input, h('button', { class: 'btn btn-sm', type: 'submit' }, t('admin.calendar.markTeamDay')));

  return h('aside', { class: 'day-panel', 'aria-live': 'polite' },
    h('p', { class: 'eyebrow' }, fmt({ weekday: 'long', month: 'long', day: 'numeric' }).format(date)),
    h('h2', { class: 'day-head' }, detail.is_future
      ? t('admin.calendar.futureHeading')
      : t('admin.calendar.dayHeading', { present: detail.present.length, members })),
    h('p', { class: 'muted small' }, detail.is_future
      ? t('admin.calendar.futureText')
      : t('admin.calendar.summary', { hours: formatHours(hours), guests: detail.guests })),
    teamDay,
    classesSection(detail, { onAddClass, onOpenClass }),
    absencesSection(detail),
    !detail.is_future && h('section', {},
      sectionHead(t('admin.calendar.present'), h('span', { class: 'eyebrow' }, String(detail.present.length))),
      detail.present.length
        ? h('ul', { class: 'day-list' }, detail.present.map((m) => h('li', {},
          personPortrait(m, 32),
          h('div', { class: 'who' },
            h('strong', {}, m.full_name),
            h('span', { class: 'mono small' }, `${timeRange(m)} · ${formatDuration(m.seconds)}`),
            (m.late_night || m.auto_signed_out) && h('span', { class: 'flags' },
              m.late_night && h('span', { class: 'tag tag-danger' }, t('admin.calendar.flagLate')),
              m.auto_signed_out && h('span', { class: 'tag tag-quiet' }, t('admin.calendar.flagNoSignOut')))),
          h('span', { class: `points-chip${m.points < 0 ? ' is-negative' : ''}` }, t('admin.calendar.pointsEarned', { points: m.points > 0 ? `+${m.points}` : m.points })))))
        : emptyLine(t('admin.calendar.nobodyCame'))),
    !detail.is_future && h('section', {},
      sectionHead(t('admin.calendar.absent'), h('span', { class: 'eyebrow' }, String(detail.absent.length))),
      detail.absent.length
        ? h('ul', { class: 'absent-list' }, detail.absent.map((m) => h('li', {},
          personPortrait(m, 24), h('span', {}, m.full_name), m.subteam && h('span', { class: 'muted small' }, subteamLabel(m.subteam)))))
        : emptyLine(t('admin.calendar.allCame'))));
}

export default {
  titleKey: 'admin.nav.calendar',
  headingKey: 'admin.calendar.heading',
  ledeKey: 'admin.calendar.lede',

  async render(view, { signal, params, setParams }) {
    const state = { month: /^\d{4}-\d{2}$/.test(params.month ?? '') ? params.month : null, day: params.day ?? null };
    let data = null;

    const head = h('div', { class: 'cal-head' });
    const grid = h('div', {});
    const panel = h('div', {});
    view.replaceChildren(h('div', { class: 'cal-layout' }, h('div', { class: 'cal' }, head, grid), panel));

    async function loadMonth(month) {
      data = await api.get('/api/admin/calendar', month ? { month } : null, { signal });
      state.month = data.month;
      if (!state.day || monthOf(state.day) !== data.month) {
        state.day = monthOf(data.today) === data.month ? data.today : data.days[0].date;
      }
      paintMonth();
      await loadDay(state.day);
    }

    function paintMonth() {
      const first = dayDate(data.days[0].date);
      head.replaceChildren(
        h('button', { class: 'btn btn-icon', type: 'button', 'aria-label': t('admin.calendar.prev'), onclick: () => go(shiftMonth(state.month, -1)) }, icon('arrowLeft')),
        h('h2', { class: 'cal-title' }, fmt({ month: 'long', year: 'numeric' }).format(first)),
        h('button', { class: 'btn btn-icon', type: 'button', 'aria-label': t('admin.calendar.next'), onclick: () => go(shiftMonth(state.month, 1)) }, icon('arrowRight')),
        h('button', { class: 'btn btn-sm btn-quiet', type: 'button', onclick: () => go(monthOf(data.today), data.today) }, t('admin.calendar.today')));
      grid.replaceChildren(monthGrid(data, state.day, pick));
      setParams({ month: state.month, day: state.day });
    }

    async function loadDay(day) {
      const detail = await api.get(`/api/admin/calendar/${day}`, null, { signal });
      paintDay(detail);
    }

    function paintDay(detail) {
      panel.replaceChildren(dayPanel(detail, data.members, {
        onTeamDay: (title, button) => withBusy(button, async () => {
          try {
            paintDay(await api.put(`/api/admin/calendar/${detail.date}/team-day`, { title }));
            toast(t('admin.calendar.teamDaySaved'), 'success');
            await refreshMonth();
          } catch (err) { toast(errorText(err), 'error'); }
        }),
        onClearTeamDay: (button) => withBusy(button, async () => {
          try {
            paintDay(await api.del(`/api/admin/calendar/${detail.date}/team-day`));
            toast(t('admin.calendar.teamDayRemoved'), 'success');
            await refreshMonth();
          } catch (err) { toast(errorText(err), 'error'); }
        }),
        onAddClass: async () => {
          if (await openClassEditor({ day: detail.date })) {
            toast(t('admin.classes.added'), 'success');
            await refresh();
          }
        },
        onOpenClass: (c, button) => withBusy(button, async () => {
          try {
            await openClassAttendance({ classId: c.class_id, day: c.day, onChange: refresh });
          } catch (err) { toast(errorText(err), 'error'); }
        }),
      }));
    }

    /** After a class changed: the month's counts and the day's panel. */
    async function refresh() {
      try {
        await refreshMonth();
        await loadDay(state.day);
      } catch (err) { toast(errorText(err), 'error'); }
    }

    async function refreshMonth() {
      data = await api.get('/api/admin/calendar', { month: state.month }, { signal });
      paintMonth();
    }

    function pick(day) {
      state.day = day;
      paintMonth();
      loadDay(day).catch((err) => toast(errorText(err), 'error'));
    }

    function go(month, day = null) {
      state.day = day;
      loadMonth(month).catch((err) => toast(errorText(err), 'error'));
    }

    await loadMonth(state.month);
  },
};
