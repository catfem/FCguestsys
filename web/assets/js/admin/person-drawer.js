// Slide-over editor for creating or editing a person, including their face samples.
import { api, buildForm } from '../api.js';
import { Camera } from '../camera.js';
import { icon } from '../icons.js';
import { $, $$, confirmDialog, formatDateTime, fromLocalInputValue, h, toLocalInputValue, toast, withBusy } from '../ui.js';
import { personAvatar, presence, typeBadge } from './widgets.js';

const PROFILE_FIELDS = ['full_name', 'member_id', 'job_title', 'department', 'description', 'host_name', 'visit_purpose'];

function input(name, label, { value = '', required = false, type = 'text', span = false, hint, textarea = false, max = 120 } = {}) {
  const control = textarea
    ? h('textarea', { class: 'textarea', name, maxlength: 1000 }, value ?? '')
    : h('input', { class: 'input', name, type, value: value ?? '', required, maxlength: type === 'text' ? max : undefined });
  return h('label', { class: `field${span ? ' span-2' : ''}` },
    h('span', { class: required ? 'req' : '' }, label, hint && h('span', { class: 'hint' }, ` ${hint}`)),
    control);
}

function selectField(name, label, options, value) {
  return h('label', { class: 'field' }, h('span', {}, label),
    h('select', { class: 'select', name }, options.map(([v, text]) => h('option', { value: v, selected: v === value }, text))));
}

/**
 * Open the drawer.
 * @param {object} opts
 * @param {object|null} opts.person  Person detail from the API, or null to create a new one.
 * @param {Function} opts.onChange  Called after anything is saved or deleted.
 */
export function openPersonDrawer({ person = null, onChange = () => {} } = {}) {
  const isNew = !person;
  let current = person;
  let changed = false;
  const pending = []; // { blob, url } — captures waiting to be saved with a new person
  const camera = new Camera(h('video', { autoplay: true, muted: true, playsinline: true }));

  /* ------------------------------------------------------------ layout */
  const form = h('form', { class: 'drawer-form', novalidate: true });
  const dialog = h('dialog', { class: 'drawer', 'aria-label': isNew ? 'Add person' : 'Edit person' }, form);

  const typeSwitch = h('div', { class: 'segmented', role: 'group', 'aria-label': 'Type' },
    ['user', 'guest'].map((type) => h('button', { type: 'button', dataset: { type } }, type === 'user' ? 'User' : 'Guest')));
  const guestSection = h('div', { class: 'form-grid' },
    input('host_name', 'Visiting (host)', { value: person?.host_name }),
    input('visit_purpose', 'Purpose of visit', { value: person?.visit_purpose, max: 255 }),
    h('label', { class: 'field span-2' }, h('span', {}, 'Pass valid until', h('span', { class: 'hint' }, ' — empty uses the default pass length for new guests')),
      h('input', { class: 'input', type: 'datetime-local', name: 'valid_until', value: toLocalInputValue(person?.valid_until) })),
  );

  const samplesGrid = h('div', { class: 'samples' });
  const fileInput = h('input', { type: 'file', accept: 'image/*', multiple: true, hidden: true });
  const captureBox = h('div', { class: 'capture-box', hidden: true }, camera.video,
    h('div', { class: 'sample-actions' },
      h('button', { class: 'btn btn-primary btn-sm', type: 'button', dataset: { act: 'snap' } }, icon('camera', 'icon-sm'), 'Capture'),
      h('button', { class: 'btn btn-sm', type: 'button', dataset: { act: 'burst' } }, 'Capture 5'),
      h('button', { class: 'btn btn-ghost btn-sm', type: 'button', dataset: { act: 'close-camera' } }, 'Close camera'),
    ));

  form.append(
    h('header', { class: 'drawer-header' },
      h('div', { class: 'drawer-avatar' }),
      h('div', { class: 'drawer-title' }, h('h2', {}, isNew ? 'Add person' : person.full_name),
        h('span', { class: 'muted mono' }, isNew ? 'Enroll a user or guest with face photos' : person.member_id ?? '')),
      h('button', { class: 'btn btn-ghost btn-icon', type: 'button', 'aria-label': 'Close', dataset: { act: 'close' } }, icon('x')),
    ),
    h('div', { class: 'drawer-body' },
      h('section', { class: 'section' },
        h('div', { class: 'section-title' }, h('h3', {}, 'Profile'), typeSwitch),
        h('div', { class: 'form-grid' },
          input('full_name', 'Full name', { value: person?.full_name, required: true, span: true }),
          input('member_id', 'ID / user number', { value: person?.member_id, hint: isNew ? '(auto if empty)' : '', max: 40 }),
          selectField('status', 'Status', [['active', 'Active'], ['pending', 'Pending approval'], ['disabled', 'Disabled']], person?.status ?? 'active'),
          input('job_title', 'Job position', { value: person?.job_title }),
          input('department', 'Department / company', { value: person?.department }),
          input('description', 'Description', { value: person?.description, textarea: true, span: true, hint: '— shown on the kiosk greeting' }),
        ),
      ),
      h('section', { class: 'section guest-only' }, h('div', { class: 'section-title' }, h('h3', {}, 'Guest pass')), guestSection),
      !isNew && h('section', { class: 'section' },
        h('div', { class: 'section-title' }, h('h3', {}, 'Presence'), presence(person.is_inside)),
        h('label', { class: 'switch' }, h('input', { type: 'checkbox', name: 'is_inside', checked: person.is_inside }), 'Currently inside the space'),
        h('p', { class: 'faint' }, `Last seen: ${formatDateTime(person.last_seen_at)} · Created: ${formatDateTime(person.created_at)}`),
      ),
      h('section', { class: 'section' },
        h('div', { class: 'section-title' }, h('h3', {}, 'Face samples'), h('span', { class: 'badge samples-count' })),
        h('p', { class: 'faint' }, 'Several clear photos from slightly different angles improve recognition.'),
        samplesGrid,
        h('div', { class: 'sample-actions' },
          h('button', { class: 'btn btn-sm', type: 'button', dataset: { act: 'open-camera' } }, icon('camera', 'icon-sm'), 'Use camera'),
          h('button', { class: 'btn btn-sm', type: 'button', dataset: { act: 'upload' } }, icon('upload', 'icon-sm'), 'Upload photos'),
          fileInput,
        ),
        captureBox,
      ),
    ),
    h('footer', { class: 'drawer-footer' },
      !isNew && h('button', { class: 'btn btn-soft-danger', type: 'button', dataset: { act: 'delete' } }, icon('trash', 'icon-sm'), 'Delete'),
      h('span', { class: 'spacer' }),
      h('button', { class: 'btn', type: 'button', dataset: { act: 'close' } }, 'Cancel'),
      h('button', { class: 'btn btn-primary', type: 'submit' }, isNew ? 'Create person' : 'Save changes'),
    ),
  );

  /* ------------------------------------------------------------- state */
  function setType(type) {
    form.dataset.type = type;
    $$('button', typeSwitch).forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.type === type)));
    $('.guest-only', form).hidden = type !== 'guest';
  }

  function renderHeader() {
    const name = current?.full_name ?? form.elements.full_name.value ?? '';
    $('.drawer-avatar', form).replaceChildren(current ? personAvatar(current, 48) : h('div', { class: 'avatar' }, icon('userPlus')));
    if (current) $('.drawer-header h2', form).replaceChildren(name, ' ', typeBadge(current.person_type));
  }

  function renderSamples() {
    const saved = (current?.samples ?? []).map((s) => h('figure', { class: 'sample' },
      h('img', { src: `/api/admin/samples/${s.id}/image`, alt: `Face sample ${s.id}`, loading: 'lazy' }),
      h('button', { type: 'button', title: 'Remove sample', 'aria-label': 'Remove sample', onclick: () => deleteSample(s) }, icon('x'))));
    const queued = pending.map((p) => h('figure', { class: 'sample pending' },
      h('img', { src: p.url, alt: 'New face photo' }),
      h('button', { type: 'button', title: 'Remove', 'aria-label': 'Remove photo', onclick: () => unqueue(p) }, icon('x'))));
    const all = [...saved, ...queued];
    samplesGrid.replaceChildren(...(all.length ? all : [h('div', { class: 'samples-empty' }, 'No face photos yet — use the camera or upload photos.')]));
    $('.samples-count', form).textContent = String(all.length);
  }

  async function refresh() {
    current = await api.get(`/api/admin/people/${current.id}`);
    changed = true;
    renderHeader();
    renderSamples();
  }

  /* ----------------------------------------------------------- samples */
  async function addImages(blobs) {
    if (!blobs.length) return;
    if (isNew) {
      blobs.forEach((blob) => pending.push({ blob, url: URL.createObjectURL(blob) }));
      renderSamples();
      return;
    }
    try {
      const added = await api.postForm(`/api/admin/people/${current.id}/samples`, buildForm({}, blobs));
      toast(`${added.length} face sample${added.length === 1 ? '' : 's'} added.`, 'success');
      await refresh();
    } catch (err) {
      toast(err.message, 'error', 6000);
    }
  }

  function unqueue(item) {
    pending.splice(pending.indexOf(item), 1);
    URL.revokeObjectURL(item.url);
    renderSamples();
  }

  async function deleteSample(sample) {
    if (current.samples.length === 1) {
      const ok = await confirmDialog({
        title: 'Remove the last face sample?',
        message: 'This person will no longer be recognized until new photos are added.',
        confirmText: 'Remove', danger: true,
      });
      if (!ok) return;
    }
    try {
      await api.del(`/api/admin/samples/${sample.id}`);
      await refresh();
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async function openCamera() {
    captureBox.hidden = false;
    try {
      await camera.start();
    } catch (err) {
      captureBox.hidden = true;
      toast(err.message, 'error', 6000);
    }
  }

  function closeCamera() {
    camera.stop();
    captureBox.hidden = true;
  }

  /* -------------------------------------------------------------- save */
  function collect() {
    const data = Object.fromEntries(new FormData(form));
    const type = form.dataset.type;
    const payload = { person_type: type, status: data.status };
    PROFILE_FIELDS.forEach((key) => { payload[key] = (data[key] ?? '').trim() || null; });
    payload.valid_until = type === 'guest' ? fromLocalInputValue(data.valid_until) : null;
    if (type !== 'guest') { payload.host_name = null; payload.visit_purpose = null; }
    if (!isNew) payload.is_inside = form.elements.is_inside.checked;
    return payload;
  }

  async function save(event) {
    event.preventDefault();
    const payload = collect();
    if (!payload.full_name) {
      toast('Full name is required.', 'error');
      form.elements.full_name.focus();
      return;
    }
    if (isNew && !pending.length) {
      toast('Add at least one face photo.', 'error');
      return;
    }
    const submit = $('button[type="submit"]', form);
    await withBusy(submit, async () => {
      try {
        if (isNew) {
          const fields = Object.fromEntries(Object.entries(payload).filter(([, v]) => v !== null));
          const created = await api.postForm('/api/admin/people', buildForm(fields, pending.map((p) => p.blob)));
          toast(`${created.full_name} was enrolled with ${created.sample_count} face sample(s).`, 'success');
        } else {
          await api.patch(`/api/admin/people/${current.id}`, payload);
          toast('Changes saved.', 'success');
        }
        changed = true;
        dialog.close();
      } catch (err) {
        toast(err.message, 'error', 6000);
      }
    });
  }

  async function remove() {
    const ok = await confirmDialog({
      title: `Delete ${current.full_name}?`,
      message: 'Their profile and face samples will be permanently removed. Access history is kept.',
      confirmText: 'Delete', danger: true,
    });
    if (!ok) return;
    try {
      await api.del(`/api/admin/people/${current.id}`);
      toast(`${current.full_name} was deleted.`, 'success');
      changed = true;
      dialog.close();
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  /* ------------------------------------------------------------ wiring */
  const actions = {
    close: () => dialog.close(),
    delete: remove,
    upload: () => fileInput.click(),
    'open-camera': openCamera,
    'close-camera': closeCamera,
    snap: async () => {
      const frame = await camera.capture({ maxWidth: 960, quality: 0.92 });
      if (frame) addImages([frame.blob]);
    },
    burst: async (btn) => withBusy(btn, async () => addImages(await camera.captureSeries(5, { interval: 400 }))),
  };
  form.addEventListener('click', (event) => {
    const btn = event.target.closest('[data-act]');
    if (btn) actions[btn.dataset.act]?.(btn);
    const typeBtn = event.target.closest('[data-type]');
    if (typeBtn) setType(typeBtn.dataset.type);
  });
  form.addEventListener('submit', save);
  fileInput.addEventListener('change', () => {
    addImages([...fileInput.files]);
    fileInput.value = '';
  });
  dialog.addEventListener('close', () => {
    camera.stop();
    pending.forEach((p) => URL.revokeObjectURL(p.url));
    dialog.remove();
    if (changed) onChange();
  });

  setType(person?.person_type ?? 'user');
  renderHeader();
  renderSamples();
  document.body.append(dialog);
  dialog.showModal();
  form.elements.full_name.focus();
}
