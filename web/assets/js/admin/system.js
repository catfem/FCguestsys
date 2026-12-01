// System: how recognition is configured, and database maintenance.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { confirmDialog, toast, withBusy } from '../lib/ui.js';
import { sectionHead } from './shared.js';

const facts = (rows) => h('dl', { class: 'facts-list' },
  rows.map(([label, env, value]) => h('div', {},
    h('dt', {}, label, env && h('code', {}, env)),
    h('dd', {}, String(value)))));

function action({ title, text, button, run, confirm, danger = false, onDone }) {
  const btn = h('button', { class: `btn btn-sm ${danger ? 'btn-danger' : ''}`, type: 'button' }, button);
  btn.addEventListener('click', async () => {
    if (confirm && !(await confirmDialog({ ...confirm, danger }))) return;
    await withBusy(btn, async () => {
      try {
        const result = await run();
        toast(result.message, 'success');
        await onDone?.();
      } catch (err) {
        toast(err.message, 'error');
      }
    });
  });
  return h('li', {}, h('div', {}, h('strong', {}, title), h('span', {}, text)), btn);
}

export default {
  title: 'System',
  heading: 'System',
  lede: 'Settings are read from FC_* environment variables when the server starts. Change them there and restart.',

  async render(view, { signal }) {
    const paint = async () => {
      const info = await api.get('/api/admin/system', null, { signal });
      view.replaceChildren(
        h('div', { class: 'columns' },
          h('section', {},
            sectionHead('Recognition', h('span', { class: 'eyebrow' }, info.engine)),
            facts([
              ['Face photos in memory', null, info.indexed_samples],
              ['People they belong to', null, info.indexed_people],
              ['Match threshold (cosine)', 'FC_MATCH_THRESHOLD', info.match_threshold.toFixed(2)],
              ['Detector confidence', 'FC_DETECTION_SCORE_THRESHOLD', info.detection_score_threshold.toFixed(2)],
              ['Smallest face accepted', 'FC_MIN_FACE_SIZE', `${info.min_face_size} px wide`],
            ])),
          h('section', {},
            sectionHead('Access rules', h('span', { class: 'eyebrow' }, `Version ${info.version}`)),
            facts([
              ['Repeat scans ignored for', 'FC_SCAN_COOLDOWN_SECONDS', `${info.scan_cooldown_seconds} s`],
              ['Guest pass length', 'FC_GUEST_PASS_HOURS', `${info.guest_pass_hours} h`],
              ['New users need approval', 'FC_REQUIRE_USER_APPROVAL', info.require_user_approval ? 'Yes' : 'No'],
              ['Admin password', 'FC_ADMIN_PASSWORD', info.default_admin_password ? 'Default — change it' : 'Custom'],
            ]))),
        h('section', {},
          sectionHead('Maintenance'),
          h('ul', { class: 'actions-list' },
            action({
              title: 'Delete expired guests',
              text: 'Removes guests whose pass has ended, with their face photos. Their scans stay in the log.',
              button: 'Delete expired guests',
              danger: true,
              confirm: { title: 'Delete expired guests?', message: 'Guests whose pass has ended are removed permanently.', confirmText: 'Delete' },
              run: () => api.post('/api/admin/maintenance/purge-expired-guests'),
              onDone: paint,
            }),
            action({
              title: 'Reload face photos',
              text: 'Rebuilds the in-memory index from the database. Use it after restoring a backup.',
              button: 'Reload',
              run: () => api.post('/api/admin/maintenance/reload-index'),
              onDone: paint,
            }),
          )),
      );
    };
    await paint();
  },
};
