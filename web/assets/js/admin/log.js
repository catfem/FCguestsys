// Access log: every entry, exit and refusal, newest first, with CSV export.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatStamp, percent } from '../lib/format.js';
import { errorText, t } from '../lib/i18n.js';
import { confirmDialog, toast, withBusy } from '../lib/ui.js';
import {
  cameraTag, debounce, downloadText, emptyLine, eventKind, eventName, eventReason, filterTabs, marker, sourceTag, toCsv,
  typeTag,
} from './shared.js';

const PAGE_SIZE = 25;
const KINDS = [
  ['all', 'admin.log.tabAll'],
  ['in', 'admin.log.tabIn'],
  ['out', 'admin.log.tabOut'],
  ['refused', 'admin.log.tabRefused'],
];

function apiFilters({ kind, q }) {
  const filters = { q };
  if (kind === 'in' || kind === 'out') Object.assign(filters, { direction: kind, granted: true });
  if (kind === 'refused') filters.granted = false;
  return filters;
}

export default {
  titleKey: 'admin.log.title',
  ledeKey: 'admin.log.lede',

  async render(view, { signal, params, setParams, setActions }) {
    const state = {
      kind: KINDS.some(([k]) => k === params.kind) ? params.kind : 'all',
      q: params.q ?? '',
      page: Math.max(0, Number.parseInt(params.page ?? '1', 10) - 1) || 0,
    };

    const search = h('input', {
      class: 'input', type: 'search', value: state.q, placeholder: t('admin.log.search'),
      'aria-label': t('admin.log.search'), autocomplete: 'off',
    });
    const tabs = filterTabs('admin.show', KINDS, state.kind, (kind) => { state.kind = kind; state.page = 0; safeReload(); });
    const body = h('div', {});
    view.replaceChildren(h('div', { class: 'toolbar' }, tabs.el, h('label', { class: 'search' }, search)), body);

    const row = (e) => {
      const kind = eventKind(e);
      return h('tr', {},
        h('td', { class: 'mono nowrap' }, formatStamp(e.created_at)),
        h('td', {}, h('div', { class: 'cell-stack' }, h('strong', {}, eventName(e)),
          h('span', {}, e.person_id
            ? t('admin.log.profileId', { id: e.person_id })
            : t(e.reason_code === 'unregistered' ? 'admin.log.notRegistered' : 'admin.log.profileDeleted')))),
        h('td', { class: 'hide-md' }, typeTag(e.person_type)),
        h('td', { class: 'nowrap' }, marker(kind.cls), ' ', kind.label,
          [sourceTag(e), cameraTag(e)].filter(Boolean).map((tag) => [' ', tag])),
        h('td', { class: 'hide-md muted' }, eventReason(e) ?? '—'),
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
        body.replaceChildren(emptyLine(state.q || state.kind !== 'all' ? t('admin.log.noMatch') : t('admin.overview.noScans')));
        return;
      }
      const first = state.page * PAGE_SIZE + 1;
      const last = first + page.items.length - 1;
      body.replaceChildren(
        h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
          h('thead', {}, h('tr', {},
            h('th', {}, t('admin.log.colWhen')), h('th', {}, t('admin.log.colPerson')),
            h('th', { class: 'hide-md' }, t('admin.log.colType')), h('th', {}, t('admin.log.colResult')),
            h('th', { class: 'hide-md' }, t('admin.log.colReason')), h('th', { class: 'r hide-md' }, t('admin.log.colMatch')))),
          h('tbody', {}, page.items.map(row)))),
        h('div', { class: 'table-foot' },
          h('span', {}, t('admin.log.range', { first, last, total: page.total })),
          h('div', { class: 'pager' },
            h('button', { class: 'btn btn-sm btn-quiet', type: 'button', disabled: state.page === 0, onclick: () => { state.page -= 1; safeReload(); } }, t('admin.log.newer')),
            h('button', { class: 'btn btn-sm btn-quiet', type: 'button', disabled: last >= page.total, onclick: () => { state.page += 1; safeReload(); } }, t('admin.log.older')))),
      );
    }

    function safeReload() {
      return reload().catch((err) => { if (!signal.aborted) toast(errorText(err), 'error'); });
    }

    async function exportCsv() {
      const c = (key) => t(`admin.log.csv.${key}`);
      const rows = [[c('time'), c('person'), c('profileId'), c('type'), c('direction'), c('admitted'), c('reason'), c('match'), c('camera')]];
      for (let offset = 0; ; offset += 500) {
        const page = await api.get('/api/admin/events', { ...apiFilters(state), limit: 500, offset }, { signal });
        for (const e of page.items) {
          rows.push([
            e.created_at, eventName(e), e.person_id ?? '', t(`admin.type.${e.person_type}`),
            c(e.direction), c(e.granted ? 'yes' : 'no'), eventReason(e) ?? '', e.similarity ?? '', e.camera ?? '',
          ]);
        }
        if (offset + 500 >= page.total) break;
      }
      const stamp = new Date().toISOString().slice(0, 10);
      downloadText(`access-log-${stamp}.csv`, toCsv(rows));
      toast(t('admin.log.exported', { count: rows.length - 1 }), 'success');
    }

    async function clearLog() {
      const ok = await confirmDialog({
        title: t('admin.log.deleteTitle'),
        message: t('admin.log.deleteMessage'),
        confirmText: t('admin.log.deleteConfirm'),
        danger: true,
      });
      if (!ok) return;
      const result = await api.del('/api/admin/events');
      toast(t('admin.log.deleted', { count: result.count ?? 0 }), 'success');
      state.page = 0;
      await reload();
    }

    const guard = (fn) => (event) => withBusy(event.currentTarget, () => fn().catch((err) => {
      if (!signal.aborted) toast(errorText(err), 'error');
    }));

    search.addEventListener('input', debounce(() => {
      state.q = search.value.trim();
      state.page = 0;
      safeReload();
    }, 250));
    setActions(
      h('button', { class: 'btn', type: 'button', onclick: guard(exportCsv) }, t('admin.log.download')),
      h('button', { class: 'btn btn-danger', dataset: { requires: 'admin' }, type: 'button', onclick: guard(clearLog) }, t('admin.log.deleteLog')),
    );

    await reload();
  },
};
