// Member cards: the cards people made for themselves on the team website, who wants a physical
// card (and which kind, at what fee) and who doesn't, and the kinds of physical card the team
// makes. Cards go live as soon as they are saved, so admins can take one down. Fees are only
// shown: payments are not recorded here.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatStamp } from '../lib/format.js';
import { errorText, getLanguage, t } from '../lib/i18n.js';
import { confirmDialog, portrait, toast, withBusy } from '../lib/ui.js';
import { can } from './auth.js';
import { emptyLine, sectionHead } from './shared.js';

const STATES = ['wanted', 'made', 'handed_over'];
const fee = (amount) => t('admin.cards.fee', { amount: amount.toLocaleString() });
const pick = (pair) => (getLanguage() === 'zh-Hant' ? pair.zh || pair.en : pair.en || pair.zh);
const photoUrl = (card) => `/api/admin/member-cards/${card.person_id}/photo?v=${encodeURIComponent(card.updated_at ?? '')}`;

function figure(label, value, note) {
  return h('div', { class: 'figure' },
    h('p', { class: 'eyebrow' }, label),
    h('p', { class: 'figure-value' }, String(value)),
    h('p', { class: 'figure-note' }, note));
}

/** Add or change a kind of physical card. Resolves true when saved. */
function kindDialog(kind = null) {
  return new Promise((resolve) => {
    const error = h('p', { class: 'form-error', role: 'alert', hidden: true });
    const save = h('button', { class: 'btn btn-primary', type: 'submit' }, t('admin.cards.save'));
    let saved = false;
    const field = (name, label, attrs = {}) => h('label', { class: 'field' },
      h('span', { class: `field-label${attrs.required ? ' req' : ''}` }, label),
      h('input', { class: 'input', name, ...attrs }));
    const form = h('form', {},
      h('div', { class: 'dialog-body' },
        h('h3', { id: 'kind-title' }, t(kind ? 'admin.cards.editKind' : 'admin.cards.addKind')),
        field('name_en', t('admin.cards.kindNameEn'), { maxlength: 60, required: true, value: kind?.name.en ?? '', placeholder: t('admin.cards.kindExample') }),
        field('name_zh', t('admin.cards.kindNameZh'), { maxlength: 60, value: kind && kind.name.zh !== kind.name.en ? kind.name.zh : '' }),
        field('fee', t('admin.cards.kindFee'), { type: 'number', min: 0, max: 100000, step: 1, required: true, value: kind?.fee ?? 0, class: 'input mono' }),
        field('note_en', t('admin.cards.kindNoteEn'), { maxlength: 200, value: kind?.note.en ?? '' }),
        field('note_zh', t('admin.cards.kindNoteZh'), { maxlength: 200, value: kind && kind.note.zh !== kind.note.en ? kind.note.zh : '' }),
        h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'active', checked: kind?.active ?? true }), ' ', t('admin.cards.kindOffered')),
        h('p', { class: 'field-hint' }, t('admin.cards.kindHelp')),
        error),
      h('div', { class: 'dialog-actions' },
        h('button', { class: 'btn btn-quiet', type: 'button', onclick: () => dialog.close() }, t('common.cancel')),
        save));
    const dialog = h('dialog', { class: 'dialog dialog-form', 'aria-labelledby': 'kind-title' }, form);
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(form));
      const body = {
        name_en: values.name_en.trim(), name_zh: values.name_zh.trim(), fee: Number(values.fee) || 0,
        note_en: values.note_en.trim(), note_zh: values.note_zh.trim(), active: form.elements.active.checked,
      };
      await withBusy(save, async () => {
        try {
          if (kind) await api.put(`/api/admin/member-cards/kinds/${kind.id}`, body);
          else await api.post('/api/admin/member-cards/kinds', body);
          saved = true;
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
    form.elements.name_en.focus();
  });
}

export default {
  titleKey: 'admin.nav.cards',
  headingKey: 'admin.cards.heading',
  ledeKey: 'admin.cards.lede',

  async render(view, { signal, setActions }) {
    let data = null;

    async function load() {
      data = await api.get('/api/admin/member-cards', null, { signal });
      paint();
    }

    function paint() {
      const { cards, kinds, totals } = data;
      const wanting = cards.filter((c) => c.physical);
      const notNeeded = cards.filter((c) => !c.physical);
      const add = h('button', { class: 'btn btn-sm', type: 'button', dataset: { requires: 'admin' } }, t('admin.cards.addKind'));
      add.addEventListener('click', async () => { if (await kindDialog()) { toast(t('admin.cards.kindSaved'), 'success'); await load(); } });
      if (can('admin')) setActions(add);

      view.replaceChildren(
        h('section', { class: 'figures', 'aria-label': t('admin.cards.figures') },
          figure(t('admin.cards.cards'), totals.cards, totals.hidden ? t('admin.cards.hiddenCount', { count: totals.hidden }) : t('admin.cards.allLive')),
          figure(t('admin.cards.wanted'), totals.wanted, t('admin.cards.notNeededCount', { count: notNeeded.length })),
          figure(t('admin.cards.madeHanded'), totals.made + totals.handed_over, t('admin.cards.madeNote', { made: totals.made, handed: totals.handed_over })),
          figure(t('admin.cards.feesOpen'), totals.fees_open.toLocaleString(), t('admin.cards.feesNote'))),

        h('section', {},
          sectionHead(t('admin.cards.physicalTitle'), h('span', { class: 'eyebrow' }, String(wanting.length))),
          h('p', { class: 'muted small section-note' }, t('admin.cards.physicalText')),
          wanting.length
            ? h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
              h('thead', {}, h('tr', {},
                h('th', {}, t('admin.cards.person')),
                h('th', { class: 'hide-sm' }, t('admin.cards.kind')),
                h('th', { class: 'r hide-sm' }, t('admin.cards.kindFee')),
                h('th', {}, t('admin.cards.state')),
                h('th', { class: 'hide-sm' }, t('admin.cards.since')))),
              h('tbody', {}, wanting.map(physicalRow))))
            : emptyLine(t('admin.cards.nobodyWants'))),

        h('section', {},
          sectionHead(t('admin.cards.notNeededTitle'), h('span', { class: 'eyebrow' }, String(notNeeded.length))),
          notNeeded.length
            ? h('p', { class: 'small' }, notNeeded.map((c) => c.full_name).join(t('common.listSeparator')))
            : emptyLine(t('admin.cards.everyoneWants'))),

        h('section', {},
          sectionHead(t('admin.cards.allTitle'), h('span', { class: 'eyebrow' }, String(cards.length))),
          h('p', { class: 'muted small section-note' }, t('admin.cards.allText')),
          cards.length
            ? h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
              h('thead', {}, h('tr', {},
                h('th', {}, t('admin.cards.card')),
                h('th', { class: 'hide-sm' }, t('admin.cards.person')),
                h('th', { class: 'hide-sm' }, t('admin.cards.updated')),
                h('th', { class: 'r' }, ''))),
              h('tbody', {}, cards.map(cardRow))))
            : emptyLine(t('admin.cards.noCards'))),

        h('section', {},
          sectionHead(t('admin.cards.kindsTitle'), h('span', { class: 'eyebrow' }, String(kinds.length))),
          h('p', { class: 'muted small section-note' }, t('admin.cards.kindsText')),
          kinds.length
            ? h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
              h('thead', {}, h('tr', {},
                h('th', {}, t('admin.cards.kind')),
                h('th', { class: 'r' }, t('admin.cards.kindFee')),
                h('th', { class: 'hide-sm' }, t('admin.cards.kindNote')),
                h('th', { class: 'r' }, ''))),
              h('tbody', {}, kinds.map(kindRow))))
            : emptyLine(t('admin.cards.noKinds'))));
    }

    function physicalRow(c) {
      const select = h('select', { class: 'select select-sm', 'aria-label': t('admin.cards.state'), disabled: !can('mentor'), dataset: { requires: 'mentor' } },
        STATES.map((s) => h('option', { value: s, selected: s === c.physical.state }, t(`admin.cards.states.${s}`))),
        h('option', { value: '' }, t('admin.cards.cancel')));
      select.addEventListener('change', () => setState(c, select.value || null, select));
      return h('tr', {},
        h('td', {}, h('div', { class: 'cell-stack' }, h('strong', {}, c.full_name), h('span', { class: 'muted' }, c.nickname),
          h('span', { class: 'only-sm' }, `${pick(c.physical.kind)} · ${fee(c.physical.fee)}`))),
        h('td', { class: 'hide-sm' }, pick(c.physical.kind)),
        h('td', { class: 'r mono nowrap hide-sm' }, fee(c.physical.fee)),
        h('td', {}, can('mentor') ? select : t(`admin.cards.states.${c.physical.state}`)),
        h('td', { class: 'mono nowrap hide-sm' }, formatStamp(c.physical.since)));
    }

    function cardRow(c) {
      const link = `${data.website}/m/?u=${encodeURIComponent(c.card_id)}`;
      const toggle = h('button', { class: c.hidden ? 'btn btn-sm' : 'btn btn-sm btn-danger', type: 'button', dataset: { requires: 'admin' } },
        t(c.hidden ? 'admin.cards.putBack' : 'admin.cards.takeDown'));
      toggle.addEventListener('click', () => setHidden(c, !c.hidden, toggle));
      return h('tr', { class: c.hidden ? 'is-off' : null },
        h('td', {}, h('div', { class: 'person-cell' },
          portrait(c.nickname || c.full_name, { size: 36, src: c.has_photo ? photoUrl(c) : null }),
          h('div', { class: 'cell-stack' },
            h('strong', {}, c.nickname),
            h('a', { class: 'mono small', href: link, target: '_blank', rel: 'noopener' }, `m/?u=${c.card_id}`),
            c.hidden && h('span', { class: 'tone-danger' }, t('admin.cards.takenDown')),
            c.status !== 'active' && h('span', { class: 'tone-danger' }, t('admin.cards.ownerOff'))))),
        h('td', { class: 'hide-sm' }, c.full_name),
        h('td', { class: 'mono nowrap hide-sm' }, formatStamp(c.updated_at)),
        h('td', { class: 'r' }, can('admin') ? toggle : null));
    }

    function kindRow(k) {
      const edit = h('button', { class: 'btn btn-sm btn-quiet', type: 'button', dataset: { requires: 'admin' } }, t('admin.cards.edit'));
      edit.addEventListener('click', async () => { if (await kindDialog(k)) { toast(t('admin.cards.kindSaved'), 'success'); await load(); } });
      return h('tr', { class: k.active ? null : 'is-off' },
        h('td', {}, h('div', { class: 'cell-stack' },
          h('strong', {}, pick(k.name)),
          !k.active && h('span', { class: 'muted' }, t('admin.cards.notOffered')))),
        h('td', { class: 'r mono nowrap' }, fee(k.fee)),
        h('td', { class: 'small hide-sm' }, pick(k.note)),
        h('td', { class: 'r' }, can('admin') ? edit : null));
    }

    async function setState(c, state, control) {
      if (state === null) {
        const ok = await confirmDialog({
          title: t('admin.cards.cancelTitle', { name: c.full_name }),
          message: t('admin.cards.cancelText'),
          confirmText: t('admin.cards.cancel'),
          danger: true,
        });
        if (!ok) { control.value = c.physical.state; return; }
      }
      control.disabled = true;
      try {
        await api.put(`/api/admin/member-cards/${c.person_id}/physical`, { state });
        toast(t('admin.cards.stateSaved', { name: c.full_name }), 'success');
      } catch (err) { toast(errorText(err), 'error'); }
      await load();
    }

    async function setHidden(c, hidden, button) {
      if (hidden) {
        const ok = await confirmDialog({
          title: t('admin.cards.takeDownTitle', { name: c.nickname }),
          message: t('admin.cards.takeDownText'),
          confirmText: t('admin.cards.takeDown'),
          danger: true,
        });
        if (!ok) return;
      }
      await withBusy(button, async () => {
        try {
          await api.patch(`/api/admin/member-cards/${c.person_id}`, { hidden });
          toast(t(hidden ? 'admin.cards.tookDown' : 'admin.cards.putBackDone', { name: c.nickname }), 'success');
        } catch (err) { toast(errorText(err), 'error'); }
      });
      await load();
    }

    await load();
  },
};
