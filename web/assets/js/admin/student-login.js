// A student's own login: a username and password for the team website and the app (student
// mode). Admins make one on the student's page, or one for every student at once on the Accounts
// page. The student chooses their own password, and may change the username, when they first sign
// in. Admins only: the server refuses everyone else.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatStamp } from '../lib/format.js';
import { errorText, t } from '../lib/i18n.js';
import { confirmDialog, icon, toast, withBusy } from '../lib/ui.js';
import { downloadText, passwordDialog, toCsv } from './shared.js';

/** The "Login" section of a student's page. */
export function studentLogin(person) {
  const box = h('ul', { class: 'phone-list' }, h('li', { class: 'empty-line' }, t('common.loading')));
  const active = person.status === 'active';
  const make = h('button', { class: 'btn btn-sm', type: 'button', disabled: !active }, icon('plus'), t('admin.studentLogin.make'));

  async function load() {
    try {
      render(await api.get(`/api/admin/people/${person.id}/login`));
    } catch (err) {
      box.replaceChildren(h('li', { class: 'empty-line' }, errorText(err)));
    }
  }

  function render(login) {
    make.hidden = Boolean(login.account_id);
    if (!login.account_id) {
      box.replaceChildren(h('li', { class: 'empty-line' }, t('admin.studentLogin.none')));
      return;
    }
    const state = !login.is_active ? t('admin.accounts.off')
      : login.must_change_password ? t('admin.accounts.temporaryPending')
        : login.last_login_at ? t('admin.studentLogin.lastLogin', { when: formatStamp(login.last_login_at) })
          : t('admin.studentLogin.never');
    box.replaceChildren(h('li', {},
      h('div', { class: 'who' },
        h('strong', { class: 'mono' }, login.username),
        h('span', { class: `small ${login.is_active && !login.must_change_password ? 'muted' : 'tone-danger'}` }, state)),
      h('div', { class: 'row-actions' },
        h('button', { class: 'btn btn-sm btn-quiet', type: 'button', onclick: (e) => reset(login, e.currentTarget) }, t('admin.accounts.reset')),
        h('button', { class: 'btn btn-sm btn-quiet', type: 'button', onclick: (e) => remove(login, e.currentTarget) }, t('common.delete')))));
  }

  make.addEventListener('click', () => withBusy(make, async () => {
    try {
      const made = await api.post(`/api/admin/people/${person.id}/login`);
      await passwordDialog(person.full_name, made.temporary_password, made.account.username);
    } catch (err) { toast(errorText(err), 'error'); }
    await load();
  }));

  async function reset(login, button) {
    const ok = await confirmDialog({
      title: t('admin.accounts.resetTitle', { name: person.full_name }),
      message: t('admin.accounts.resetText'),
      confirmText: t('admin.accounts.reset'),
    });
    if (!ok) return;
    await withBusy(button, async () => {
      try {
        const result = await api.post(`/api/admin/accounts/${login.account_id}/reset-password`);
        await passwordDialog(person.full_name, result.temporary_password, result.account.username);
      } catch (err) { toast(errorText(err), 'error'); }
    });
    await load();
  }

  async function remove(login, button) {
    const ok = await confirmDialog({
      title: t('admin.studentLogin.deleteTitle', { name: person.full_name }),
      message: t('admin.studentLogin.deleteText'),
      confirmText: t('common.delete'),
      danger: true,
    });
    if (!ok) return;
    await withBusy(button, async () => {
      try {
        await api.del(`/api/admin/accounts/${login.account_id}`);
        toast(t('admin.studentLogin.deleted', { name: person.full_name }), 'success');
      } catch (err) { toast(errorText(err), 'error'); }
    });
    await load();
  }

  load();
  return h('div', { class: 'phones' },
    h('p', { class: 'small muted' }, t(active ? 'admin.studentLogin.help' : 'admin.studentLogin.notActive')),
    box,
    h('div', { class: 'photo-actions' }, make));
}

/** The new logins with their temporary passwords, shown once, with a CSV to hand them out. */
function madeDialog(made) {
  return new Promise((resolve) => {
    const download = () => downloadText(`student-logins-${new Date().toISOString().slice(0, 10)}.csv`, toCsv([
      [t('admin.accounts.name'), t('admin.accounts.username'), t('admin.studentLogin.password')],
      ...made.map((m) => [m.full_name, m.username, m.temporary_password]),
    ]));
    const dialog = h('dialog', { class: 'dialog dialog-scroll dialog-wide', 'aria-labelledby': 'made-title' },
      h('div', { class: 'dialog-body' },
        h('h3', { id: 'made-title' }, t('admin.studentLogin.madeTitle', { count: made.length })),
        h('p', { class: 'muted' }, t('admin.studentLogin.madeText')),
        h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
          h('thead', {}, h('tr', {},
            h('th', {}, t('admin.accounts.name')),
            h('th', {}, t('admin.accounts.username')),
            h('th', {}, t('admin.studentLogin.password')))),
          h('tbody', {}, made.map((m) => h('tr', {},
            h('td', {}, m.full_name),
            h('td', { class: 'mono' }, m.username),
            h('td', { class: 'mono nowrap' }, m.temporary_password))))))),
      h('div', { class: 'dialog-actions' },
        h('button', { class: 'btn', type: 'button', onclick: download }, icon('download'), t('admin.studentLogin.download')),
        h('button', { class: 'btn btn-primary', type: 'button', onclick: () => dialog.close() }, t('admin.accounts.done'))));
    dialog.addEventListener('close', () => { dialog.remove(); resolve(); });
    document.body.append(dialog);
    dialog.showModal();
  });
}

/** "Logins for every student": one for each active student who has none. */
export async function makeEveryLogin(button, done) {
  const ok = await confirmDialog({
    title: t('admin.studentLogin.everyTitle'),
    message: t('admin.studentLogin.everyText'),
    confirmText: t('admin.studentLogin.every'),
  });
  if (!ok) return;
  await withBusy(button, async () => {
    try {
      const made = await api.post('/api/admin/accounts/students');
      if (!made.length) {
        toast(t('admin.studentLogin.everyNone'), 'success');
        return;
      }
      await madeDialog(made);
      await done();
    } catch (err) { toast(errorText(err), 'error'); }
  });
}
