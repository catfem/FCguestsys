// "This is…": an unregistered face is someone already registered whom the kiosk did not
// recognise (a new angle, poor light). Its saved photos become more samples of theirs, so the
// kiosk knows them from that angle next time, and its visits move to them in the log.
import { api } from '../lib/api.js';
import { h } from '../lib/dom.js';
import { t } from '../lib/i18n.js';
import { toast } from '../lib/ui.js';
import { pickPerson } from './person-picker.js';
import { captureUrl, confirmLookAlike } from './shared.js';

/**
 * Pick who `face` (from GET /api/admin/captures) is, then add its photos to them. The face's
 * `suggestion`, if any, is chosen to begin with. Resolves with the person, or null.
 */
export async function assignFace(face) {
  const person = await pickPerson({
    title: t('admin.captures.assignTitle', { n: face.id }),
    intro: h('div', { class: 'assign-head' },
      h('div', { class: 'face-photo' }, h('img', { src: captureUrl(face.id), alt: t('admin.captures.photoAlt', { n: face.id }) })),
      h('p', { class: 'muted' }, t('admin.captures.assignText'))),
    saveLabel: t('admin.captures.assignSave'),
    choiceText: (p) => t('admin.captures.assignChoice', { name: p.full_name, count: face.sample_count }),
    suggestion: face.suggestion ? { id: face.suggestion.person_id, note: t('admin.captures.looksLike') } : null,
    onSave: async (p) => {
      const url = `/api/admin/captures/${face.id}/assign`;
      try {
        return await api.post(url, { person_id: p.id });
      } catch (err) {
        if (err.code !== 'face_registered' || !(await confirmLookAlike(err.params.name, p.full_name))) throw err;
        return api.post(url, { person_id: p.id, anyway: true });
      }
    },
  });
  if (person) toast(t('admin.captures.assigned', { name: person.full_name, count: face.sample_count }), 'success');
  return person;
}
