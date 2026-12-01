// Access log: every entry, exit and refusal, newest first, with CSV export.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatStamp, percent, plural } from '../lib/format.js';
import { confirmDialog, toast, withBusy } from '../lib/ui.js';
import {
  debounce, downloadText, emptyLine, eventKind, filterTabs, marker, toCsv, typeTag,
} from './shared.js';

const PAGE_SIZE = 25;
const KINDS = [
  ['all', 'All scans'],
  ['in', 'Entries'],
  ['out', 'Exits'],
  ['refused', 'Refused'],
];

function apiFilters({ kind, q }) {
  const filters = { q };
  if (kind === 'in' || kind === 'out') Object.assign(filters, { direction: kind, granted: true });
  if (kind === 'refused') filters.granted = false;
  return filters;
}

export default {
  title: 'Access log',
  heading: 'Access log',
  lede: 'Every recognized face at the kiosk, newest first. Unrecognized faces are not logged.',

  async render(view, { signal, params, setParams, setActions }) {
    const state = {
      kind: KINDS.some(([k]) => k === params.kind) ? params.kind : 'all',
      q: params.q ?? '',
      page: Math.max(0, Number.parseInt(params.page ?? '1', 10) - 1) || 0,
    };

    const search = h('input', { class: 'input', type: 'search', value: state.q, placeholder: 'Search by name', 'aria-label': 'Search by name', autocomplete: 'off' });
    const tabs = filterTabs('Show', KINDS, state.kind, (kind) => { state.kind = kind; state.page = 0; safeReload(); });
    const body = h('div', {});
    view.replaceChildren(h('div', { class: 'toolbar' }, tabs.el, h('label', { class: 'search' }, search)), body);

    const row = (e) => {
      const kind = eventKind(e);
      return h('tr', {},
        h('td', { class: 'mono nowrap' }, formatStamp(e.created_at)),
        h('td', {}, h('div', { class: 'cell-stack' }, h('strong', {}, e.person_name),
          h('span', {}, e.person_id ? `Profile #${e.person_id}` : 'Profile deleted'))),
        h('td', { class: 'hide-md' }, typeTag(e.person_type)),
        h('td', { class: 'nowrap' }, marker(kind.cls), ' ', kind.label),
        h('td', { class: 'hide-md muted' }, e.reason ?? '—'),
        h('td', { class: 'r mono hide-md' }, percent(e.similarity)));
    };

    async function reload() {
      setParams({ kind: state.kind === 'all' ? '' : state.kind, q: state.q, page: state.page ? state.page + 1 : '' });
      tabs.render(state.kind);
      const page = await api.get('/api/admin/events',
        { ...apiFilters(state), limit: PAGE_SIZE, offset: state.page * PAGE_SIZE }, { signal });
      if (!page.items.length && state.page > 0) { // e.g. after clearing filters on a late page
        state.page = 0;
        return reload();
      }
      if (!page.items.length) {
        body.replaceChildren(emptyLine(state.q || state.kind !== 'all'
          ? 'No scans match these filters.'
          : 'No scans recorded yet. They appear here as people use the kiosk.'));
        return;
      }
      const first = state.page * PAGE_SIZE + 1;
      const last = first + page.items.length - 1;
      body.replaceChildren(
        h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
          h('thead', {}, h('tr', {},
            h('th', {}, 'When'), h('th', {}, 'Person'), h('th', { class: 'hide-md' }, 'Type'), h('th', {}, 'Result'),
            h('th', { class: 'hide-md' }, 'Reason'), h('th', { class: 'r hide-md' }, 'Match'))),
          h('tbody', {}, page.items.map(row)))),
        h('div', { class: 'table-foot' },
          h('span', {}, `${first}–${last} of ${plural(page.total, 'scan')}`),
          h('div', { class: 'pager' },
            h('button', { class: 'btn btn-sm btn-quiet', type: 'button', disabled: state.page === 0, onclick: () => { state.page -= 1; safeReload(); } }, '← Newer'),
            h('button', { class: 'btn btn-sm btn-quiet', type: 'button', disabled: last >= page.total, onclick: () => { state.page += 1; safeReload(); } }, 'Older →'))),
      );
    }

    function safeReload() {
      return reload().catch((err) => { if (!signal.aborted) toast(err.message, 'error'); });
    }

    async function exportCsv() {
      const rows = [['Time (UTC)', 'Person', 'Profile ID', 'Type', 'Direction', 'Admitted', 'Reason', 'Match']];
      for (let offset = 0; ; offset += 500) {
        const page = await api.get('/api/admin/events', { ...apiFilters(state), limit: 500, offset }, { signal });
        for (const e of page.items) {
          rows.push([e.created_at, e.person_name, e.person_id ?? '', e.person_type, e.direction, e.granted ? 'yes' : 'no', e.reason ?? '', e.similarity ?? '']);
        }
        if (offset + 500 >= page.total) break;
      }
      const stamp = new Date().toISOString().slice(0, 10);
      downloadText(`access-log-${stamp}.csv`, toCsv(rows));
      toast(`Exported ${plural(rows.length - 1, 'scan')}.`, 'success');
    }

    async function clearLog() {
      const ok = await confirmDialog({
        title: 'Delete the whole access log?',
        message: 'Every entry, exit and refusal is removed permanently. Download a CSV first if you need a record.',
        confirmText: 'Delete all scans',
        danger: true,
      });
      if (!ok) return;
      const result = await api.del('/api/admin/events');
      toast(result.message, 'success');
      state.page = 0;
      await reload();
    }

    const guard = (fn) => (event) => withBusy(event.currentTarget, () => fn().catch((err) => {
      if (!signal.aborted) toast(err.message, 'error');
    }));

    search.addEventListener('input', debounce(() => {
      state.q = search.value.trim();
      state.page = 0;
      safeReload();
    }, 250));
    setActions(
      h('button', { class: 'btn', type: 'button', onclick: guard(exportCsv) }, 'Download CSV'),
      h('button', { class: 'btn btn-danger', type: 'button', onclick: guard(clearLog) }, 'Delete log'),
    );

    await reload();
  },
};
