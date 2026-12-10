// Accounts: who can sign in to the admin panel, and with which role, plus the students' own
// logins (for the team website and the app). Admins only.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatStamp } from '../lib/format.js';
import { errorText, t } from '../lib/i18n.js';
import { confirmDialog, toast, withBusy } from '../lib/ui.js';
import { account as signedIn, can } from './auth.js';
import { emptyLine, passwordDialog, sectionHead } from './shared.js';
import { makeEveryLogin } from './student-login.js';

const ROLES = ['admin', 'mentor', 'viewer'];

const roleTag = (role) => h('span', { class: role === 'admin' ? 'tag tag-fill' : role === 'viewer' ? 'tag tag-quiet' : 'tag' }, t(`admin.accounts.roles.${role}`));

/**
 * Who an account is at the kiosk: past closing time, only the linked mentors still in are
 * notified. Members only, mentors first.
 */
function profileSelect(people, selected, attrs = {}) {
  const sorted = [...people].sort((a, b) => (a.role === 'mentor' ? 0 : 1) - (b.role === 'mentor' ? 0 : 1)
    || a.full_name.localeCompare(b.full_name));
  return h('select', { class: 'select', ...attrs },
    h('option', { value: '' }, t('admin.accounts.profileNone')),
    sorted.map((p) => h('option', { value: String(p.id), selected: p.id === selected },
      p.role ? `${p.full_name} · ${t(`team.roles.${p.role}`)}` : p.full_name)));
}

/** The "add account" form. Resolves with the server's answer, or null. */
function addDialog(people) {
  return new Promise((resolve) => {
    const error = h('p', { class: 'form-error', role: 'alert', hidden: true });
    const save = h('button', { class: 'btn btn-primary', type: 'submit' }, t('admin.accounts.create'));
    let created = null;
    const form = h('form', {},
      h('div', { class: 'dialog-body' },
        h('h3', { id: 'add-title' }, t('admin.accounts.addTitle')),
        h('label', { class: 'field' }, h('span', { class: 'field-label req' }, t('admin.accounts.name')),
          h('input', { class: 'input', name: 'display_name', maxlength: 120, required: true, placeholder: t('admin.accounts.namePlaceholder') })),
        h('label', { class: 'field' }, h('span', { class: 'field-label req' }, t('admin.accounts.username')),
          h('input', { class: 'input mono', name: 'username', maxlength: 40, required: true, autocapitalize: 'none', spellcheck: false, placeholder: 'mei.chen' }),
          h('span', { class: 'field-hint' }, t('admin.accounts.usernameHint'))),
        h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('admin.accounts.role')),
          h('select', { class: 'select', name: 'role' }, ROLES.map((role) => h('option', { value: role, selected: role === 'mentor' }, t(`admin.accounts.roles.${role}`))))),
        h('p', { class: 'field-hint' }, t('admin.accounts.roleHelp')),
        h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('admin.accounts.profile')),
          profileSelect(people, null, { name: 'person_id' }),
          h('span', { class: 'field-hint' }, t('admin.accounts.profileHelp'))),
        error),
      h('div', { class: 'dialog-actions' },
        h('button', { class: 'btn btn-quiet', type: 'button', onclick: () => dialog.close() }, t('common.cancel')),
        save));
    const dialog = h('dialog', { class: 'dialog dialog-form', 'aria-labelledby': 'add-title' }, form);
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(form));
      values.person_id = values.person_id ? Number(values.person_id) : null;
      await withBusy(save, async () => {
        try {
          created = await api.post('/api/admin/accounts', values);
          dialog.close();
        } catch (err) {
          error.textContent = errorText(err);
          error.hidden = false;
        }
      });
    });
    dialog.addEventListener('close', () => { dialog.remove(); resolve(created); });
    document.body.append(dialog);
    dialog.showModal();
    form.elements.display_name.focus();
  });
}

export default {
  titleKey: 'admin.nav.accounts',
  headingKey: 'admin.accounts.heading',
  ledeKey: 'admin.accounts.lede',

  async render(view, { signal, setActions }) {
    if (!can('admin')) {
      view.replaceChildren(emptyLine(t('errors.admin_only')));
      return;
    }
    const me = signedIn();

    let people = [];

    async function load() {
      const [accounts, members] = await Promise.all([
        api.get('/api/admin/accounts', null, { signal }),
        api.get('/api/admin/people', { type: 'user' }, { signal }),
      ]);
      people = members;
      const staff = accounts.filter((a) => a.role !== 'student');
      const students = accounts.filter((a) => a.role === 'student');
      const every = h('button', { class: 'btn btn-sm', type: 'button' }, t('admin.studentLogin.every'));
      every.addEventListener('click', () => makeEveryLogin(every, load));
      view.replaceChildren(h('section', {},
        sectionHead(t('admin.accounts.listTitle'), h('span', { class: 'eyebrow' }, String(staff.length))),
        h('div', { class: 'table-wrap' }, h('table', { class: 'table accounts-table' },
          h('thead', {}, h('tr', {},
            h('th', {}, t('admin.accounts.name')),
            h('th', {}, t('admin.accounts.role')),
            h('th', { class: 'hide-sm' }, t('admin.accounts.profile')),
            h('th', { class: 'hide-sm' }, t('admin.accounts.lastLogin')),
            h('th', { class: 'r' }, ''))),
          h('tbody', {}, staff.map((a) => row(a))))),
        h('div', { class: 'role-legend' },
          ROLES.map((role) => h('p', {}, roleTag(role), ' ', t(`admin.accounts.roleText.${role}`))),
          h('p', { class: 'muted' }, h('strong', {}, t('admin.accounts.profile')), ' — ', t('admin.accounts.profileHelp')))),
      h('section', {},
        sectionHead(t('admin.studentLogin.listTitle'), h('span', { class: 'eyebrow' }, String(students.length))),
        h('p', { class: 'muted small section-note' }, t('admin.studentLogin.listText')),
        h('div', { class: 'photo-actions' }, every),
        students.length
          ? h('div', { class: 'table-wrap' }, h('table', { class: 'table accounts-table' },
            h('thead', {}, h('tr', {},
              h('th', {}, t('admin.accounts.name')),
              h('th', { class: 'hide-sm' }, t('admin.accounts.lastLogin')),
              h('th', { class: 'r' }, ''))),
            h('tbody', {}, students.map((a) => studentRow(a)))))
          : emptyLine(t('admin.studentLogin.noneYet'))));
    }

    /** A student's login: no role to choose, and it always belongs to that student. */
    function studentRow(a) {
      return h('tr', { class: a.is_active ? null : 'is-off' },
        h('td', {}, h('div', { class: 'cell-stack' },
          h('strong', {}, a.person_name ?? a.display_name),
          h('span', { class: 'mono' }, a.username),
          a.must_change_password && h('span', { class: 'tone-danger' }, t('admin.accounts.temporaryPending')),
          !a.is_active && h('span', { class: 'tone-danger' }, t('admin.accounts.off')))),
        h('td', { class: 'mono nowrap hide-sm' }, a.last_login_at ? formatStamp(a.last_login_at) : t('admin.accounts.never')),
        h('td', { class: 'r' }, h('div', { class: 'row-actions' },
          h('button', { class: 'btn btn-sm btn-quiet', type: 'button', onclick: (e) => reset(a, e.currentTarget) }, t('admin.accounts.reset')),
          h('button', { class: 'btn btn-sm btn-quiet', type: 'button', onclick: (e) => change(a, { is_active: !a.is_active }, e.currentTarget) },
            t(a.is_active ? 'admin.accounts.turnOff' : 'admin.accounts.turnOn')),
          h('button', { class: 'btn btn-sm btn-danger', type: 'button', onclick: (e) => remove(a, e.currentTarget) }, t('common.delete')))));
    }

    function row(a) {
      const self = a.username === me?.username;
      const select = h('select', { class: 'select select-sm', 'aria-label': t('admin.accounts.role'), disabled: self },
        ROLES.map((role) => h('option', { value: role, selected: role === a.role }, t(`admin.accounts.roles.${role}`))));
      select.addEventListener('change', () => change(a, { role: select.value }, select));
      const known = a.person_id == null || people.some((p) => p.id === a.person_id);
      const profile = profileSelect(known ? people : [...people, { id: a.person_id, full_name: a.person_name ?? '?' }],
        a.person_id, { class: 'select select-sm', 'aria-label': t('admin.accounts.profile') });
      profile.addEventListener('change', () => change(a, { person_id: profile.value ? Number(profile.value) : null }, profile));
      return h('tr', { class: a.is_active ? null : 'is-off' },
        h('td', {}, h('div', { class: 'cell-stack' },
          h('strong', {}, a.display_name, self && h('span', { class: 'muted' }, ` · ${t('admin.accounts.you')}`)),
          h('span', { class: 'mono' }, a.username),
          a.must_change_password && h('span', { class: 'tone-danger' }, t('admin.accounts.temporaryPending')),
          !a.is_active && h('span', { class: 'tone-danger' }, t('admin.accounts.off')))),
        h('td', {}, select),
        h('td', { class: 'hide-sm' }, profile),
        h('td', { class: 'mono nowrap hide-sm' }, a.last_login_at ? formatStamp(a.last_login_at) : t('admin.accounts.never')),
        h('td', { class: 'r' }, h('div', { class: 'row-actions' },
          h('button', { class: 'btn btn-sm btn-quiet', type: 'button', onclick: (e) => reset(a, e.currentTarget) }, t('admin.accounts.reset')),
          !self && h('button', { class: 'btn btn-sm btn-quiet', type: 'button', onclick: (e) => change(a, { is_active: !a.is_active }, e.currentTarget) },
            t(a.is_active ? 'admin.accounts.turnOff' : 'admin.accounts.turnOn')),
          !self && h('button', { class: 'btn btn-sm btn-danger', type: 'button', onclick: (e) => remove(a, e.currentTarget) }, t('common.delete')))));
    }

    async function change(a, patch, control) {
      control.disabled = true;
      try {
        await api.patch(`/api/admin/accounts/${a.id}`, patch);
        toast(t('admin.accounts.updated', { name: a.display_name }), 'success');
      } catch (err) {
        toast(errorText(err), 'error');
      }
      await load();
    }

    async function reset(a, button) {
      const ok = await confirmDialog({
        title: t('admin.accounts.resetTitle', { name: a.display_name }),
        message: t('admin.accounts.resetText'),
        confirmText: t('admin.accounts.reset'),
      });
      if (!ok) return;
      await withBusy(button, async () => {
        try {
          const result = await api.post(`/api/admin/accounts/${a.id}/reset-password`);
          await passwordDialog(a.display_name, result.temporary_password, a.role === 'student' ? a.username : null);
          await load();
        } catch (err) { toast(errorText(err), 'error'); }
      });
    }

    async function remove(a, button) {
      const student = a.role === 'student';
      const ok = await confirmDialog({
        title: t(student ? 'admin.studentLogin.deleteTitle' : 'admin.accounts.deleteTitle', { name: a.display_name }),
        message: t(student ? 'admin.studentLogin.deleteText' : 'admin.accounts.deleteText'),
        confirmText: t('common.delete'),
        danger: true,
      });
      if (!ok) return;
      await withBusy(button, async () => {
        try {
          await api.del(`/api/admin/accounts/${a.id}`);
          toast(t('admin.accounts.deleted', { name: a.display_name }), 'success');
          await load();
        } catch (err) { toast(errorText(err), 'error'); }
      });
    }

    setActions(h('button', {
      class: 'btn btn-primary',
      type: 'button',
      onclick: async () => {
        const created = await addDialog(people);
        if (!created) return;
        await passwordDialog(created.account.display_name, created.temporary_password);
        await load();
      },
    }, t('admin.accounts.add')));

    await load();
  },
};
