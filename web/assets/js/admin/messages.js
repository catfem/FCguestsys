// Messages: students write to the mentors from the app on their own phone; any mentor or admin
// reads and answers here. One conversation per student. View-only accounts do not see them.
import { api, isAbort } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatStamp, timeAgo } from '../lib/format.js';
import { errorText, t } from '../lib/i18n.js';
import { confirmDialog, toast, withBusy } from '../lib/ui.js';
import { can } from './auth.js';
import { SUBTEAMS, teamsText } from './classes.js';
import { pickPerson } from './person-picker.js';
import { openPersonEditor } from './person-editor.js';
import { emptyLine, personPortrait, sectionHead, subteamLabel } from './shared.js';

const REFRESH_MS = 10000;
const MAX_LENGTH = 1000;

/** A message's first line, shortened, for the list. */
const preview = (text) => {
  const line = text.split('\n')[0];
  return line.length > 90 ? `${line.slice(0, 88)}…` : line;
};

function conversationList(conversations, selected) {
  if (!conversations.length) return emptyLine(t('admin.messages.none'));
  return h('ul', { class: 'convo-list' }, conversations.map((c) => h('li', {},
    h('a', {
      href: `#/messages?person=${c.person.id}`,
      class: c.unread ? 'is-unread' : null,
      'aria-current': c.person.id === selected ? 'true' : null,
    },
    personPortrait(c.person, 40),
    h('span', { class: 'convo-text' },
      h('span', { class: 'convo-top' },
        h('strong', {}, c.person.full_name),
        h('span', { class: 'mono small muted' }, timeAgo(c.last.created_at))),
      h('span', { class: 'convo-last' },
        c.last.from_student ? '' : `${c.last.author_name}: `,
        preview(c.last.body))),
    c.unread > 0 && h('span', { class: 'count-badge', 'aria-label': t('admin.messages.unread', { count: c.unread }) }, String(c.unread))))));
}

function bubble(message, student) {
  const mine = !message.from_student;
  return h('li', { class: `bubble ${mine ? 'bubble-out' : 'bubble-in'}` },
    h('div', { class: 'bubble-meta small' },
      h('strong', {}, mine ? message.author_name : student.full_name),
      ' · ',
      h('time', { datetime: message.created_at, class: 'mono' }, formatStamp(message.created_at))),
    h('div', { class: 'bubble-body' }, message.body),
    mine && h('div', { class: 'bubble-state small muted' }, t(message.read_at ? 'admin.messages.seen' : 'admin.messages.sent')));
}

/* ----------------------------------------------------------- announcements */
const SHOWN = 3; // the rest behind "Show all"

function announcementList(items, { expanded, onExpand, onDelete }) {
  if (!items.length) return emptyLine(t('admin.announce.none'));
  const shown = expanded ? items : items.slice(0, SHOWN);
  return h('div', {},
    h('ul', { class: 'announce-list' }, shown.map((a) => h('li', {},
      h('p', { class: 'announce-body' }, a.body),
      h('div', { class: 'announce-meta small' },
        h('span', { class: 'tag tag-quiet' }, teamsText(a.subteams)),
        h('span', { class: 'muted' }, `${a.author_name} · ${timeAgo(a.created_at)}`),
        h('button', {
          class: 'btn btn-sm btn-quiet announce-delete', type: 'button',
          'aria-label': t('admin.announce.deleteLabel'),
          onclick: (event) => onDelete(a, event.currentTarget),
        }, t('common.delete')))))),
    items.length > SHOWN && !expanded
      && h('button', { class: 'btn btn-sm btn-quiet', type: 'button', onclick: onExpand }, t('admin.announce.showAll', { count: items.length })));
}

/** Write an announcement to every student or some teams. Resolves with it, or null. */
function writeAnnouncement() {
  return new Promise((resolve) => {
    let saved = null;
    const body = h('textarea', { class: 'input', id: 'announce-body', rows: 5, maxlength: MAX_LENGTH, required: true, placeholder: t('admin.announce.placeholder') });
    const teams = SUBTEAMS.map((value) => h('input', { type: 'checkbox', id: `announce-${value}`, value }));
    const error = h('p', { class: 'form-error', role: 'alert', hidden: true });
    const send = h('button', { class: 'btn btn-primary', type: 'submit' }, t('admin.announce.send'));
    const form = h('form', {},
      h('div', { class: 'dialog-body' },
        h('h3', { id: 'announce-head' }, t('admin.announce.title')),
        h('p', { class: 'muted' }, t('admin.announce.lede')),
        h('label', { class: 'field', for: 'announce-body' }, h('span', { class: 'field-label req' }, t('admin.announce.body')), body),
        h('fieldset', { class: 'field class-teams' },
          h('legend', { class: 'field-label' }, t('admin.announce.to')),
          h('div', { class: 'class-team-boxes' }, teams.map((box) => h('label', { class: 'check', for: box.id }, box, subteamLabel(box.value)))),
          h('span', { class: 'field-hint' }, t('admin.announce.toHint'))),
        error),
      h('div', { class: 'dialog-actions' },
        h('button', { class: 'btn btn-quiet', type: 'button', onclick: () => dialog.close() }, t('common.cancel')),
        send));
    const dialog = h('dialog', { class: 'dialog dialog-scroll', 'aria-labelledby': 'announce-head' }, form);
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!body.value.trim()) return;
      await withBusy(send, async () => {
        try {
          saved = await api.post('/api/admin/announcements', {
            body: body.value.trim(),
            subteams: teams.filter((box) => box.checked).map((box) => box.value),
          });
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
    body.focus();
  });
}

export default {
  titleKey: 'admin.nav.messages',
  headingKey: 'admin.messages.heading',
  ledeKey: 'admin.messages.lede',

  async render(view, { signal, params, setActions }) {
    if (!can('mentor')) {
      view.replaceChildren(emptyLine(t('errors.mentors_only')));
      return undefined;
    }
    const selected = Number(params.person) || null;
    const showError = (err) => { if (!isAbort(err)) toast(errorText(err), 'error'); };
    let lastSeen = null; // the newest message shown, to redraw only when something changed

    const announcePane = h('section', { class: 'announce-pane' });
    const listPane = h('section', { class: 'convo-pane' });
    const threadPane = h('section', { class: 'thread-pane' });
    view.replaceChildren(h('div', { class: `messages-layout${selected ? ' has-thread' : ''}` },
      h('div', { class: 'convo-side' }, announcePane, listPane), threadPane));

    let announcements = [];
    let expanded = false;
    function paintAnnouncements() {
      announcePane.replaceChildren(
        sectionHead(t('admin.announce.heading'), h('span', { class: 'eyebrow' }, String(announcements.length))),
        announcementList(announcements, {
          expanded,
          onExpand: () => { expanded = true; paintAnnouncements(); },
          onDelete: async (a, button) => {
            const ok = await confirmDialog({
              title: t('admin.announce.deleteTitle'),
              message: t('admin.announce.deleteText'),
              confirmText: t('common.delete'),
              danger: true,
            });
            if (!ok) return;
            await withBusy(button, async () => {
              try {
                await api.del(`/api/admin/announcements/${a.id}`);
                await loadAnnouncements();
              } catch (err) { showError(err); }
            });
          },
        }));
    }
    async function loadAnnouncements() {
      announcements = await api.get('/api/admin/announcements', null, { signal });
      paintAnnouncements();
    }
    async function announce() {
      if (await writeAnnouncement()) {
        toast(t('admin.announce.sent'), 'success');
        await loadAnnouncements().catch(showError);
      }
    }

    const draft = h('textarea', { class: 'input compose-input', rows: 3, maxlength: MAX_LENGTH, required: true });
    const send = h('button', { class: 'btn btn-primary', type: 'submit' }, t('admin.messages.send'));
    const counter = h('span', { class: 'mono small muted' });
    const compose = h('form', { class: 'compose' }, draft,
      h('div', { class: 'compose-bar' }, h('span', { class: 'small muted' }, t('admin.messages.sendHint')), counter, send));
    draft.addEventListener('input', () => {
      counter.textContent = draft.value.length > MAX_LENGTH - 200 ? `${draft.value.length}/${MAX_LENGTH}` : '';
    });
    draft.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) compose.requestSubmit();
    });
    compose.addEventListener('submit', async (event) => {
      event.preventDefault();
      const body = draft.value.trim();
      if (!body || !selected) return;
      await withBusy(send, async () => {
        try {
          await api.post(`/api/admin/people/${selected}/messages`, { body });
          draft.value = '';
          counter.textContent = '';
          await load();
          draft.focus();
        } catch (err) { showError(err); }
      });
    });

    function renderThread(thread) {
      const person = thread.person;
      draft.placeholder = t('admin.messages.placeholder', { name: person.full_name });
      const list = h('ol', { class: 'bubbles' }, thread.messages.map((m) => bubble(m, person)));
      threadPane.replaceChildren(...[
        h('div', { class: 'thread-head' },
          h('a', { class: 'btn btn-sm btn-quiet thread-back', href: '#/messages' }, `← ${t('admin.messages.back')}`),
          h('span', { class: 'thread-break', 'aria-hidden': 'true' }),
          personPortrait(person, 44),
          h('div', { class: 'thread-who' },
            h('strong', {}, person.full_name),
            h('span', { class: 'mono small muted' }, person.member_id ?? '')),
          h('button', {
            class: 'btn btn-sm btn-quiet', type: 'button',
            onclick: async () => {
              try { openPersonEditor({ person: await api.get(`/api/admin/people/${person.id}`), onChange: load }); } catch (err) { showError(err); }
            },
          }, t('admin.messages.profile'))),
        !thread.has_phone && h('p', { class: 'notice notice-info' }, h('span', { class: 'sq' }), h('span', {}, t('admin.messages.noPhone', { name: person.full_name }))),
        thread.messages.length ? list : emptyLine(t('admin.messages.empty', { name: person.full_name })),
        compose,
      ].filter(Boolean)); // replaceChildren, unlike h(), would show `false` as text
      list.lastElementChild?.scrollIntoView({ block: 'nearest' });
    }

    async function load() {
      const [conversations, thread] = await Promise.all([
        api.get('/api/admin/messages', null, { signal }),
        selected ? api.get(`/api/admin/people/${selected}/messages`, null, { signal }) : Promise.resolve(null),
      ]);
      listPane.replaceChildren(sectionHead(t('admin.messages.conversations'), h('span', { class: 'eyebrow' }, String(conversations.length))),
        conversationList(conversations, selected));
      document.dispatchEvent(new CustomEvent('messages:read'));
      if (!thread) {
        threadPane.replaceChildren(emptyLine(t('admin.messages.pick')));
        return;
      }
      const newest = thread.messages.at(-1);
      const key = `${thread.messages.length}:${newest?.id}:${newest?.read_at}`;
      if (key === lastSeen) return; // nothing new: keep the scroll position and the draft
      lastSeen = key;
      const typing = document.activeElement === draft;
      renderThread(thread);
      if (typing) draft.focus();
    }

    setActions(h('button', { class: 'btn', type: 'button', onclick: announce }, t('admin.announce.write')), h('button', {
      class: 'btn btn-primary', type: 'button',
      onclick: async () => {
        const person = await pickPerson({
          title: t('admin.messages.writeTitle'),
          saveLabel: t('admin.messages.writeSave'),
          choiceText: (p) => t('admin.messages.writeChoice', { name: p.full_name }),
          query: { type: 'user' },
          onSave: (p) => p,
        });
        if (person) location.hash = `#/messages?person=${person.id}`;
      },
    }, t('admin.messages.write')));

    await Promise.all([load(), loadAnnouncements()]);
    if (selected) draft.focus();
    const timer = setInterval(() => {
      if (!document.hidden && !document.querySelector('dialog[open]')) load().catch(showError);
    }, REFRESH_MS);
    return () => clearInterval(timer);
  },
};
