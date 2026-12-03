// Points: a leaderboard for turning up, how points are earned, and points mentors award by hand.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { formatDate, formatStamp } from '../lib/format.js';
import { errorText, t } from '../lib/i18n.js';
import { confirmDialog, icon, toast, withBusy } from '../lib/ui.js';
import { emptyLine, filterTabs, personPortrait, sectionHead, subteamLabel } from './shared.js';

const PERIODS = [['season', 'admin.points.periods.season'], ['month', 'admin.points.periods.month'], ['week', 'admin.points.periods.week']];
const signed = (n) => (n > 0 ? `+${n}` : String(n));

function leaderboard(report) {
  if (!report.items.length) return emptyLine(t('admin.points.empty'));
  const best = Math.max(1, ...report.items.map((r) => r.total));
  return h('div', { class: 'table-wrap' }, h('table', { class: 'table points-table' },
    h('thead', {}, h('tr', {},
      h('th', { class: 'r' }, t('admin.points.colRank')),
      h('th', {}, t('admin.points.colMember')),
      h('th', { class: 'r hide-sm' }, t('admin.points.colDays')),
      h('th', { class: 'r hide-sm' }, t('admin.points.colHours')),
      h('th', { class: 'hide-md' }, t('admin.points.colBreakdown')),
      h('th', {}, t('admin.points.colTotal')))),
    h('tbody', {}, report.items.map((r) => h('tr', { class: r.rank <= 3 ? `is-top is-rank-${r.rank}` : null },
      h('td', { class: 'r' }, h('span', { class: 'rank' }, String(r.rank))),
      h('td', {}, h('div', { class: 'person-cell' }, personPortrait(r, 36),
        h('div', {}, h('strong', {}, r.full_name), h('span', { class: 'mono' }, [r.member_id, subteamLabel(r.subteam)].filter(Boolean).join(' · '))))),
      h('td', { class: 'r mono hide-sm' }, String(r.days)),
      h('td', { class: 'r mono hide-sm' }, String(r.hours)),
      h('td', { class: 'hide-md' }, h('div', { class: 'breakdown mono small' },
        h('span', {}, t('admin.points.attendance', { n: signed(r.attendance) })),
        r.team_days !== 0 && h('span', {}, t('admin.points.teamDays', { n: signed(r.team_days) })),
        r.penalties !== 0 && h('span', { class: 'tone-danger' }, t('admin.points.penalties', { n: signed(r.penalties) })),
        r.adjustments !== 0 && h('span', { class: r.adjustments < 0 ? 'tone-danger' : 'tone-accent' }, t('admin.points.adjustments', { n: signed(r.adjustments) })))),
      h('td', { class: 'total-cell' },
        h('div', { class: 'bar' },
          h('div', { class: 'bar-track', 'aria-hidden': 'true' }, h('div', { class: 'bar-fill', style: { width: `${Math.max(0, Math.round((r.total / best) * 100))}%` } })),
          h('span', { class: 'points-total' }, String(r.total)))))))));
}

function rulesCard(rules) {
  return h('section', { class: 'rules' },
    sectionHead(t('admin.points.rulesTitle')),
    h('ol', { class: 'rules-list' },
      h('li', {}, h('span', { class: 'rule-value' }, signed(rules.day)), t('admin.points.ruleDay', { minutes: rules.min_minutes })),
      h('li', {}, h('span', { class: 'rule-value' }, signed(rules.hour)), t('admin.points.ruleHour')),
      h('li', {}, h('span', { class: 'rule-value' }, signed(rules.team_day)), h('span', {}, t('admin.points.ruleTeamDay'), ' ', h('a', { class: 'link-action', href: '#/calendar' }, t('admin.nav.calendar')))),
      h('li', {}, h('span', { class: 'rule-value tone-danger' }, signed(rules.no_sign_out)), t('admin.points.ruleNoSignOut')),
      h('li', {}, h('span', { class: 'rule-value' }, '±'), t('admin.points.ruleManual'))));
}

function adjustmentsList(report, onRemove) {
  return h('section', {},
    sectionHead(t('admin.points.recent'), h('span', { class: 'eyebrow' }, String(report.adjustments.length))),
    report.adjustments.length
      ? h('ul', { class: 'adjustments' }, report.adjustments.map((a) => h('li', {},
        h('span', { class: `points-chip${a.points < 0 ? ' is-negative' : ''}` }, signed(a.points)),
        h('div', { class: 'who' },
          h('strong', {}, a.person_name),
          h('span', {}, a.reason),
          h('span', { class: 'mono small muted' }, [formatStamp(a.created_at), a.awarded_by && t('admin.points.by', { name: a.awarded_by })].filter(Boolean).join(' · '))),
        h('button', { class: 'btn btn-icon btn-sm', dataset: { requires: 'mentor' }, type: 'button', 'aria-label': t('admin.points.removeAdjustment'), onclick: (e) => onRemove(a, e.currentTarget) }, icon('x')))))
      : emptyLine(t('admin.points.noAdjustments')));
}

/** Dialog to award (or with a minus, deduct) points. Resolves true when saved. */
function awardDialog(members) {
  return new Promise((resolve) => {
    const select = h('select', { class: 'select', name: 'person_id', required: true },
      h('option', { value: '' }, t('admin.points.chooseMember')),
      [...members].sort((a, b) => a.full_name.localeCompare(b.full_name)).map((m) => h('option', { value: m.id }, m.full_name)));
    const points = h('input', { class: 'input mono', name: 'points', type: 'number', min: -500, max: 500, step: 1, value: 10, required: true });
    const reason = h('input', { class: 'input', name: 'reason', maxlength: 160, required: true, placeholder: t('admin.points.reasonPlaceholder') });
    const quick = h('div', { class: 'choice-row' }, [5, 10, 20, -5].map((n) => h('button', {
      type: 'button', onclick: () => { points.value = n; },
    }, signed(n))));
    const error = h('p', { class: 'form-error', role: 'alert', hidden: true });
    const save = h('button', { class: 'btn btn-primary', type: 'submit' }, t('admin.points.save'));
    let saved = false;

    const dialog = h('dialog', { class: 'dialog dialog-form', 'aria-labelledby': 'award-title' },
      h('form', {
        onsubmit: async (event) => {
          event.preventDefault();
          const value = Number(points.value);
          if (!select.value || !reason.value.trim() || !Number.isInteger(value) || value === 0) {
            error.textContent = t('admin.points.formIncomplete');
            error.hidden = false;
            return;
          }
          await withBusy(save, async () => {
            try {
              const row = await api.post('/api/admin/points/adjustments', { person_id: Number(select.value), points: value, reason: reason.value.trim() });
              toast(t('admin.points.awarded', { points: signed(row.points), name: row.person_name }), 'success');
              saved = true;
              dialog.close();
            } catch (err) {
              error.textContent = errorText(err);
              error.hidden = false;
            }
          });
        },
      },
      h('div', { class: 'dialog-body' },
        h('h3', { id: 'award-title' }, t('admin.points.dialogTitle')),
        h('label', { class: 'field' }, h('span', { class: 'field-label req' }, t('admin.points.member')), select),
        h('label', { class: 'field' }, h('span', { class: 'field-label req' }, t('admin.points.points')), points,
          h('span', { class: 'field-hint' }, t('admin.points.pointsHint'))),
        quick,
        h('label', { class: 'field' }, h('span', { class: 'field-label req' }, t('admin.points.reason')), reason),
        error),
      h('div', { class: 'dialog-actions' },
        h('button', { class: 'btn btn-quiet', type: 'button', onclick: () => dialog.close() }, t('common.cancel')),
        save)));
    dialog.addEventListener('close', () => { dialog.remove(); resolve(saved); });
    document.body.append(dialog);
    dialog.showModal();
    select.focus();
  });
}

export default {
  titleKey: 'admin.nav.points',
  headingKey: 'admin.points.heading',

  async render(view, { signal, params, setParams, setActions, setLede }) {
    const state = { period: PERIODS.some(([key]) => key === params.period) ? params.period : 'season', report: null };
    const tabs = filterTabs('admin.points.periodLabel', PERIODS, state.period, (value) => {
      state.period = value;
      setParams({ period: value === 'season' ? '' : value });
      load().catch((err) => toast(errorText(err), 'error'));
    });
    const main = h('div', {});
    const side = h('div', { class: 'stack' });
    view.replaceChildren(h('div', { class: 'toolbar' }, tabs.el), h('div', { class: 'points-layout' }, main, side));

    const remove = async (adjustment, button) => {
      const ok = await confirmDialog({
        title: t('admin.points.removeTitle'),
        message: t('admin.points.removeText', { points: signed(adjustment.points), name: adjustment.person_name, reason: adjustment.reason }),
        confirmText: t('admin.points.removeAdjustment'),
        danger: true,
      });
      if (!ok) return;
      await withBusy(button, async () => {
        try {
          await api.del(`/api/admin/points/adjustments/${adjustment.id}`);
          toast(t('admin.points.removed'), 'success');
          await load();
        } catch (err) { toast(errorText(err), 'error'); }
      });
    };

    async function load() {
      state.report = await api.get('/api/admin/points', { period: state.period }, { signal });
      tabs.render(state.period);
      setLede(t('admin.points.lede', { since: formatDate(state.report.since) }));
      main.replaceChildren(leaderboard(state.report));
      side.replaceChildren(rulesCard(state.report.rules), adjustmentsList(state.report, remove));
    }

    setActions(h('button', {
      class: 'btn btn-primary',
      dataset: { requires: 'mentor' },
      type: 'button',
      onclick: async () => {
        const members = state.report?.items ?? [];
        if (await awardDialog(members)) await load();
      },
    }, t('admin.points.award')));

    await load();
  },
};
