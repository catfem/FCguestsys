// Choose a registered person in a dialog: a search box over a list, members before guests, an
// optional suggestion on top.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { errorText, t } from '../lib/i18n.js';
import { withBusy } from '../lib/ui.js';
import { personPortrait, subteamLabel } from './shared.js';

const detail = (p) => [p.member_id, p.person_type === 'guest' ? t(`team.roles.${p.role ?? 'visitor'}`) : subteamLabel(p.subteam)]
  .filter(Boolean).join(' · ');

let dialogs = 0;

/**
 * Resolves with what `onSave(person)` returned (it may throw an API error, shown in the dialog
 * so the choice can be changed), or null when cancelled.
 *
 * @param {object} options
 *   title, intro (node or text above the search), saveLabel, choiceText(person) for the line
 *   under the list, query (for GET /api/admin/people, e.g. { type: 'user' }), and
 *   suggestion: { id, note } to put a person on top, chosen to begin with.
 */
export function pickPerson({ title, intro = null, saveLabel, choiceText, query = null, suggestion = null, onSave }) {
  return new Promise((resolve) => {
    const id = `pick-title-${++dialogs}`;
    let people = [];
    let chosen = null;
    let result = null;

    const error = h('p', { class: 'form-error', role: 'alert', hidden: true });
    const search = h('input', {
      class: 'input', type: 'search', autocomplete: 'off', spellcheck: false,
      placeholder: t('admin.pick.find'), 'aria-label': t('admin.pick.find'),
    });
    const list = h('ul', { class: 'pick-list', role: 'listbox', 'aria-labelledby': id });
    const save = h('button', { class: 'btn btn-primary', type: 'submit', disabled: true }, saveLabel);
    const choice = h('p', { class: 'pick-choice' });

    function renderChoice() {
      choice.textContent = chosen ? choiceText(chosen) : t('admin.pick.none');
      save.disabled = !chosen;
    }

    function renderList() {
      const q = search.value.trim().toLowerCase();
      const shown = people
        .filter((p) => !q || p.full_name.toLowerCase().includes(q) || (p.member_id ?? '').toLowerCase().includes(q))
        .sort((a, b) => (b.id === suggestion?.id) - (a.id === suggestion?.id)
          || (a.person_type === 'guest') - (b.person_type === 'guest')
          || a.full_name.localeCompare(b.full_name))
        .slice(0, 60);
      list.replaceChildren(...(shown.length
        ? shown.map((p) => h('li', {}, h('button', {
          type: 'button', role: 'option', 'aria-selected': String(p.id === chosen?.id),
          onclick: () => { chosen = p; renderChoice(); renderList(); },
          ondblclick: () => form.requestSubmit(),
        },
        personPortrait(p, 32),
        h('span', { class: 'pick-who' },
          h('strong', {}, p.full_name),
          h('span', { class: 'small muted' }, [p.id === suggestion?.id ? suggestion.note : null, detail(p)].filter(Boolean).join(' · '))))))
        : [h('li', { class: 'pick-empty muted' }, t('admin.pick.nobody'))]));
    }

    const form = h('form', {},
      h('div', { class: 'dialog-body' },
        h('h3', { id }, title),
        intro,
        search,
        list,
        choice,
        error),
      h('div', { class: 'dialog-actions' },
        h('button', { class: 'btn btn-quiet', type: 'button', onclick: () => dialog.close() }, t('common.cancel')),
        save));
    const dialog = h('dialog', { class: 'dialog dialog-form', 'aria-labelledby': id }, form);

    search.addEventListener('input', renderList);
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!chosen) return;
      await withBusy(save, async () => {
        try {
          result = await onSave(chosen);
          dialog.close();
        } catch (err) {
          error.textContent = errorText(err);
          error.hidden = false;
        }
      });
    });
    dialog.addEventListener('close', () => { dialog.remove(); resolve(result); });

    renderChoice();
    list.append(h('li', { class: 'pick-empty' }, h('span', { class: 'spinner', 'aria-hidden': 'true' })));
    document.body.append(dialog);
    dialog.showModal();
    search.focus();
    api.get('/api/admin/people', query).then((all) => {
      people = all;
      chosen = people.find((p) => p.id === suggestion?.id) ?? null;
      renderChoice();
      renderList();
    }).catch((err) => {
      error.textContent = errorText(err);
      error.hidden = false;
      list.replaceChildren();
    });
  });
}
