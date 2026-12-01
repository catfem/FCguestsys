// People: searchable directory of users and guests with edit/delete.
import { api } from '../api.js';
import { icon } from '../icons.js';
import { $, confirmDialog, h, timeAgo, toast } from '../ui.js';
import { openPersonDrawer } from './person-drawer.js';
import { debounce, emptyState, loading, personAvatar, presence, statusBadge, typeBadge } from './widgets.js';

function select(name, label, options) {
  return h('select', { class: 'select', name, 'aria-label': label },
    options.map(([value, text]) => h('option', { value }, text)));
}

export default {
  title: 'People',
  subtitle: 'Users and guests enrolled for face recognition',

  async render(view, { setActions }) {
    const filters = { q: '', type: '', status: '', inside: '' };

    const search = h('input', { class: 'input', type: 'search', placeholder: 'Search name, ID, position…', 'aria-label': 'Search' });
    const toolbar = h('div', { class: 'toolbar' },
      h('div', { class: 'input-icon' }, icon('search'), search),
      select('type', 'Type', [['', 'All types'], ['user', 'Users'], ['guest', 'Guests']]),
      select('status', 'Status', [['', 'Any status'], ['active', 'Active'], ['pending', 'Pending'], ['disabled', 'Disabled']]),
      select('inside', 'Presence', [['', 'Inside or out'], ['true', 'Inside'], ['false', 'Outside']]),
      h('span', { class: 'count' }),
    );
    const tableCard = h('section', { class: 'card' }, loading());
    view.append(toolbar, tableCard);

    const edit = async (id) => {
      try {
        openPersonDrawer({ person: await api.get(`/api/admin/people/${id}`), onChange: load });
      } catch (err) {
        toast(err.message, 'error');
      }
    };

    const remove = async (person) => {
      const ok = await confirmDialog({
        title: `Delete ${person.full_name}?`,
        message: 'Their profile and face samples will be permanently removed. Access history is kept.',
        confirmText: 'Delete',
        danger: true,
      });
      if (!ok) return;
      await api.del(`/api/admin/people/${person.id}`);
      toast(`${person.full_name} was deleted.`, 'success');
      load();
    };

    const approve = async (person) => {
      await api.patch(`/api/admin/people/${person.id}`, { status: 'active' });
      toast(`${person.full_name} approved.`, 'success');
      load();
    };

    const row = (p) => {
      const stop = (fn) => (event) => { event.stopPropagation(); fn(p).catch((err) => toast(err.message, 'error')); };
      return h('tr', { class: 'clickable', onclick: () => edit(p.id) },
        h('td', {}, h('div', { class: 'person-cell' }, personAvatar(p),
          h('div', {}, h('strong', {}, p.full_name), h('span', { class: 'mono' }, p.member_id ?? '—')))),
        h('td', {}, typeBadge(p.person_type)),
        h('td', { class: 'hide-sm' }, h('div', { class: 'stack' }, p.job_title ?? '—', h('span', {}, p.department ?? ''))),
        h('td', {}, statusBadge(p)),
        h('td', {}, presence(p.is_inside)),
        h('td', { class: 'num hide-sm' }, String(p.sample_count)),
        h('td', { class: 'hide-sm faint' }, timeAgo(p.last_seen_at)),
        h('td', { class: 'actions' },
          p.status === 'pending' && h('button', { class: 'btn btn-sm', type: 'button', onclick: stop(approve) }, icon('check', 'icon-sm'), 'Approve'),
          h('button', { class: 'btn btn-ghost btn-icon', type: 'button', title: 'Edit', 'aria-label': 'Edit', onclick: (e) => { e.stopPropagation(); edit(p.id); } }, icon('edit')),
          h('button', { class: 'btn btn-ghost btn-icon btn-soft-danger', type: 'button', title: 'Delete', 'aria-label': 'Delete', onclick: stop(remove) }, icon('trash')),
        ),
      );
    };

    async function load() {
      const people = await api.get('/api/admin/people', filters);
      $('.count', toolbar).textContent = `${people.length} ${people.length === 1 ? 'person' : 'people'}`;
      if (!people.length) {
        const filtered = Object.values(filters).some(Boolean);
        tableCard.replaceChildren(filtered
          ? emptyState('search', 'No matches', 'Try a different search or filter.')
          : emptyState('users', 'No one enrolled yet', 'Add a person here, or register at the kiosk.'));
        return;
      }
      tableCard.replaceChildren(h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
        h('thead', {}, h('tr', {},
          h('th', {}, 'Person'), h('th', {}, 'Type'), h('th', { class: 'hide-sm' }, 'Position'),
          h('th', {}, 'Status'), h('th', {}, 'Presence'), h('th', { class: 'num hide-sm' }, 'Faces'),
          h('th', { class: 'hide-sm' }, 'Last seen'), h('th', { class: 'actions' }, h('span', { class: 'sr-only' }, 'Actions')))),
        h('tbody', {}, people.map(row)),
      )));
    }

    const reload = () => load().catch((err) => toast(err.message, 'error'));
    search.addEventListener('input', debounce(() => { filters.q = search.value.trim(); reload(); }));
    toolbar.addEventListener('change', (event) => {
      if (event.target.name in filters) {
        filters[event.target.name] = event.target.value;
        reload();
      }
    });

    setActions(h('button', { class: 'btn btn-primary', type: 'button', onclick: () => openPersonDrawer({ onChange: load }) },
      icon('plus'), 'Add person'));
    await load();
  },
};
