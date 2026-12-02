// Hours: time in the workshop per team member — today, this week, this season.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatDate, formatDuration, formatHours, formatStamp } from '../lib/format.js';
import { errorText, t } from '../lib/i18n.js';
import { toast, withBusy } from '../lib/ui.js';
import {
  downloadText, emptyLine, filterTabs, personPortrait, presence, roleTag, subteamLabel, toCsv,
} from './shared.js';

const VIEWS = [
  ['all', 'admin.hours.tabAll'],
  ['marketing', 'team.subteams.marketing'],
  ['engineering', 'team.subteams.engineering'],
  ['programming', 'team.subteams.programming'],
  ['mentors', 'admin.hours.tabMentors'],
];
const MATCHERS = {
  all: () => true,
  marketing: (r) => r.subteam === 'marketing',
  engineering: (r) => r.subteam === 'engineering',
  programming: (r) => r.subteam === 'programming',
  mentors: (r) => r.role === 'mentor',
};

const decimalHours = (seconds) => (seconds / 3600).toFixed(1);

/** A thin 8806-blue bar, proportional to the longest value in the view. */
function bar(seconds, max, label) {
  const width = max ? Math.max(2, Math.round((seconds / max) * 100)) : 0;
  return h('div', { class: 'bar' },
    h('div', { class: 'bar-track', 'aria-hidden': 'true' }, h('div', { class: 'bar-fill', style: { width: `${width}%` } })),
    h('span', { class: 'bar-value' }, label));
}

export default {
  titleKey: 'admin.hours.title',
  headingKey: 'admin.hours.heading',

  async render(view, { signal, params, setParams, setActions, setLede }) {
    const state = { view: MATCHERS[params.view] ? params.view : 'all', report: null };
    const tabs = filterTabs('admin.show', VIEWS, state.view, (value) => {
      state.view = value;
      setParams({ view: value === 'all' ? '' : value });
      paint();
    });
    const body = h('div', {});
    view.replaceChildren(h('div', { class: 'toolbar' }, tabs.el), body);

    const rows = () => state.report.items.filter(MATCHERS[state.view]);

    function paint() {
      const counts = Object.fromEntries(VIEWS.map(([key]) => [key, state.report.items.filter(MATCHERS[key]).length]));
      tabs.render(state.view, counts);
      const items = rows();
      if (!items.length) {
        body.replaceChildren(emptyLine(t(state.report.items.length ? 'admin.hours.emptyView' : 'admin.hours.empty')));
        return;
      }
      const maxWeek = Math.max(...items.map((r) => r.week));
      const maxSeason = Math.max(...items.map((r) => r.season));
      const total = (key) => items.reduce((sum, r) => sum + r[key], 0);

      body.replaceChildren(h('div', { class: 'table-wrap' }, h('table', { class: 'table hours-table' },
        h('thead', {}, h('tr', {},
          h('th', {}, t('admin.hours.colName')),
          h('th', { class: 'hide-sm' }, t('admin.hours.colRole')),
          h('th', { class: 'r hide-sm' }, t('admin.hours.colToday')),
          h('th', {}, t('admin.hours.colWeek')),
          h('th', {}, t('admin.hours.colSeason')),
          h('th', { class: 'r hide-md' }, t('admin.hours.colDays')),
          h('th', { class: 'hide-md' }, t('admin.hours.colLastSeen')))),
        h('tbody', {}, items.map((r) => h('tr', {},
          h('td', {}, h('div', { class: 'person-cell' }, personPortrait(r, 36),
            h('div', {}, h('strong', {}, r.full_name), h('span', { class: 'mono' }, r.member_id ?? '—')))),
          h('td', { class: 'hide-sm' }, h('div', { class: 'cell-stack' }, roleTag({ ...r, person_type: 'user' }),
            h('span', {}, subteamLabel(r.subteam) ?? t('team.noSubteam')))),
          h('td', { class: 'r mono nowrap hide-sm' }, r.is_inside ? h('span', {}, presence(true), ' ', formatDuration(r.today)) : formatDuration(r.today)),
          h('td', { class: 'bar-cell' }, bar(r.week, maxWeek, formatDuration(r.week))),
          h('td', { class: 'bar-cell' }, bar(r.season, maxSeason, formatHours(r.season))),
          h('td', { class: 'r mono hide-md' }, String(r.days)),
          h('td', { class: 'mono nowrap hide-md' }, r.last_seen_at ? formatStamp(r.last_seen_at) : '—')))),
        h('tfoot', {}, h('tr', {},
          h('td', {}, t('admin.hours.total')),
          h('td', { class: 'hide-sm' }, ''),
          h('td', { class: 'r mono hide-sm' }, formatDuration(total('today'))),
          h('td', { class: 'mono' }, formatDuration(total('week'))),
          h('td', { class: 'mono' }, formatHours(total('season'))),
          h('td', { class: 'hide-md' }, ''),
          h('td', { class: 'hide-md' }, ''))))));
    }

    async function exportCsv() {
      const c = (key) => t(`admin.hours.csv.${key}`);
      const csv = [[c('name'), c('memberId'), c('role'), c('subteam'), c('today'), c('week'), c('season'), c('days')]];
      for (const r of rows()) {
        csv.push([
          r.full_name, r.member_id ?? '', t(`team.roles.${r.role ?? 'student'}`), subteamLabel(r.subteam) ?? '',
          decimalHours(r.today), decimalHours(r.week), decimalHours(r.season), r.days,
        ]);
      }
      downloadText(`workshop-hours-${new Date().toISOString().slice(0, 10)}.csv`, toCsv(csv));
      toast(t('admin.hours.exported', { count: csv.length - 1 }), 'success');
    }

    setActions(h('button', {
      class: 'btn', type: 'button',
      onclick: (event) => withBusy(event.currentTarget, async () => {
        try { await exportCsv(); } catch (err) { toast(errorText(err), 'error'); }
      }),
    }, t('admin.log.download')));

    state.report = await api.get('/api/admin/hours', null, { signal });
    setLede(t('admin.hours.lede', { season: formatDate(state.report.season_start) }));
    paint();
  },
};
