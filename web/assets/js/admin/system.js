// System: recognition engine details, policy, and database maintenance.
import { api } from '../api.js';
import { icon } from '../icons.js';
import { confirmDialog, h, toast, withBusy } from '../ui.js';
import { card, loading } from './widgets.js';

function kv(rows) {
  return h('dl', { class: 'kv' }, rows.flatMap(([k, v]) => [h('dt', {}, k), h('dd', {}, String(v))]));
}

function action(title, text, buttonLabel, run, { danger = false, confirm } = {}) {
  const button = h('button', { class: `btn btn-sm ${danger ? 'btn-soft-danger' : ''}`, type: 'button' }, buttonLabel);
  button.addEventListener('click', async () => {
    if (confirm && !(await confirmDialog({ ...confirm, danger }))) return;
    await withBusy(button, async () => {
      try {
        toast((await run()).message, 'success');
      } catch (err) {
        toast(err.message, 'error');
      }
    });
  });
  return h('div', { class: 'action-row' }, h('div', {}, h('strong', {}, title), h('span', {}, text)), button);
}

export default {
  title: 'System',
  subtitle: 'Recognition engine, policy and maintenance',

  async render(view) {
    view.append(loading());
    const info = await api.get('/api/admin/system');
    const yesNo = (v) => (v ? 'Yes' : 'No');

    view.replaceChildren(
      h('div', { class: 'info-grid' },
        card('Recognition engine', kv([
          ['Engine', info.engine],
          ['Indexed face samples', info.indexed_samples],
          ['Indexed people', info.indexed_people],
          ['Match threshold (cosine)', info.match_threshold.toFixed(2)],
          ['Detection confidence', info.detection_score_threshold.toFixed(2)],
          ['Minimum face size', `${info.min_face_size}px`],
        ]), h('span', { class: 'badge badge-success badge-dot' }, 'Running')),
        card('Access policy', kv([
          ['Re-scan cooldown', `${info.scan_cooldown_seconds}s`],
          ['Guest pass length', `${info.guest_pass_hours}h`],
          ['Users need approval', yesNo(info.require_user_approval)],
          ['Version', info.version],
        ])),
      ),
      card('Maintenance', h('div', {},
        action('Purge expired guests', 'Delete guests whose pass has expired, including their face samples.', 'Purge',
          () => api.post('/api/admin/maintenance/purge-expired-guests'),
          { danger: true, confirm: { title: 'Purge expired guests?', message: 'Expired guest profiles will be permanently deleted.', confirmText: 'Purge' } }),
        action('Rebuild face index', 'Reload all face samples from the database into the in-memory matcher.', 'Rebuild',
          () => api.post('/api/admin/maintenance/reload-index')),
        action('Clear access log', 'Permanently delete every access event.', 'Clear',
          () => api.del('/api/admin/events'),
          { danger: true, confirm: { title: 'Clear the access log?', message: 'All access events will be permanently deleted.', confirmText: 'Clear log' } }),
      )),
      h('p', { class: 'note faint' }, icon('info', 'icon-sm'),
        'Thresholds and policy are configured with FC_* environment variables (see README) and apply on restart.'),
    );
  },
};
