// Classes on the calendar: add or change one, cancel one day of it, and see who came. Attendance
// comes from the workshop's own sign-ins: a student of the class's teams who was in during the
// class came. Students who said "I can't come" that day are excused.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatDuration, formatTime } from '../lib/format.js';
import { errorText, intlLocale, t } from '../lib/i18n.js';
import { confirmDialog, toast, withBusy } from '../lib/ui.js';
import { emptyLine, personPortrait, sectionHead, subteamLabel } from './shared.js';

export const SUBTEAMS = ['marketing', 'engineering', 'programming'];

/** 'YYYY-MM-DD' as a local date (never shifted by the browser's time zone). */
const dayDate = (iso) => {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d);
};
const longDay = (iso) => new Intl.DateTimeFormat(intlLocale(), { weekday: 'long', month: 'long', day: 'numeric' }).format(dayDate(iso));
const weekday = (iso) => new Intl.DateTimeFormat(intlLocale(), { weekday: 'long' }).format(dayDate(iso));

/** "Programming & electrical, Engineering", or "Every team". */
export const teamsText = (subteams) => (subteams.length
  ? subteams.map(subteamLabel).join(t('common.listSeparator'))
  : t('admin.classes.everyTeam'));

export const classTime = (c) => t('admin.calendar.timeRange', { from: c.start_time, to: c.end_time });

/** One line for a class on a day: its time, place and teams. */
export function classMeta(c) {
  return [classTime(c), c.place, teamsText(c.subteams)].filter(Boolean).join(' · ');
}

/** The count on a class's row: "2/3 came", "3 expected" before it ends, or "Cancelled". */
export function classChip(c, isFuture) {
  if (c.skipped) return h('span', { class: 'tag tag-quiet' }, t('admin.classes.cancelled'));
  if (isFuture || new Date(c.end) > new Date()) {
    return h('span', { class: 'class-count mono' }, t('admin.classes.expectedCount', { count: c.expected }));
  }
  const full = c.expected > 0 && c.came === c.expected;
  return h('span', { class: `class-count mono${full ? ' is-full' : ''}` },
    t('admin.classes.cameCount', { came: c.came, expected: c.expected }));
}

/* -------------------------------------------------------------- the editor */
/**
 * Add a class on `day`, or change `existing` (a class from the server). Resolves with the saved
 * class, or null if cancelled.
 */
export function openClassEditor({ day, existing = null }) {
  return new Promise((resolve) => {
    let saved = null;
    const c = existing ?? { title: '', subteams: [], day, weekly: false, until: null, start_time: '19:00', end_time: '21:00', place: '', note: '' };
    const input = (id, attrs) => h('input', { class: 'input', id: `class-${id}`, name: id, autocomplete: 'off', ...attrs });
    const title = input('title', { maxlength: 80, required: true, value: c.title, placeholder: t('admin.classes.titlePlaceholder') });
    const date = input('day', { type: 'date', required: true, value: c.day });
    const start = input('start', { type: 'time', required: true, value: c.start_time });
    const end = input('end', { type: 'time', required: true, value: c.end_time });
    const weekly = h('input', { type: 'checkbox', id: 'class-weekly', checked: c.weekly });
    const until = input('until', { type: 'date', value: c.until ?? '' });
    const place = input('place', { maxlength: 80, value: c.place ?? '', placeholder: t('admin.classes.placePlaceholder') });
    const note = h('textarea', { class: 'input', id: 'class-note', rows: 2, maxlength: 500, placeholder: t('admin.classes.notePlaceholder') }, c.note ?? '');
    const teams = SUBTEAMS.map((value) => ({
      value,
      box: h('input', { type: 'checkbox', id: `class-team-${value}`, value, checked: c.subteams.includes(value) }),
    }));
    const weeklyHint = h('span', { class: 'field-hint' });
    const untilField = h('label', { class: 'field', for: 'class-until' },
      h('span', { class: 'field-label' }, t('admin.classes.until'), h('span', { class: 'opt' }, ` · ${t('common.optional')}`)),
      until, h('span', { class: 'field-hint' }, t('admin.classes.untilHint')));
    const paintWeekly = () => {
      untilField.hidden = !weekly.checked;
      until.min = date.value;
      weeklyHint.textContent = date.value ? t('admin.classes.weeklyHint', { weekday: weekday(date.value) }) : '';
    };
    weekly.addEventListener('change', paintWeekly);
    date.addEventListener('change', paintWeekly);
    paintWeekly();

    const error = h('p', { class: 'form-error', role: 'alert', hidden: true });
    const save = h('button', { class: 'btn btn-primary', type: 'submit' }, t(existing ? 'admin.classes.save' : 'admin.classes.add'));
    const field = (id, label, control, required = false) => h('label', { class: 'field', for: `class-${id}` },
      h('span', { class: `field-label${required ? ' req' : ''}` }, label), control);
    const form = h('form', {},
      h('div', { class: 'dialog-body' },
        h('h3', { id: 'class-title-head' }, t(existing ? 'admin.classes.editTitle' : 'admin.classes.addTitle')),
        h('p', { class: 'muted' }, t('admin.classes.editorLede')),
        field('title', t('admin.classes.title'), title, true),
        h('fieldset', { class: 'field class-teams' },
          h('legend', { class: 'field-label' }, t('admin.classes.teams')),
          h('div', { class: 'class-team-boxes' }, teams.map(({ value, box }) => h('label', { class: 'check', for: box.id }, box, subteamLabel(value)))),
          h('span', { class: 'field-hint' }, t('admin.classes.teamsHint'))),
        h('div', { class: 'class-when' },
          field('day', t('admin.classes.day'), date, true),
          field('start', t('admin.classes.start'), start, true),
          field('end', t('admin.classes.end'), end, true)),
        h('div', { class: 'field' },
          h('label', { class: 'toggle', for: 'class-weekly' }, weekly, t('admin.classes.weekly')),
          weeklyHint),
        untilField,
        field('place', t('admin.classes.place'), place),
        field('note', t('admin.classes.note'), note),
        error),
      h('div', { class: 'dialog-actions' },
        h('button', { class: 'btn btn-quiet', type: 'button', onclick: () => dialog.close() }, t('common.cancel')),
        save));
    const dialog = h('dialog', { class: 'dialog dialog-scroll', 'aria-labelledby': 'class-title-head' }, form);

    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const body = {
        title: title.value.trim(),
        subteams: teams.filter((team) => team.box.checked).map((team) => team.value),
        day: date.value,
        weekly: weekly.checked,
        until: weekly.checked && until.value ? until.value : null,
        start_time: start.value,
        end_time: end.value,
        place: place.value.trim() || null,
        note: note.value.trim() || null,
      };
      await withBusy(save, async () => {
        try {
          saved = existing
            ? await api.put(`/api/admin/classes/${existing.id}`, body)
            : await api.post('/api/admin/classes', body);
          dialog.close();
        } catch (err) {
          error.textContent = errorText(err);
          error.hidden = false;
        }
      });
    });
    dialog.addEventListener('close', () => { dialog.remove(); resolve(saved); });
    document.body.append(dialog);
    dialog.showModal();
    title.focus();
  });
}

/* ---------------------------------------------------------- the attendance */
const STATUS_TAG = { came: 'tag-fill', missed: 'tag-danger', excused: 'tag', pending: 'tag-quiet' };

function attendeeRow(a) {
  const times = a.arrived
    ? `${a.left ? t('admin.calendar.timeRange', { from: formatTime(a.arrived), to: formatTime(a.left) }) : t('admin.calendar.stillIn', { from: formatTime(a.arrived) })} · ${formatDuration(a.seconds)}`
    : null;
  return h('li', {},
    personPortrait(a, 32),
    h('div', { class: 'who' },
      h('strong', {}, a.full_name),
      h('span', { class: 'mono small' }, [subteamLabel(a.subteam) ?? t('team.noSubteam'), times].filter(Boolean).join(' · ')),
      (a.late || a.left_early || a.reason) && h('span', { class: 'flags' },
        a.late && h('span', { class: 'tag tag-quiet' }, t('admin.classes.late')),
        a.left_early && h('span', { class: 'tag tag-quiet' }, t('admin.classes.leftEarly')),
        a.reason && h('span', { class: 'small muted' }, t('admin.classes.reason', { reason: a.reason })))),
    h('span', { class: `tag ${STATUS_TAG[a.status]}` }, t(`admin.classes.status.${a.status}`)));
}

/**
 * Who came to one class on one day, with the mentor's controls: change it, cancel or restore that
 * day, delete it. `onChange` runs after any change.
 */
export async function openClassAttendance({ classId, day, onChange }) {
  const report = await api.get(`/api/admin/classes/${classId}/attendance`, { day });
  const c = report.occurrence;
  const over = new Date(c.end) <= new Date();
  const changed = async (text) => {
    dialog.close();
    if (text) toast(text, 'success');
    await onChange?.();
  };
  const run = (button, task) => withBusy(button, async () => {
    try { await task(); } catch (err) { toast(errorText(err), 'error'); }
  });

  const summary = c.skipped
    ? t('admin.classes.cancelledText')
    : over
      ? t('admin.classes.summary', { came: c.came, expected: c.expected, late: c.late, excused: c.excused })
      : t('admin.classes.summaryAhead', { expected: c.expected, excused: c.excused });
  const byTeam = !c.skipped && c.by_team.length > 1 && h('p', { class: 'class-teams-count' },
    c.by_team.map((team) => h('span', { class: 'tag tag-quiet' },
      `${subteamLabel(team.subteam) ?? t('team.noSubteam')} ${over ? `${team.came}/${team.expected}` : team.expected}`)));

  const dialog = h('dialog', { class: 'dialog dialog-scroll dialog-wide', 'aria-labelledby': 'class-report-head' },
    h('div', { class: 'dialog-body' },
      h('p', { class: 'eyebrow' }, longDay(c.day)),
      h('h3', { id: 'class-report-head' }, c.title),
      h('p', { class: 'mono small' }, classMeta(c), c.weekly && ` · ${t('admin.classes.everyWeek')}`),
      c.note && h('p', { class: 'class-note' }, c.note),
      h('p', {}, summary),
      byTeam,
      !c.skipped && h('section', {},
        sectionHead(t('admin.classes.members'), h('span', { class: 'eyebrow' }, String(report.expected.length))),
        report.expected.length
          ? h('ul', { class: 'day-list class-list' }, report.expected.map(attendeeRow))
          : emptyLine(t('admin.classes.noMembers'))),
      report.others.length > 0 && h('section', {},
        sectionHead(t('admin.classes.others'), h('span', { class: 'eyebrow' }, String(report.others.length))),
        h('ul', { class: 'day-list class-list' }, report.others.map(attendeeRow)))),
    h('div', { class: 'dialog-actions class-actions' },
      h('button', {
        class: 'btn btn-danger btn-sm', type: 'button', dataset: { requires: 'mentor' },
        onclick: async (event) => {
          const button = event.currentTarget;
          const ok = await confirmDialog({
            title: t('admin.classes.deleteTitle', { title: c.title }),
            message: t(c.weekly ? 'admin.classes.deleteWeekly' : 'admin.classes.deleteOnce'),
            confirmText: t('common.delete'),
            danger: true,
          });
          if (ok) await run(button, async () => { await api.del(`/api/admin/classes/${c.class_id}`); await changed(t('admin.classes.deleted')); });
        },
      }, t('common.delete')),
      h('button', {
        class: 'btn btn-sm', type: 'button', dataset: { requires: 'mentor' },
        onclick: (event) => run(event.currentTarget, async () => {
          if (c.skipped) await api.del(`/api/admin/classes/${c.class_id}/skips/${c.day}`);
          else await api.post(`/api/admin/classes/${c.class_id}/skips`, { day: c.day });
          await changed(t(c.skipped ? 'admin.classes.restored' : 'admin.classes.cancelledToast'));
        }),
      }, t(c.skipped ? 'admin.classes.restore' : 'admin.classes.cancelDay')),
      h('button', {
        class: 'btn btn-sm', type: 'button', dataset: { requires: 'mentor' },
        onclick: (event) => run(event.currentTarget, async () => {
          const existing = await api.get(`/api/admin/classes/${c.class_id}`);
          dialog.close();
          if (await openClassEditor({ day: c.day, existing })) {
            toast(t('admin.classes.saved'), 'success');
            await onChange?.();
          }
        }),
      }, t('admin.classes.edit')),
      h('span', { class: 'spacer' }),
      h('button', { class: 'btn btn-quiet', type: 'button', onclick: () => dialog.close() }, t('admin.classes.close'))));
  dialog.addEventListener('close', () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}
