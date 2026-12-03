// People: directory of users and guests, filterable by tab and search.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatStamp } from '../lib/format.js';
import { errorText, intlLocale, t } from '../lib/i18n.js';
import { confirmDialog, icon, toast, withBusy } from '../lib/ui.js';
import { openPersonEditor } from './person-editor.js';
import {
  clearanceList, debounce, emptyLine, filterTabs, isExpired, personPortrait, presence, roleTag, statusTag,
  subteamLabel,
} from './shared.js';

const VIEWS = [
  ['all', 'admin.people.tabAll'],
  ['students', 'admin.people.tabStudents'],
  ['mentors', 'admin.people.tabMentors'],
  ['guests', 'admin.people.tabGuests'],
  ['inside', 'admin.people.tabInside'],
  ['pending', 'admin.people.tabPending'],
  ['attention', 'admin.people.tabAttention'],
];

const MATCHERS = {
  all: () => true,
  students: (p) => p.person_type === 'user' && p.role !== 'mentor',
  mentors: (p) => p.person_type === 'user' && p.role === 'mentor',
  guests: (p) => p.person_type === 'guest',
  inside: (p) => p.is_inside,
  pending: (p) => p.status === 'pending',
  // Things an administrator should look at: approvals, expired passes, nobody to recognize.
  attention: (p) => p.status === 'pending' || isExpired(p) || p.sample_count === 0,
};

export default {
  titleKey: 'admin.people.title',
  headingKey: 'admin.people.heading',
  ledeKey: 'admin.people.lede',

  async render(view, { signal, params, setParams, setActions }) {
    const state = { view: MATCHERS[params.view] ? params.view : 'all', q: params.q ?? '', people: [] };

    const search = h('input', {
      class: 'input', type: 'search', value: state.q, placeholder: t('admin.people.search'),
      'aria-label': t('admin.people.searchLabel'), autocomplete: 'off',
    });
    const tabs = filterTabs('admin.show', VIEWS, state.view, (value) => {
      state.view = value;
      sync();
      paint();
    });
    const body = h('div', {});
    view.replaceChildren(
      h('div', { class: 'toolbar' }, tabs.el, h('label', { class: 'search' }, icon('search'), search)),
      body,
    );

    const sync = () => setParams({ view: state.view === 'all' ? '' : state.view, q: state.q });
    const fail = (err) => { if (!signal.aborted) toast(errorText(err), 'error'); };

    const open = async (id) => {
      try {
        const person = await api.get(`/api/admin/people/${id}`, null, { signal });
        openPersonEditor({ person, onChange: reload });
      } catch (err) {
        fail(err);
        if (err.code === 'person_not_found') reload().catch(fail);
      }
    };

    const approve = async (person, button) => withBusy(button, async () => {
      try {
        await api.patch(`/api/admin/people/${person.id}`, { status: 'active' });
        toast(t('admin.overview.approved', { name: person.full_name }), 'success');
        await reload();
      } catch (err) {
        fail(err);
      }
    });

    const remove = async (person) => {
      const ok = await confirmDialog({
        title: t('admin.people.deleteTitle', { name: person.full_name }),
        message: t('admin.people.deleteMessage', { count: person.sample_count }),
        confirmText: t('common.delete'),
        danger: true,
      });
      if (!ok) return;
      try {
        await api.del(`/api/admin/people/${person.id}`);
        toast(t('admin.people.deleted', { name: person.full_name }), 'success');
        await reload();
      } catch (err) {
        fail(err);
      }
    };

    const row = (p) => {
      const guest = p.person_type === 'guest';
      return h('tr', { dataset: { href: String(p.id) }, onclick: () => open(p.id) },
        h('td', {}, h('div', { class: 'person-cell' }, personPortrait(p, 40),
          h('div', {}, h('strong', {}, p.full_name), h('span', { class: 'mono' }, p.member_id ?? '—')))),
        h('td', {}, h('div', { class: 'cell-stack' }, roleTag(p),
          h('span', {}, guest ? '' : subteamLabel(p.subteam) ?? t('team.noSubteam')))),
        h('td', { class: 'hide-md' }, h('div', { class: 'cell-stack' },
          (guest ? p.department : p.job_title) ?? '—',
          guest
            ? h('span', {}, p.host_name ? t('admin.people.visitingHost', { host: p.host_name }) : '')
            : p.clearances?.length ? h('span', { class: 'clearance-list' }, clearanceList(p.clearances)) : null)),
        h('td', {}, statusTag(p)),
        h('td', {}, presence(p.is_inside)),
        h('td', { class: 'r mono hide-md' }, p.sample_count === 0 ? h('span', { class: 'tone-danger' }, '0') : String(p.sample_count)),
        h('td', { class: 'hide-md mono nowrap' }, p.last_seen_at ? formatStamp(p.last_seen_at) : '—'),
        h('td', {}, h('div', { class: 'row-actions' },
          p.status === 'pending' && h('button', {
            class: 'btn btn-sm btn-primary', type: 'button', dataset: { requires: 'mentor' },
            onclick: (e) => { e.stopPropagation(); approve(p, e.currentTarget); },
          }, t('admin.overview.approve')),
          h('button', {
            class: 'btn btn-sm btn-quiet', type: 'button', dataset: { requires: 'mentor' }, 'aria-label': t('admin.people.deleteLabel', { name: p.full_name }),
            onclick: (e) => { e.stopPropagation(); remove(p); },
          }, t('common.delete')))));
    };

    function emptyMessage() {
      if (state.q) return t(state.view === 'all' ? 'admin.people.noMatch' : 'admin.people.noMatchView', { q: state.q });
      return t(state.view === 'all' ? 'admin.people.emptyAll' : 'admin.people.emptyView');
    }

    function paint() {
      const counts = Object.fromEntries(VIEWS.map(([key]) => [key, state.people.filter(MATCHERS[key]).length]));
      tabs.render(state.view, counts);
      const rows = state.people.filter(MATCHERS[state.view]);
      if (!rows.length) {
        body.replaceChildren(emptyLine(emptyMessage()));
        return;
      }
      body.replaceChildren(
        h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
          h('thead', {}, h('tr', {},
            h('th', {}, t('admin.people.colName')), h('th', {}, t('admin.people.colRole')),
            h('th', { class: 'hide-md' }, t('admin.people.colPosition')),
            h('th', {}, t('admin.people.colStatus')), h('th', {}, t('admin.people.colPresence')),
            h('th', { class: 'r hide-md' }, t('admin.people.colPhotos')),
            h('th', { class: 'hide-md' }, t('admin.people.colLastSeen')),
            h('th', {}, h('span', { class: 'sr-only' }, t('admin.people.colActions'))))),
          h('tbody', {}, rows.map(row)))),
        h('div', { class: 'table-foot' }, h('span', {}, t('admin.people.showing', { count: rows.length }))),
      );
    }

    async function reload() {
      const people = await api.get('/api/admin/people', { q: state.q }, { signal });
      // Locale-aware order: stroke count for Traditional Chinese, accent-aware A–Z for English.
      const collator = new Intl.Collator(intlLocale(), { sensitivity: 'base', numeric: true });
      state.people = people.sort((a, b) => collator.compare(a.full_name, b.full_name));
      paint();
    }

    search.addEventListener('input', debounce(() => {
      state.q = search.value.trim();
      sync();
      reload().catch(fail);
    }, 250));

    setActions(h('button', {
      class: 'btn btn-primary', type: 'button', dataset: { requires: 'mentor' }, onclick: () => openPersonEditor({ onChange: reload }),
    }, t('admin.overview.addPerson')));

    await reload();
    if (params.new) {
      setParams({ view: params.view, q: params.q });
      openPersonEditor({ onChange: reload });
    }
  },
};
