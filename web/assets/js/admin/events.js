// Access log: paginated, filterable history of every check-in/out decision.
import { api } from '../api.js';
import { icon } from '../icons.js';
import { $, confirmDialog, formatDateTime, h, toast } from '../ui.js';
import { debounce, emptyState, eventIcon, eventLabel, loading, typeBadge } from './widgets.js';

const PAGE_SIZE = 25;

export default {
  title: 'Access log',
  subtitle: 'Every recognized entry and exit',

  async render(view, { setActions }) {
    const filters = { q: '', direction: '', granted: '' };
    let offset = 0;

    const search = h('input', { class: 'input', type: 'search', placeholder: 'Search by name…', 'aria-label': 'Search' });
    const toolbar = h('div', { class: 'toolbar' },
      h('div', { class: 'input-icon' }, icon('search'), search),
      h('select', { class: 'select', name: 'direction', 'aria-label': 'Direction' },
        h('option', { value: '' }, 'In & out'), h('option', { value: 'in' }, 'Check-ins'), h('option', { value: 'out' }, 'Check-outs')),
      h('select', { class: 'select', name: 'granted', 'aria-label': 'Result' },
        h('option', { value: '' }, 'Any result'), h('option', { value: 'true' }, 'Granted'), h('option', { value: 'false' }, 'Denied')),
      h('span', { class: 'count' }),
    );
    const tableCard = h('section', { class: 'card' }, loading());
    view.append(toolbar, tableCard);

    const row = (e) => h('tr', {},
      h('td', { class: 'faint' }, formatDateTime(e.created_at)),
      h('td', {}, h('div', { class: 'person-cell' }, eventIcon(e), h('div', {}, h('strong', {}, e.person_name),
        h('span', {}, e.person_id ? `#${e.person_id}` : 'deleted')))),
      h('td', {}, typeBadge(e.person_type)),
      h('td', {}, h('span', { class: `badge badge-${e.granted ? (e.direction === 'in' ? 'success' : 'info') : 'danger'}` }, eventLabel(e))),
      h('td', { class: 'hide-sm muted' }, e.reason ?? '—'),
      h('td', { class: 'num hide-sm' }, e.similarity == null ? '—' : `${Math.round(e.similarity * 100)}%`),
    );

    async function load() {
      const page = await api.get('/api/admin/events', { ...filters, limit: PAGE_SIZE, offset });
      $('.count', toolbar).textContent = `${page.total} event${page.total === 1 ? '' : 's'}`;
      if (!page.items.length) {
        tableCard.replaceChildren(emptyState('list', 'No events', 'Recognized scans at the kiosk are recorded here.'));
        return;
      }
      const last = Math.min(offset + PAGE_SIZE, page.total);
      tableCard.replaceChildren(
        h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
          h('thead', {}, h('tr', {}, h('th', {}, 'Time'), h('th', {}, 'Person'), h('th', {}, 'Type'), h('th', {}, 'Result'),
            h('th', { class: 'hide-sm' }, 'Reason'), h('th', { class: 'num hide-sm' }, 'Match'))),
          h('tbody', {}, page.items.map(row)))),
        h('div', { class: 'pagination' },
          h('span', {}, `${offset + 1}–${last} of ${page.total}`),
          h('div', {},
            h('button', { class: 'btn btn-sm', type: 'button', disabled: offset === 0, onclick: () => go(offset - PAGE_SIZE) }, icon('chevronLeft', 'icon-sm'), 'Previous'),
            h('button', { class: 'btn btn-sm', type: 'button', disabled: last >= page.total, onclick: () => go(offset + PAGE_SIZE) }, 'Next', icon('chevronRight', 'icon-sm')))),
      );
    }

    const go = (next) => { offset = Math.max(0, next); load().catch((err) => toast(err.message, 'error')); };
    search.addEventListener('input', debounce(() => { filters.q = search.value.trim(); go(0); }));
    toolbar.addEventListener('change', (event) => {
      if (event.target.name in filters) { filters[event.target.name] = event.target.value; go(0); }
    });

    setActions(
      h('button', { class: 'btn', type: 'button', onclick: () => go(offset) }, icon('refresh', 'icon-sm'), 'Refresh'),
      h('button', {
        class: 'btn btn-soft-danger', type: 'button',
        onclick: async () => {
          const ok = await confirmDialog({ title: 'Clear the access log?', message: 'All access events will be permanently deleted.', confirmText: 'Clear log', danger: true });
          if (!ok) return;
          const result = await api.del('/api/admin/events');
          toast(result.message, 'success');
          go(0);
        },
      }, icon('trash', 'icon-sm'), 'Clear log'),
    );
    await load();
  },
};
