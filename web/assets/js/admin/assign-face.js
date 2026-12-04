// "This is…": an unregistered face is someone already registered whom the kiosk did not
// recognise (a new angle, poor light). Its saved photos become more samples of theirs, so the
// kiosk knows them from that angle next time, and its visits move to them in the log.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { errorText, t } from '../lib/i18n.js';
import { toast, withBusy } from '../lib/ui.js';
import { captureUrl, personPortrait, subteamLabel } from './shared.js';

const detail = (p) => [p.member_id, p.person_type === 'guest' ? t(`team.roles.${p.role ?? 'visitor'}`) : subteamLabel(p.subteam)]
  .filter(Boolean).join(' · ');

/**
 * Pick who `face` (from GET /api/admin/captures) is, then add its photos to them. The face's
 * `suggestion`, if any, is chosen to begin with. Resolves with the person, or null.
 */
export function assignFace(face) {
  return new Promise((resolve) => {
    let people = [];
    let chosen = face.suggestion ? { id: face.suggestion.person_id, full_name: face.suggestion.full_name } : null;
    let assigned = null;

    const error = h('p', { class: 'form-error', role: 'alert', hidden: true });
    const search = h('input', {
      class: 'input', type: 'search', autocomplete: 'off', spellcheck: false,
      placeholder: t('admin.captures.findPlaceholder'), 'aria-label': t('admin.captures.findPlaceholder'),
    });
    const list = h('ul', { class: 'pick-list', role: 'listbox', 'aria-label': t('admin.captures.assignTitle', { n: face.id }) });
    const save = h('button', { class: 'btn btn-primary', type: 'submit', disabled: !chosen }, t('admin.captures.assignSave'));
    const choice = h('p', { class: 'pick-choice' });

    function renderChoice() {
      choice.replaceChildren(chosen
        ? t('admin.captures.assignChoice', { name: chosen.full_name, count: face.sample_count })
        : t('admin.captures.assignNone'));
      save.disabled = !chosen;
    }

    function renderList() {
      const q = search.value.trim().toLowerCase();
      const shown = people
        .filter((p) => !q || p.full_name.toLowerCase().includes(q) || (p.member_id ?? '').toLowerCase().includes(q))
        // The suggestion first, then members before guests, then by name.
        .sort((a, b) => (b.id === face.suggestion?.person_id) - (a.id === face.suggestion?.person_id)
          || (a.person_type === 'guest') - (b.person_type === 'guest')
          || a.full_name.localeCompare(b.full_name))
        .slice(0, 60);
      list.replaceChildren(...(shown.length
        ? shown.map((p) => h('li', {}, h('button', {
          type: 'button', role: 'option', 'aria-selected': String(p.id === chosen?.id),
          onclick: () => { chosen = p; renderChoice(); renderList(); },
        },
        personPortrait(p, 32),
        h('span', { class: 'pick-who' },
          h('strong', {}, p.full_name),
          h('span', { class: 'small muted' }, p.id === face.suggestion?.person_id
            ? [t('admin.captures.looksLike'), detail(p)].filter(Boolean).join(' · ')
            : detail(p))))))
        : [h('li', { class: 'pick-empty muted' }, t('admin.captures.findNone'))]));
    }

    const form = h('form', {},
      h('div', { class: 'dialog-body' },
        h('h3', { id: 'assign-title' }, t('admin.captures.assignTitle', { n: face.id })),
        h('div', { class: 'assign-head' },
          h('div', { class: 'face-photo' }, h('img', { src: captureUrl(face.id), alt: t('admin.captures.photoAlt', { n: face.id }) })),
          h('p', { class: 'muted' }, t('admin.captures.assignText'))),
        search,
        list,
        choice,
        error),
      h('div', { class: 'dialog-actions' },
        h('button', { class: 'btn btn-quiet', type: 'button', onclick: () => dialog.close() }, t('common.cancel')),
        save));
    const dialog = h('dialog', { class: 'dialog dialog-form', 'aria-labelledby': 'assign-title' }, form);

    search.addEventListener('input', renderList);
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!chosen) return;
      await withBusy(save, async () => {
        try {
          assigned = await api.post(`/api/admin/captures/${face.id}/assign`, { person_id: chosen.id });
          toast(t('admin.captures.assigned', { name: assigned.full_name, count: face.sample_count }), 'success');
          dialog.close();
        } catch (err) {
          error.textContent = errorText(err);
          error.hidden = false;
        }
      });
    });
    dialog.addEventListener('close', () => { dialog.remove(); resolve(assigned); });

    renderChoice();
    list.append(h('li', { class: 'pick-empty' }, h('span', { class: 'spinner', 'aria-hidden': 'true' })));
    document.body.append(dialog);
    dialog.showModal();
    search.focus();
    api.get('/api/admin/people').then((all) => {
      people = all;
      renderList();
    }).catch((err) => {
      error.textContent = errorText(err);
      error.hidden = false;
      list.replaceChildren();
    });
  });
}
