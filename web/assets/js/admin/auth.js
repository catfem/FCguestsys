// The signed-in account and what its role may do. The server checks every request; this only
// hides buttons an account cannot use (elements marked data-requires="mentor" or "admin").
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { errorText, t } from '../lib/i18n.js';
import { toast, withBusy } from '../lib/ui.js';

const RANK = { viewer: 0, mentor: 1, admin: 2 };
let current = null;

export const account = () => current;

export function setAccount(info) {
  current = info?.authenticated ? info : null;
  document.body.dataset.role = current?.role ?? '';
}

/** True when the signed-in account has at least `role`. */
export const can = (role) => (RANK[current?.role] ?? -1) >= RANK[role];

/** Mark a control as needing at least `role`. */
export function requires(role, node) {
  if (node) node.dataset.requires = role;
  return node;
}

/**
 * Change your own password. With `forced` (a temporary password) it cannot be dismissed.
 * Resolves with the new session info, or null when cancelled.
 */
export function changePasswordDialog({ forced = false } = {}) {
  return new Promise((resolve) => {
    const field = (name, label, autocomplete) => h('label', { class: 'field' },
      h('span', { class: 'field-label req' }, label),
      h('input', { class: 'input', name, type: 'password', autocomplete, required: true, maxlength: 200 }));
    const error = h('p', { class: 'form-error', role: 'alert', hidden: true });
    const save = h('button', { class: 'btn btn-primary', type: 'submit' }, t('admin.account.save'));
    let result = null;
    const form = h('form', {},
      h('div', { class: 'dialog-body' },
        h('h3', { id: 'password-title' }, t(forced ? 'admin.account.forcedTitle' : 'admin.account.changeTitle')),
        h('p', { class: 'muted' }, t(forced ? 'admin.account.forcedText' : 'admin.account.changeText')),
        field('current', t(forced ? 'admin.account.temporary' : 'admin.account.current'), 'current-password'),
        field('next', t('admin.account.new'), 'new-password'),
        field('again', t('admin.account.again'), 'new-password'),
        h('p', { class: 'field-hint' }, t('admin.account.rule')),
        error),
      h('div', { class: 'dialog-actions' },
        !forced && h('button', { class: 'btn btn-quiet', type: 'button', onclick: () => dialog.close() }, t('common.cancel')),
        save));
    const dialog = h('dialog', { class: 'dialog dialog-form', 'aria-labelledby': 'password-title' }, form);
    const fail = (message) => { error.textContent = message; error.hidden = false; };
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(form));
      if (values.next !== values.again) return fail(t('admin.account.mismatch'));
      await withBusy(save, async () => {
        try {
          result = await api.post('/api/auth/password', { current_password: values.current, new_password: values.next });
          setAccount(result);
          toast(t('admin.account.changed'), 'success');
          dialog.close();
        } catch (err) {
          fail(errorText(err));
        }
      });
      return undefined;
    });
    dialog.addEventListener('cancel', (event) => { if (forced) event.preventDefault(); });
    dialog.addEventListener('close', () => { dialog.remove(); resolve(result); });
    document.body.append(dialog);
    dialog.showModal();
    form.elements.current.focus();
  });
}
