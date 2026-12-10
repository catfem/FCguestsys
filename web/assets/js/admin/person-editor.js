// Side panel for adding or editing a person, including their face photos.
//
// Robustness rules:
//  * closing with unsaved edits or queued photos asks first (Cancel, ×, Escape, backdrop);
//  * edits send only the fields that changed, so two admins don't overwrite each other's work;
//  * photos for an existing person upload one at a time, so one bad photo doesn't sink the batch.
import { api, buildForm } from '../lib/api.js';
import { Camera } from '../lib/camera.js';
import { $, $$, h } from '../lib/dom.js';
import { formatStamp, fromLocalInputValue, toLocalInputValue } from '../lib/format.js';
import { errorText, t } from '../lib/i18n.js';
import { confirmDialog, icon, toast, withBusy } from '../lib/ui.js';
import { can } from './auth.js';
import { studentPhones } from './phone-link.js';
import { studentLogin } from './student-login.js';
import { captureUrl, confirmLookAlike, sampleUrl, statusTag, teamNumber, typeTag } from './shared.js';

const TEXT_FIELDS = ['full_name', 'member_id', 'job_title', 'department', 'description', 'host_name', 'visit_purpose'];
const ROLES = {
  user: ['student', 'mentor'],
  guest: ['visiting_team', 'sponsor', 'parent', 'alumni', 'visitor'],
};
const SUBTEAMS = ['marketing', 'engineering', 'programming'];

function field(name, label, { value = '', required = false, hint, wide = false, max = 120, mono = false, placeholder, textarea = false, type = 'text' } = {}) {
  const control = textarea
    ? h('textarea', { class: 'textarea', name, maxlength: 1000, placeholder }, value ?? '')
    : h('input', { class: `input${mono ? ' mono' : ''}`, name, type, value: value ?? '', required, maxlength: max, placeholder });
  return h('label', { class: `field${wide ? ' span-2' : ''}`, dataset: { field: name } },
    h('span', { class: `field-label${required ? ' req' : ''}` }, label),
    control,
    hint && h('span', { class: 'field-hint' }, hint));
}

function section(number, title, ...content) {
  return h('section', { class: 'fieldset' },
    h('div', { class: 'fieldset-head' }, h('p', { class: 'eyebrow' }, h('span', { class: 'mono' }, number), title)),
    ...content);
}

/**
 * @param {{person?: object|null, capture?: object|null, onChange?: () => void}} options
 *   person: full detail from GET /api/admin/people/{id}, or null to add someone new.
 *   capture: an unregistered face from GET /api/admin/captures, to register with its saved
 *            photos instead of new ones.
 */
export function openPersonEditor({ person = null, capture = null, onChange = () => {} } = {}) {
  const isNew = !person;
  let current = person;
  let changed = false; // something was saved; refresh the list on close
  const queued = []; // new-person photos: { blob, url }
  let learnedOpen = false; // the kiosk's learned photos are shown
  const camera = new Camera(h('video', { autoplay: true, muted: true, playsinline: true }), {
    onLost: (err) => { closeCamera(); toast(t(`camera.errors.${err.code ?? 'unknown'}`), 'error'); },
  });

  /* ------------------------------------------------------------- markup */
  const typeTabs = h('div', { class: 'tabs', role: 'group', 'aria-label': t('admin.editor.type') },
    h('button', { type: 'button', dataset: { type: 'user' } }, t('admin.type.user')),
    h('button', { type: 'button', dataset: { type: 'guest' } }, t('admin.type.guest')));

  const statusSelect = h('select', { class: 'select', name: 'status' },
    [['active', 'statusActive'], ['pending', 'statusPending'], ['disabled', 'statusDisabled']]
      .map(([v, key]) => h('option', { value: v, selected: (person?.status ?? 'active') === v }, t(`admin.editor.${key}`))));

  const roleSelect = h('select', { class: 'select', name: 'role' });
  const fillRoles = (type, wanted) => {
    const roles = ROLES[type];
    const selected = roles.includes(wanted) ? wanted : roles[type === 'guest' ? roles.length - 1 : 0];
    roleSelect.replaceChildren(...roles.map((role) => h('option', { value: role, selected: role === selected }, t(`team.roles.${role}`))));
  };

  const subteamSelect = h('select', { class: 'select', name: 'subteam' },
    h('option', { value: '' }, t('team.noSubteam')),
    SUBTEAMS.map((key) => h('option', { value: key, selected: person?.subteam === key }, t(`team.subteams.${key}`))));

  const validUntil = h('input', { class: 'input mono', type: 'datetime-local', name: 'valid_until', value: toLocalInputValue(person?.valid_until) });
  const setPass = (date) => { validUntil.value = toLocalInputValue(date); validUntil.dispatchEvent(new Event('input', { bubbles: true })); };
  const endOfToday = () => { const d = new Date(); d.setHours(18, 0, 0, 0); return d; };

  const photosGrid = h('div', { class: 'photos' });
  const fileInput = h('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp', multiple: true, hidden: true });
  const cameraBox = h('div', { class: 'camera-box', hidden: true }, camera.video,
    h('div', { class: 'photo-actions' },
      h('button', { class: 'btn btn-sm btn-primary', type: 'button', dataset: { act: 'snap' } }, t('admin.editor.takePhoto')),
      h('button', { class: 'btn btn-sm', type: 'button', dataset: { act: 'burst' } }, t('admin.editor.takeFive')),
      h('button', { class: 'btn btn-sm btn-quiet', type: 'button', dataset: { act: 'close-camera' } }, t('admin.editor.closeCamera'))));

  const form = h('form', { class: 'drawer-form', novalidate: true },
    h('header', { class: 'drawer-head' },
      h('div', { class: 'drawer-portrait' }),
      h('div', {},
        h('p', { class: 'eyebrow drawer-kicker' }),
        h('h2', { class: 'drawer-title' })),
      h('button', { class: 'btn btn-icon', type: 'button', 'aria-label': t('admin.editor.close'), dataset: { act: 'close' } }, icon('x'))),
    h('div', { class: 'drawer-body' },
      section('01', t('admin.editor.profile'),
        typeTabs,
        h('div', { class: 'grid-2' },
          field('full_name', t('admin.editor.fullName'), { value: person?.full_name, required: true, wide: true, placeholder: t('admin.editor.phName') }),
          field('member_id', t('admin.editor.idNumber'), { value: person?.member_id, mono: true, max: 40, placeholder: `${teamNumber()}-S12`, hint: isNew ? t('admin.editor.idHint', { team: teamNumber() }) : null }),
          h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('admin.editor.status')), statusSelect),
          h('label', { class: 'field', dataset: { field: 'role' } }, h('span', { class: 'field-label' }, t('admin.editor.role')), roleSelect),
          h('label', { class: 'field', dataset: { field: 'subteam' } }, h('span', { class: 'field-label' }, t('admin.editor.subteam')), subteamSelect),
          field('job_title', t('admin.editor.jobTitle'), { value: person?.job_title, placeholder: t('admin.editor.phJobTitle') }),
          field('department', t('admin.editor.department'), { value: person?.department }),
          !isNew && field('card_id', t('admin.editor.cardId'), {
            value: person.card_id, mono: true, max: 32, placeholder: 'amy-lin', hint: t('admin.editor.cardIdHint'),
          }),
          field('description', t('admin.editor.note'), { value: person?.description, wide: true, textarea: true }))),
      h('div', { class: 'guest-only' }, section('01b', t('admin.editor.guestPass'),
        h('div', { class: 'grid-2' },
          field('host_name', t('admin.editor.visiting'), { value: person?.host_name, placeholder: t('admin.editor.phHost') }),
          field('visit_purpose', t('admin.editor.purpose'), { value: person?.visit_purpose, max: 255, placeholder: t('admin.editor.phPurpose') }),
          h('label', { class: 'field span-2' },
            h('span', { class: 'field-label' }, t('admin.editor.validUntil')),
            validUntil,
            h('span', { class: 'field-hint' }, t(isNew ? 'admin.editor.validHintNew' : 'admin.editor.validHint'))),
          h('div', { class: 'photo-actions span-2' },
            h('button', { class: 'btn btn-sm btn-quiet', type: 'button', onclick: () => setPass(endOfToday()) }, t('admin.editor.untilSix')),
            h('button', { class: 'btn btn-sm btn-quiet', type: 'button', onclick: () => setPass(new Date(Date.now() + 86400000)) }, t('admin.editor.plusDay')),
            h('button', { class: 'btn btn-sm btn-quiet', type: 'button', onclick: () => setPass(new Date(Date.now() + 7 * 86400000)) }, t('admin.editor.plusWeek')))))),
      !isNew && section('02', t('admin.editor.presence'),
        h('label', { class: 'toggle' }, h('input', { type: 'checkbox', name: 'is_inside', checked: person.is_inside }), t('admin.editor.insideToggle')),
        h('p', { class: 'small muted' }, t('admin.editor.seenAdded', { last: formatStamp(person.last_seen_at), added: formatStamp(person.created_at) }))),
      section(isNew ? '02' : '03', t('admin.editor.photos'),
        h('p', { class: 'small muted' }, t(capture ? 'admin.editor.capturePhotosHelp' : 'admin.editor.photosHelp')),
        photosGrid,
        h('div', { class: 'photo-actions', hidden: Boolean(capture), dataset: { requires: 'admin' } },
          h('button', { class: 'btn btn-sm', type: 'button', dataset: { act: 'open-camera' } }, icon('camera'), t('admin.editor.useCamera')),
          h('button', { class: 'btn btn-sm', type: 'button', dataset: { act: 'upload' } }, icon('upload'), t('admin.editor.upload')),
          fileInput),
        cameraBox),
      !isNew && person.person_type === 'user' && person.role === 'student'
        && section('04', t('admin.phones.section'), studentPhones(person)),
      !isNew && person.person_type === 'user' && person.role === 'student' && can('admin')
        && section('05', t('admin.studentLogin.section'), studentLogin(person))),
    h('footer', { class: 'drawer-foot' },
      !isNew && h('button', { class: 'btn btn-danger', type: 'button', dataset: { act: 'delete', requires: 'admin' } }, t('common.delete')),
      !can('admin') && h('p', { class: 'small muted' }, t('admin.editor.adminOnly')),
      h('span', { class: 'spacer' }),
      h('button', { class: 'btn btn-quiet', type: 'button', dataset: { act: 'close' } }, t(can('admin') ? 'common.cancel' : 'admin.editor.close')),
      h('button', { class: 'btn btn-primary', type: 'submit', dataset: { requires: 'admin' } }, t(isNew ? 'admin.editor.create' : 'admin.editor.save'))));

  const dialog = h('dialog', {
    class: 'drawer',
    'aria-label': isNew ? t('admin.editor.addTitle') : t('admin.editor.editLabel', { name: person.full_name }),
  }, form);

  // Only admins change people: everyone else sees the profile without being able to edit it.
  if (!can('admin')) {
    $$('input, select, textarea', $('.drawer-body', form)).forEach((el) => { el.disabled = true; });
    $$('button', typeTabs).forEach((b) => { b.disabled = true; });
    $$('.guest-only .photo-actions', form).forEach((row) => { row.hidden = true; });
  }

  /* ------------------------------------------------------------- render */
  function setType(type) {
    const guest = type === 'guest';
    form.dataset.type = type;
    $$('button', typeTabs).forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.type === type)));
    $('.guest-only', form).hidden = !guest;
    $('[data-field="subteam"]', form).hidden = guest;
    fillRoles(type, roleSelect.value || person?.role);
    $('[data-field="department"] .field-label', form).textContent = t(guest ? 'admin.editor.company' : 'admin.editor.department');
    $('[data-field="department"] input', form).placeholder = t(guest ? 'admin.editor.phCompany' : 'admin.editor.phDepartment');
    $('[data-field="job_title"]', form).hidden = guest;
    const card = $('[data-field="card_id"]', form);
    if (card) card.hidden = guest;
    $('[data-field="description"] textarea', form).placeholder = t(guest ? 'admin.editor.phGuestNote' : 'admin.editor.phNote');
  }

  function renderHead() {
    $('.drawer-kicker', form).replaceChildren(...(current
      ? [typeTag(current.person_type), ' ', statusTag(current), ' ', h('span', { class: 'mono' }, current.member_id ?? '')]
      : [t(capture ? 'admin.captures.registerKicker' : 'admin.editor.newProfile', { n: capture?.id })]));
    $('.drawer-title', form).textContent = current?.full_name ?? t('admin.editor.addTitle');
    const portraitSlot = $('.drawer-portrait', form);
    portraitSlot.replaceChildren();
    const firstSample = current?.samples?.[0];
    if (firstSample) {
      portraitSlot.append(h('div', { class: 'portrait', style: { '--size': '64px' } }, h('img', { src: sampleUrl(firstSample.id), alt: '' })));
    }
  }

  function renderPhotos() {
    if (capture) {
      photosGrid.replaceChildren(h('figure', { class: 'photo' },
        h('div', { class: 'photo-frame' }, h('img', { src: captureUrl(capture.id), alt: t('admin.captures.photoAlt', { n: capture.id }) })),
        h('figcaption', {}, h('span', {}, t('admin.captures.savedPhotos', { count: capture.sample_count })))));
      return;
    }
    // Photos the kiosk learned from its own camera (see app/services/learning.py) are marked and
    // kept apart, newest first, folded away: there can be a hundred of them. Images in a closed
    // <details> are not loaded.
    const figure = (s, n) => {
      const learned = s.source === 'kiosk';
      const when = learned ? t('admin.editor.learnedTitle', { when: formatStamp(s.created_at) }) : null;
      return h('figure', { class: learned ? 'photo learned' : 'photo', title: when },
        h('div', { class: 'photo-frame' },
          h('img', { src: sampleUrl(s.id), alt: learned ? when : t('admin.editor.photoAlt', { n }), loading: 'lazy' }),
          learned && h('span', { class: 'tag tag-ink photo-tag' }, t('admin.editor.learnedTag'))),
        h('figcaption', {},
          h('span', {}, `#${n} · ${Math.round(s.detection_score * 100)}%`),
          h('button', { class: 'photo-remove', type: 'button', dataset: { requires: 'admin' }, onclick: () => deleteSample(s) }, t('admin.editor.remove'))));
    };
    const samples = current?.samples ?? [];
    const learned = samples.filter((s) => s.source === 'kiosk').reverse();
    const saved = samples.filter((s) => s.source !== 'kiosk').map((s, i) => figure(s, i + 1));
    if (learned.length) {
      saved.push(h('details', {
        class: 'photos-learned',
        open: learnedOpen,
        ontoggle: (event) => { learnedOpen = event.target.open; },
      },
      h('summary', {}, t('admin.editor.learnedSummary', { count: learned.length })),
      h('p', { class: 'photos-note' }, t('admin.editor.learnedNote')),
      h('div', { class: 'photos' }, learned.map((s, i) => figure(s, learned.length - i)))));
    }
    const pending = queued.map((q, i) => h('figure', { class: 'photo pending' },
      h('div', { class: 'photo-frame' }, h('img', { src: q.url, alt: t('admin.editor.newPhotoAlt', { n: i + 1 }) })),
      h('figcaption', {},
        h('span', {}, t('admin.editor.notSaved')),
        h('button', { class: 'photo-remove', type: 'button', onclick: () => unqueue(q) }, t('admin.editor.remove')))));
    const all = [...saved, ...pending];
    photosGrid.replaceChildren(...(all.length ? all : [h('p', { class: 'photos-empty' },
      t(isNew ? 'admin.editor.emptyNew' : 'admin.editor.emptyExisting'))]));
  }

  /* ------------------------------------------------------------- photos */
  async function addPhotos(blobs) {
    if (!blobs.length) return;
    if (isNew) {
      blobs.forEach((blob) => queued.push({ blob, url: URL.createObjectURL(blob) }));
      renderPhotos();
      return;
    }
    let added = 0;
    const problems = [];
    const lookAlikes = []; // [blob, error]: refused as looking like someone else on file
    const post = async (blob, anyway) => {
      const form = buildForm(anyway ? { anyway: 'true' } : {}, [blob]);
      added += (await api.postForm(`/api/admin/people/${current.id}/samples`, form)).length;
    };
    for (const blob of blobs) {
      try {
        await post(blob, false);
      } catch (err) {
        if (err.code === 'face_registered') lookAlikes.push([blob, err]);
        else problems.push(errorText(err));
      }
    }
    if (lookAlikes.length && await confirmLookAlike(lookAlikes[0][1].params.name, current.full_name)) {
      for (const [blob] of lookAlikes) {
        try {
          await post(blob, true);
        } catch (err) {
          problems.push(errorText(err));
        }
      }
    } else {
      problems.push(...lookAlikes.map(([, err]) => errorText(err)));
    }
    if (added) {
      changed = true;
      await refresh();
    }
    if (problems.length) {
      const reasons = [...new Set(problems)].join(' ');
      toast(t('admin.editor.photosPartly', { added, skipped: problems.length, reasons }), added ? 'info' : 'error', 8000);
    } else {
      toast(t('admin.editor.photosAdded', { count: added }), 'success');
    }
  }

  function unqueue(item) {
    queued.splice(queued.indexOf(item), 1);
    URL.revokeObjectURL(item.url);
    renderPhotos();
  }

  async function deleteSample(sample) {
    const last = current.samples.length === 1;
    const ok = await confirmDialog({
      title: t(last ? 'admin.editor.removeOnlyTitle' : 'admin.editor.removeTitle'),
      message: last ? t('admin.editor.removeOnlyText', { name: current.full_name }) : t('admin.editor.removeText'),
      confirmText: t('admin.editor.removeConfirm'),
      danger: true,
    });
    if (!ok) return;
    try {
      await api.del(`/api/admin/samples/${sample.id}`);
      changed = true;
      await refresh();
    } catch (err) {
      toast(errorText(err), 'error');
    }
  }

  async function refresh() {
    current = await api.get(`/api/admin/people/${current.id}`);
    renderHead();
    renderPhotos();
  }

  async function openCamera() {
    cameraBox.hidden = false;
    try {
      await camera.start();
      cameraBox.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    } catch (err) {
      cameraBox.hidden = true;
      toast(t(`camera.errors.${err.code ?? 'unknown'}`), 'error', 7000);
    }
  }

  function closeCamera() {
    camera.stop();
    cameraBox.hidden = true;
  }

  /* --------------------------------------------------------------- save */
  function readForm() {
    const data = Object.fromEntries(new FormData(form));
    const type = form.dataset.type;
    const values = { person_type: type, status: data.status, role: data.role };
    for (const key of TEXT_FIELDS) values[key] = (data[key] ?? '').trim() || null;
    values.subteam = type === 'user' ? data.subteam || null : null;
    values.valid_until = type === 'guest' ? fromLocalInputValue(data.valid_until) : null;
    if (type !== 'guest') { values.host_name = null; values.visit_purpose = null; }
    else values.job_title = null;
    if (!isNew) {
      values.is_inside = form.elements.is_inside.checked;
      values.card_id = type === 'user' ? (data.card_id ?? '').trim().toLowerCase() || null : null;
    }
    return values;
  }

  setType(person?.person_type ?? 'user');
  const initial = JSON.stringify(readForm());
  const isDirty = () => queued.length > 0 || JSON.stringify(readForm()) !== initial;

  function changedFields(values) {
    const before = JSON.parse(initial);
    const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null); // arrays compare by value
    return Object.fromEntries(Object.entries(values).filter(([key, value]) => !same(before[key], value)));
  }

  async function save(event) {
    event.preventDefault();
    const values = readForm();
    const nameInput = form.elements.full_name;
    nameInput.setAttribute('aria-invalid', String(!values.full_name));
    if (!values.full_name) {
      toast(t('admin.editor.needName'), 'error');
      nameInput.focus();
      return;
    }
    const cardInput = form.elements.card_id;
    const cardOk = !values.card_id || /^[a-z0-9-]{2,32}$/.test(values.card_id);
    cardInput?.setAttribute('aria-invalid', String(!cardOk));
    if (!cardOk) {
      toast(t('admin.editor.cardIdInvalid'), 'error');
      cardInput.focus();
      return;
    }
    if (isNew && !capture && !queued.length) {
      toast(t('admin.editor.needPhoto'), 'error');
      return;
    }
    await withBusy($('button[type="submit"]', form), async () => {
      try {
        if (isNew) {
          const fields = Object.fromEntries(Object.entries(values).filter(([, v]) => v !== null));
          const created = capture
            ? await api.postForm(`/api/admin/captures/${capture.id}/register`, buildForm(fields, []))
            : await api.postForm('/api/admin/people', buildForm(fields, queued.map((q) => q.blob)));
          const skipped = capture ? 0 : queued.length - created.sample_count;
          toast(t('admin.editor.created', { name: created.full_name, count: created.sample_count, skipped }), 'success', 6000);
        } else {
          const patch = changedFields(values);
          if (Object.keys(patch).length) {
            await api.patch(`/api/admin/people/${current.id}`, patch);
            toast(t('admin.editor.saved', { name: values.full_name }), 'success');
          }
        }
        changed = true;
        finish();
      } catch (err) {
        toast(errorText(err), 'error', 7000);
      }
    });
  }

  async function remove() {
    const ok = await confirmDialog({
      title: t('admin.people.deleteTitle', { name: current.full_name }),
      message: t('admin.people.deleteMessage', { count: current.samples.length }),
      confirmText: t('common.delete'),
      danger: true,
    });
    if (!ok) return;
    try {
      await api.del(`/api/admin/people/${current.id}`);
      toast(t('admin.people.deleted', { name: current.full_name }), 'success');
      changed = true;
      finish();
    } catch (err) {
      toast(errorText(err), 'error');
    }
  }

  /* -------------------------------------------------------------- close */
  let closing = false;
  async function requestClose() {
    if (closing) return;
    if (isDirty()) {
      closing = true;
      const discard = await confirmDialog({
        title: t('admin.editor.discardTitle'),
        message: queued.length ? t('admin.editor.discardPhotos', { count: queued.length }) : t('admin.editor.discardEdits'),
        confirmText: t('admin.editor.discard'),
        danger: true,
      });
      closing = false;
      if (!discard) return;
    }
    finish();
  }

  function finish() {
    camera.stop();
    queued.forEach((q) => URL.revokeObjectURL(q.url));
    dialog.close();
  }

  /* ------------------------------------------------------------- wiring */
  const actions = {
    close: requestClose,
    delete: remove,
    upload: () => fileInput.click(),
    'open-camera': openCamera,
    'close-camera': closeCamera,
    snap: async () => {
      const frame = await camera.capture({ maxWidth: 960, quality: 0.92 });
      if (frame) await addPhotos([frame.blob]);
    },
    burst: (button) => withBusy(button, async () => addPhotos(await camera.captureSeries(5, { interval: 400 }))),
  };
  form.addEventListener('click', (event) => {
    const button = event.target.closest('[data-act]');
    if (button) actions[button.dataset.act]?.(button);
    const tab = event.target.closest('[data-type]');
    if (tab && typeTabs.contains(tab)) setType(tab.dataset.type);
  });
  form.addEventListener('submit', save);
  form.addEventListener('input', (event) => {
    if (event.target.name === 'full_name' && event.target.value.trim()) event.target.removeAttribute('aria-invalid');
  });
  fileInput.addEventListener('change', () => {
    const files = [...fileInput.files];
    fileInput.value = '';
    addPhotos(files);
  });
  dialog.addEventListener('cancel', (event) => { event.preventDefault(); requestClose(); }); // Escape
  dialog.addEventListener('click', (event) => { if (event.target === dialog) requestClose(); }); // backdrop
  dialog.addEventListener('close', () => {
    dialog.remove();
    if (changed) onChange();
  });

  renderHead();
  renderPhotos();
  document.body.append(dialog);
  dialog.showModal();
  form.elements.full_name.focus();
}
