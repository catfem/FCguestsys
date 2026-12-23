// Access log: every entry, exit and refusal, newest first, with CSV export. Each name the kiosk
// gave shows the face it saw (kept FC_ACCESS_PHOTO_DAYS) and who came second; "Close calls"
// lists the narrow ones. Admins can mark a wrong name ("Not them?"), which the server undoes
// (services/corrections.py).
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatStamp, isoDate, percent, toLocalInputValue } from '../lib/format.js';
import { errorText, t } from '../lib/i18n.js';
import { confirmDialog, portrait, toast, withBusy } from '../lib/ui.js';
import { can } from './auth.js';
import {
  cameraTag, debounce, downloadText, emptyLine, eventKind, eventName, eventReason, filterTabs, marker, sampleUrl,
  sourceTag, toCsv, typeTag,
} from './shared.js';

const PAGE_SIZE = 25;
const KINDS = [
  ['all', 'admin.log.tabAll'],
  ['in', 'admin.log.tabIn'],
  ['out', 'admin.log.tabOut'],
  ['refused', 'admin.log.tabRefused'],
  ['close', 'admin.log.tabClose'],
];
// As the server's corrections.CLOSE_CALL: the person named was less than this far ahead.
const CLOSE_CALL = 0.10;

function apiFilters({ kind, q }) {
  const filters = { q };
  if (kind === 'in' || kind === 'out') Object.assign(filters, { direction: kind, granted: true });
  if (kind === 'refused') filters.granted = false;
  if (kind === 'close') filters.close = true;
  return filters;
}

const photoUrl = (event) => `/api/admin/events/${event.id}/photo`;
const isClose = (e) => e.runner_up_similarity != null && e.similarity != null
  && e.similarity - e.runner_up_similarity < CLOSE_CALL;
// A name the kiosk gave that has not been marked wrong yet.
const canMarkWrong = (e) => e.source === 'kiosk' && e.person_id != null && !e.mistaken_name && e.similarity != null;

/** The face the kiosk saw beside the person's photo on file, to judge the name. */
async function comparePhotos(event, { onWrong }) {
  const name = event.mistaken_name ?? event.person_name;
  const onFile = h('figure', { class: 'compare-face' },
    h('div', { class: 'compare-photo' }, portrait(name, { size: 160 })),
    h('figcaption', {}, t('admin.log.onFile', { name })));
  const close = h('button', { class: 'btn btn-primary', type: 'button' }, t('admin.phones.close'));
  const wrong = onWrong && h('button', { class: 'btn btn-danger', type: 'button', dataset: { requires: 'admin' } },
    t('admin.log.wrongConfirm', { name }));
  const dialog = h('dialog', { class: 'dialog dialog-compare', 'aria-labelledby': 'compare-title' },
    h('div', { class: 'dialog-body' },
      h('h3', { id: 'compare-title' }, t('admin.log.photoTitle')),
      h('p', { class: 'muted' }, formatStamp(event.created_at), ' · ', t('admin.log.colMatch'), ' ', percent(event.similarity),
        event.runner_up_name ? [' · ', t('admin.log.next', { name: event.runner_up_name, match: percent(event.runner_up_similarity) })] : null),
      h('div', { class: 'compare' },
        h('figure', { class: 'compare-face' },
          h('div', { class: 'compare-photo' }, h('img', { src: photoUrl(event), alt: t('admin.log.faceAlt', { name }), width: 160, height: 160 })),
          h('figcaption', {}, t('admin.log.saw'))),
        onFile)),
    h('div', { class: 'dialog-actions' }, wrong, close));
  close.addEventListener('click', () => dialog.close());
  wrong?.addEventListener('click', () => { dialog.close(); onWrong(); });
  dialog.addEventListener('click', (e) => { if (e.target === dialog) dialog.close(); });
  dialog.addEventListener('close', () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
  close.focus();
  const personId = event.person_id ?? event.mistaken_id;
  if (personId == null) return;
  try {
    const person = await api.get(`/api/admin/people/${personId}`);
    const photo = onFile.querySelector('.compare-photo');
    photo.replaceChildren(person.photo_sample_id
      ? portrait(name, { size: 160, src: sampleUrl(person.photo_sample_id) })
      : h('p', { class: 'muted' }, t('admin.log.noFilePhoto')));
  } catch {
    // Deleted since: the initials stay.
  }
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

    async function markWrong(e) {
      const name = e.person_name;
      const ok = await confirmDialog({
        title: t('admin.log.wrongTitle', { name }),
        message: t(e.has_photo ? 'admin.log.wrongMessage' : 'admin.log.wrongMessageNoPhoto', { name }),
        confirmText: t('admin.log.wrongConfirm', { name }),
        danger: true,
      });
      if (!ok) return;
      try {
        await api.post(`/api/admin/events/${e.id}/wrong-person`);
        toast(t('admin.log.wrongDone', { name }), 'success');
        await Promise.all([reload(), showAccuracy()]);
      } catch (err) {
        toast(errorText(err), 'error');
      }
    }

    const face = (e) => {
      if (!e.has_photo) return h('span', { class: 'log-face log-face-none', 'aria-hidden': 'true' });
      const name = e.mistaken_name ?? eventName(e);
      return h('button', {
        class: 'log-face', type: 'button', title: t('admin.log.photoTitle'),
        onclick: () => comparePhotos(e, { onWrong: canMarkWrong(e) && can('admin') ? () => markWrong(e) : null }),
      }, h('img', { src: photoUrl(e), alt: t('admin.log.faceAlt', { name }), loading: 'lazy', decoding: 'async', width: 40, height: 40 }));
    };

    const who = (e) => {
      if (e.mistaken_name) {
        return [
          h('span', { class: 'wrong-name' }, t('admin.log.notThem', { name: e.mistaken_name })),
          h('span', {}, e.person_id ? t('admin.log.profileId', { id: e.person_id }) : t('admin.log.notRegistered')),
          e.corrected_by && h('span', { class: 'muted' }, t('admin.log.markedBy', { name: e.corrected_by })),
        ];
      }
      return [
        h('span', {}, e.person_id
          ? t('admin.log.profileId', { id: e.person_id })
          : t(e.reason_code === 'unregistered' ? 'admin.log.notRegistered' : 'admin.log.profileDeleted')),
        canMarkWrong(e) && h('button', {
          class: 'btn btn-sm btn-quiet wrong-button', type: 'button', dataset: { requires: 'admin' },
          onclick: (event) => withBusy(event.currentTarget, () => markWrong(e)),
        }, t('admin.log.wrongButton')),
      ];
    };

    const row = (e) => {
      const kind = eventKind(e);
      return h('tr', { class: e.mistaken_name ? 'row-wrong' : '' },
        h('td', { class: 'log-face-cell' }, face(e)),
        h('td', { class: 'mono nowrap' }, formatStamp(e.created_at)),
        h('td', {}, h('div', { class: 'cell-stack' }, h('strong', {}, eventName(e)), who(e))),
        h('td', { class: 'hide-md' }, typeTag(e.person_type)),
        h('td', { class: 'log-result' }, marker(kind.cls), ' ', kind.label,
          [sourceTag(e), cameraTag(e), isClose(e) && h('span', { class: 'tag tag-danger' }, t('admin.log.closeTag'))]
            .filter(Boolean).map((tag) => [' ', tag])),
        h('td', { class: 'hide-md muted' }, eventReason(e) ?? '—'),
        h('td', { class: 'r mono hide-md' }, h('div', { class: 'cell-stack' }, percent(e.similarity),
          e.runner_up_name && h('span', { class: 'muted' }, t('admin.log.next', { name: e.runner_up_name, match: percent(e.runner_up_similarity) })))));
    };

    const accuracy = h('p', { class: 'field-hint log-accuracy', hidden: true });
    async function showAccuracy() {
      try {
        const stats = await api.get('/api/admin/events/accuracy', { days: 30 }, { signal });
        const rate = stats.named ? `${((stats.wrong / stats.named) * 100).toFixed(2)}%` : '0%';
        accuracy.textContent = t('admin.log.accuracy', { ...stats, rate });
        accuracy.hidden = stats.named === 0;
      } catch {
        accuracy.hidden = true; // only a summary; the log itself still shows
      }
    }
    view.insertBefore(accuracy, body);
    showAccuracy();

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
            h('th', { class: 'log-face-cell' }, h('span', { class: 'sr-only' }, t('admin.log.colFace'))),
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
            toLocalInputValue(e.created_at).replace('T', ' '), eventName(e), e.person_id ?? '', t(`admin.type.${e.person_type}`),
            c(e.direction), c(e.granted ? 'yes' : 'no'), eventReason(e) ?? '', e.similarity ?? '', e.camera ?? '',
          ]);
        }
        if (offset + 500 >= page.total) break;
      }
      downloadText(`access-log-${isoDate()}.csv`, toCsv(rows));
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
