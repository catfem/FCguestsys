// People: directory of users and guests, filterable by tab and search.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatStamp, plural } from '../lib/format.js';
import { confirmDialog, icon, toast, withBusy } from '../lib/ui.js';
import { openPersonEditor } from './person-editor.js';
import {
  debounce, emptyLine, filterTabs, isExpired, personPortrait, presence, statusTag, typeTag,
} from './shared.js';

const VIEWS = [
  ['all', 'Everyone'],
  ['users', 'Users'],
  ['guests', 'Guests'],
  ['inside', 'Inside'],
  ['pending', 'Pending'],
  ['attention', 'Needs attention'],
];

const MATCHERS = {
  all: () => true,
  users: (p) => p.person_type === 'user',
  guests: (p) => p.person_type === 'guest',
  inside: (p) => p.is_inside,
  pending: (p) => p.status === 'pending',
  // Things an administrator should look at: approvals, expired passes, nobody to recognize.
  attention: (p) => p.status === 'pending' || isExpired(p) || p.sample_count === 0,
};

export default {
  title: 'People',
  heading: 'People on file',
  lede: 'Everyone the camera can recognize. Open a row to edit details, approve, or manage face photos.',

  async render(view, { signal, params, setParams, setActions }) {
    const state = { view: MATCHERS[params.view] ? params.view : 'all', q: params.q ?? '', people: [] };

    const search = h('input', {
      class: 'input', type: 'search', value: state.q, placeholder: 'Name, ID, position or company',
      'aria-label': 'Search people', autocomplete: 'off',
    });
    const tabs = filterTabs('Show', VIEWS, state.view, (value) => {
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

    const open = async (id) => {
      try {
        const person = await api.get(`/api/admin/people/${id}`, null, { signal });
        openPersonEditor({ person, onChange: reload });
      } catch (err) {
        if (!signal.aborted) toast(err.message, 'error');
      }
    };

    const approve = async (person, button) => withBusy(button, async () => {
      try {
        await api.patch(`/api/admin/people/${person.id}`, { status: 'active' });
        toast(`${person.full_name} can now sign in.`, 'success');
        await reload();
      } catch (err) {
        toast(err.message, 'error');
      }
    });

    const remove = async (person) => {
      const ok = await confirmDialog({
        title: `Delete ${person.full_name}?`,
        message: `Removes their profile and ${plural(person.sample_count, 'face photo')}. Their past entries stay in the access log.`,
        confirmText: 'Delete',
        danger: true,
      });
      if (!ok) return;
      try {
        await api.del(`/api/admin/people/${person.id}`);
        toast(`${person.full_name} was deleted.`, 'success');
        await reload();
      } catch (err) {
        toast(err.message, 'error');
      }
    };

    const row = (p) => {
      const guest = p.person_type === 'guest';
      return h('tr', { dataset: { href: String(p.id) }, onclick: () => open(p.id) },
        h('td', {}, h('div', { class: 'person-cell' }, personPortrait(p, 40),
          h('div', {}, h('strong', {}, p.full_name), h('span', { class: 'mono' }, p.member_id ?? '—')))),
        h('td', {}, typeTag(p.person_type)),
        h('td', { class: 'hide-md' }, h('div', { class: 'cell-stack' },
          (guest ? p.department : p.job_title) ?? '—',
          h('span', {}, guest ? (p.host_name ? `Visiting ${p.host_name}` : '') : p.department ?? ''))),
        h('td', {}, statusTag(p)),
        h('td', {}, presence(p.is_inside)),
        h('td', { class: 'r mono hide-md' }, p.sample_count === 0 ? h('span', { class: 'tone-danger' }, '0') : String(p.sample_count)),
        h('td', { class: 'hide-md mono nowrap' }, p.last_seen_at ? formatStamp(p.last_seen_at) : '—'),
        h('td', {}, h('div', { class: 'row-actions' },
          p.status === 'pending' && h('button', {
            class: 'btn btn-sm btn-primary', type: 'button',
            onclick: (e) => { e.stopPropagation(); approve(p, e.currentTarget); },
          }, 'Approve'),
          h('button', {
            class: 'btn btn-sm btn-quiet', type: 'button', 'aria-label': `Delete ${p.full_name}`,
            onclick: (e) => { e.stopPropagation(); remove(p); },
          }, 'Delete'))));
    };

    function paint() {
      const counts = Object.fromEntries(VIEWS.map(([key]) => [key, state.people.filter(MATCHERS[key]).length]));
      tabs.render(state.view, counts);
      const rows = state.people.filter(MATCHERS[state.view]);
      if (!rows.length) {
        body.replaceChildren(emptyLine(state.q
          ? `Nobody matches “${state.q}”${state.view === 'all' ? '' : ' in this view'}.`
          : state.view === 'all' ? 'Nobody is on file yet. Add a person, or register at the kiosk.' : 'Nobody in this view.'));
        return;
      }
      body.replaceChildren(
        h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
          h('thead', {}, h('tr', {},
            h('th', {}, 'Name / ID'), h('th', {}, 'Type'), h('th', { class: 'hide-md' }, 'Position / company'),
            h('th', {}, 'Status'), h('th', {}, 'Presence'), h('th', { class: 'r hide-md' }, 'Photos'),
            h('th', { class: 'hide-md' }, 'Last seen'), h('th', {}, h('span', { class: 'sr-only' }, 'Actions')))),
          h('tbody', {}, rows.map(row)))),
        h('div', { class: 'table-foot' }, h('span', {}, `Showing ${plural(rows.length, 'person', 'people')}`)),
      );
    }

    async function reload() {
      state.people = await api.get('/api/admin/people', { q: state.q }, { signal });
      paint();
    }

    search.addEventListener('input', debounce(() => {
      state.q = search.value.trim();
      sync();
      reload().catch((err) => { if (!signal.aborted) toast(err.message, 'error'); });
    }, 250));

    setActions(h('button', {
      class: 'btn btn-primary', type: 'button', onclick: () => openPersonEditor({ onChange: reload }),
    }, 'Add a person'));

    await reload();
    if (params.new) {
      setParams({ view: params.view, q: params.q });
      openPersonEditor({ onChange: reload });
    }
  },
};
