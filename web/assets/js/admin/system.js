// System: how recognition is configured, and database maintenance.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { errorText, t } from '../lib/i18n.js';
import { confirmDialog, toast, withBusy } from '../lib/ui.js';
import { sectionHead } from './shared.js';

const facts = (rows) => h('dl', { class: 'facts-list' },
  rows.map(([label, env, value]) => h('div', {},
    h('dt', {}, label, env && h('code', {}, env)),
    h('dd', {}, String(value)))));

function action({ title, text, button, run, confirm, danger = false, done }) {
  const btn = h('button', { class: `btn btn-sm ${danger ? 'btn-danger' : ''}`, type: 'button' }, button);
  btn.addEventListener('click', async () => {
    if (confirm && !(await confirmDialog({ ...confirm, danger }))) return;
    await withBusy(btn, async () => {
      try {
        await done(await run());
      } catch (err) {
        toast(errorText(err), 'error');
      }
    });
  });
  return h('li', {}, h('div', {}, h('strong', {}, title), h('span', {}, text)), btn);
}

// Language names are written in their own language, whatever the interface language is.
const LANGUAGE_NAMES = { en: 'English', 'zh-Hant': '繁體中文' };

export default {
  titleKey: 'admin.system.title',
  ledeKey: 'admin.system.lede',

  async render(view, { signal }) {
    const [info, config] = await Promise.all([
      api.get('/api/admin/system', null, { signal }),
      api.get('/api/kiosk/config', null, { signal }),
    ]);
    const language = config.default_language;
    const languageLabel = language === 'auto' ? t('admin.system.languageAuto') : LANGUAGE_NAMES[language] ?? language;

    const paint = async () => {
      const latest = await api.get('/api/admin/system', null, { signal });
      Object.assign(info, latest);
      render();
    };

    const render = () => view.replaceChildren(
      h('div', { class: 'columns' },
        h('section', {},
          sectionHead(t('admin.system.recognition'), h('span', { class: 'eyebrow' }, info.engine)),
          facts([
            [t('admin.system.samples'), null, info.indexed_samples],
            [t('admin.system.people'), null, info.indexed_people],
            [t('admin.system.threshold'), 'FC_MATCH_THRESHOLD', info.match_threshold.toFixed(2)],
            [t('admin.system.detector'), 'FC_DETECTION_SCORE_THRESHOLD', info.detection_score_threshold.toFixed(2)],
            [t('admin.system.minFace'), 'FC_MIN_FACE_SIZE', t('admin.system.pxWide', { px: info.min_face_size })],
          ])),
        h('section', {},
          sectionHead(t('admin.system.rules'), h('span', { class: 'eyebrow' }, t('admin.system.version', { version: info.version }))),
          facts([
            [t('admin.system.cooldown'), 'FC_SCAN_COOLDOWN_SECONDS', t('admin.system.seconds', { s: info.scan_cooldown_seconds })],
            [t('admin.system.passLength'), 'FC_GUEST_PASS_HOURS', t('admin.system.hours', { h: info.guest_pass_hours })],
            [t('admin.system.approval'), 'FC_REQUIRE_USER_APPROVAL', t(info.require_user_approval ? 'common.yes' : 'common.no')],
            [t('admin.system.language'), 'FC_DEFAULT_LANGUAGE', languageLabel],
            [t('admin.system.password'), 'FC_ADMIN_PASSWORD', t(info.default_admin_password ? 'admin.system.passwordDefault' : 'admin.system.passwordCustom')],
          ]))),
      h('section', {},
        sectionHead(t('admin.system.maintenance')),
        h('ul', { class: 'actions-list' },
          action({
            title: t('admin.system.purgeTitle'),
            text: t('admin.system.purgeText'),
            button: t('admin.system.purgeButton'),
            danger: true,
            confirm: {
              title: t('admin.system.purgeConfirmTitle'),
              message: t('admin.system.purgeConfirmText'),
              confirmText: t('admin.system.purgeConfirm'),
            },
            run: () => api.post('/api/admin/maintenance/purge-expired-guests'),
            done: async (result) => {
              toast(t('admin.system.purged', { count: result.count ?? 0 }), 'success');
              await paint();
            },
          }),
          action({
            title: t('admin.system.reloadTitle'),
            text: t('admin.system.reloadText'),
            button: t('admin.system.reloadButton'),
            run: () => api.post('/api/admin/maintenance/reload-index'),
            done: async (result) => {
              toast(t('admin.system.reloaded', { count: result.count ?? 0 }), 'success');
              await paint();
            },
          }),
        )),
    );
    render();
  },
};
