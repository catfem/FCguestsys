// Side panel for adding or editing a person, including their face photos.
//
// Robustness rules:
//  * closing with unsaved edits or queued photos asks first (Cancel, ×, Escape, backdrop);
//  * edits send only the fields that changed, so two admins don't overwrite each other's work;
//  * photos for an existing person upload one at a time, so one bad photo doesn't sink the batch.
import { api, buildForm } from '../lib/api.js';
import { Camera } from '../lib/camera.js';
import { $, $$, h } from '../lib/dom.js';
import { formatStamp, fromLocalInputValue, plural, toLocalInputValue } from '../lib/format.js';
import { confirmDialog, icon, toast, withBusy } from '../lib/ui.js';
import { sampleUrl, statusTag, typeTag } from './shared.js';

const TEXT_FIELDS = ['full_name', 'member_id', 'job_title', 'department', 'description', 'host_name', 'visit_purpose'];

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
 * @param {{person?: object|null, onChange?: () => void}} options
 *   person: full detail from GET /api/admin/people/{id}, or null to add someone new.
 */
export function openPersonEditor({ person = null, onChange = () => {} } = {}) {
  const isNew = !person;
  let current = person;
  let changed = false; // something was saved; refresh the list on close
  const queued = []; // new-person photos: { blob, url }
  const camera = new Camera(h('video', { autoplay: true, muted: true, playsinline: true }), {
    onLost: (err) => { closeCamera(); toast(err.message, 'error'); },
  });

  /* ------------------------------------------------------------- markup */
  const typeTabs = h('div', { class: 'tabs', role: 'group', 'aria-label': 'Type' },
    h('button', { type: 'button', dataset: { type: 'user' } }, 'User'),
    h('button', { type: 'button', dataset: { type: 'guest' } }, 'Guest'));

  const statusSelect = h('select', { class: 'select', name: 'status' },
    [['active', 'Active — can sign in'], ['pending', 'Pending — awaiting approval'], ['disabled', 'Disabled — refused at the door']]
      .map(([v, text]) => h('option', { value: v, selected: (person?.status ?? 'active') === v }, text)));

  const validUntil = h('input', { class: 'input mono', type: 'datetime-local', name: 'valid_until', value: toLocalInputValue(person?.valid_until) });
  const setPass = (date) => { validUntil.value = toLocalInputValue(date); validUntil.dispatchEvent(new Event('input', { bubbles: true })); };
  const endOfToday = () => { const d = new Date(); d.setHours(18, 0, 0, 0); return d; };

  const photosGrid = h('div', { class: 'photos' });
  const fileInput = h('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp', multiple: true, hidden: true });
  const cameraBox = h('div', { class: 'camera-box', hidden: true }, camera.video,
    h('div', { class: 'photo-actions' },
      h('button', { class: 'btn btn-sm btn-primary', type: 'button', dataset: { act: 'snap' } }, 'Take photo'),
      h('button', { class: 'btn btn-sm', type: 'button', dataset: { act: 'burst' } }, 'Take 5 photos'),
      h('button', { class: 'btn btn-sm btn-quiet', type: 'button', dataset: { act: 'close-camera' } }, 'Close camera')));

  const form = h('form', { class: 'drawer-form', novalidate: true },
    h('header', { class: 'drawer-head' },
      h('div', { class: 'drawer-portrait' }),
      h('div', {},
        h('p', { class: 'eyebrow drawer-kicker' }),
        h('h2', { class: 'drawer-title' })),
      h('button', { class: 'btn btn-icon', type: 'button', 'aria-label': 'Close', dataset: { act: 'close' } }, icon('x'))),
    h('div', { class: 'drawer-body' },
      section('01', 'Profile',
        typeTabs,
        h('div', { class: 'grid-2' },
          field('full_name', 'Full name', { value: person?.full_name, required: true, wide: true, placeholder: 'Priya Raman' }),
          field('member_id', 'ID number', { value: person?.member_id, mono: true, max: 40, placeholder: 'EMP-2041', hint: isNew ? 'Leave empty to assign U-00000 / G-00000 automatically.' : null }),
          h('label', { class: 'field' }, h('span', { class: 'field-label' }, 'Status'), statusSelect),
          field('job_title', 'Job position', { value: person?.job_title, placeholder: 'Facilities Manager' }),
          field('department', 'Department', { value: person?.department, placeholder: 'Operations' }),
          field('description', 'Note shown at the kiosk', { value: person?.description, wide: true, textarea: true, placeholder: 'First aider for Level 1.' }))),
      h('div', { class: 'guest-only' }, section('01b', 'Guest pass',
        h('div', { class: 'grid-2' },
          field('host_name', 'Visiting', { value: person?.host_name, placeholder: 'Daniel Okafor' }),
          field('visit_purpose', 'Reason for the visit', { value: person?.visit_purpose, max: 255, placeholder: 'Quarterly supplier review' }),
          h('label', { class: 'field span-2' },
            h('span', { class: 'field-label' }, 'Pass valid until'),
            validUntil,
            h('span', { class: 'field-hint' }, isNew ? 'Empty gives the default pass length from now.' : 'Empty means the pass never expires.')),
          h('div', { class: 'photo-actions span-2' },
            h('button', { class: 'btn btn-sm btn-quiet', type: 'button', onclick: () => setPass(endOfToday()) }, 'Until 18:00 today'),
            h('button', { class: 'btn btn-sm btn-quiet', type: 'button', onclick: () => setPass(new Date(Date.now() + 86400000)) }, '24 hours from now'),
            h('button', { class: 'btn btn-sm btn-quiet', type: 'button', onclick: () => setPass(new Date(Date.now() + 7 * 86400000)) }, '7 days from now'))))),
      !isNew && section('02', 'Presence',
        h('label', { class: 'toggle' }, h('input', { type: 'checkbox', name: 'is_inside', checked: person.is_inside }), 'Inside the building'),
        h('p', { class: 'small muted' }, `Last seen ${formatStamp(person.last_seen_at)}. Added ${formatStamp(person.created_at)}.`)),
      section(isNew ? '02' : '03', 'Face photos',
        h('p', { class: 'small muted' }, 'Three to five photos in the light at the door work best: straight on, then turned slightly left and right.'),
        photosGrid,
        h('div', { class: 'photo-actions' },
          h('button', { class: 'btn btn-sm', type: 'button', dataset: { act: 'open-camera' } }, icon('camera'), 'Use this camera'),
          h('button', { class: 'btn btn-sm', type: 'button', dataset: { act: 'upload' } }, icon('upload'), 'Upload photos'),
          fileInput),
        cameraBox)),
    h('footer', { class: 'drawer-foot' },
      !isNew && h('button', { class: 'btn btn-danger', type: 'button', dataset: { act: 'delete' } }, 'Delete'),
      h('span', { class: 'spacer' }),
      h('button', { class: 'btn btn-quiet', type: 'button', dataset: { act: 'close' } }, 'Cancel'),
      h('button', { class: 'btn btn-primary', type: 'submit' }, isNew ? 'Add person' : 'Save changes')));

  const dialog = h('dialog', { class: 'drawer', 'aria-label': isNew ? 'Add a person' : `Edit ${person.full_name}` }, form);

  /* ------------------------------------------------------------- render */
  function setType(type) {
    form.dataset.type = type;
    $$('button', typeTabs).forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.type === type)));
    $('.guest-only', form).hidden = type !== 'guest';
    $('[data-field="department"] .field-label', form).textContent = type === 'guest' ? 'Company' : 'Department';
    $('[data-field="department"] input', form).placeholder = type === 'guest' ? 'Northwind Logistics' : 'Operations';
    $('[data-field="job_title"]', form).hidden = type === 'guest';
    $('[data-field="description"] textarea', form).placeholder = type === 'guest'
      ? 'Meeting in room 3.12 at 10:00. Collect a parking permit at reception.'
      : 'First aider for Level 1.';
  }

  function renderHead() {
    const name = current?.full_name;
    $('.drawer-kicker', form).replaceChildren(...(current
      ? [typeTag(current.person_type), ' ', statusTag(current), ' ', h('span', { class: 'mono' }, current.member_id ?? '')]
      : ['New profile']));
    $('.drawer-title', form).textContent = name ?? 'Add a person';
    const portraitSlot = $('.drawer-portrait', form);
    portraitSlot.replaceChildren();
    const firstSample = current?.samples?.[0];
    if (firstSample) {
      portraitSlot.append(h('div', { class: 'portrait', style: { '--size': '64px' } }, h('img', { src: sampleUrl(firstSample.id), alt: '' })));
    }
  }

  function renderPhotos() {
    const saved = (current?.samples ?? []).map((s, i) => h('figure', { class: 'photo' },
      h('div', { class: 'photo-frame' }, h('img', { src: sampleUrl(s.id), alt: `Face photo ${i + 1}`, loading: 'lazy' })),
      h('figcaption', {},
        h('span', {}, `#${i + 1} · ${Math.round(s.detection_score * 100)}%`),
        h('button', { class: 'photo-remove', type: 'button', onclick: () => deleteSample(s) }, 'Remove'))));
    const pending = queued.map((q, i) => h('figure', { class: 'photo pending' },
      h('div', { class: 'photo-frame' }, h('img', { src: q.url, alt: `New photo ${i + 1}` })),
      h('figcaption', {},
        h('span', {}, 'Not saved'),
        h('button', { class: 'photo-remove', type: 'button', onclick: () => unqueue(q) }, 'Remove'))));
    const all = [...saved, ...pending];
    photosGrid.replaceChildren(...(all.length ? all : [h('p', { class: 'photos-empty' },
      isNew ? 'No photos yet. Add at least one before saving.' : 'No photos — this person cannot be recognized until you add one.')]));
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
    for (const blob of blobs) {
      try {
        const result = await api.postForm(`/api/admin/people/${current.id}/samples`, buildForm({}, [blob]));
        added += result.length;
      } catch (err) {
        problems.push(err.message);
      }
    }
    if (added) {
      changed = true;
      await refresh();
    }
    if (problems.length) {
      toast(`${plural(added, 'photo')} added, ${problems.length} skipped: ${[...new Set(problems)].join(' ')}`, added ? 'info' : 'error', 8000);
    } else {
      toast(`${plural(added, 'photo')} added.`, 'success');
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
      title: last ? 'Remove the only photo?' : 'Remove this photo?',
      message: last
        ? `${current.full_name} will not be recognized at the kiosk until you add another photo.`
        : 'The other photos stay. You can add new ones at any time.',
      confirmText: 'Remove photo',
      danger: true,
    });
    if (!ok) return;
    try {
      await api.del(`/api/admin/samples/${sample.id}`);
      changed = true;
      await refresh();
    } catch (err) {
      toast(err.message, 'error');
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
      toast(err.message, 'error', 7000);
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
    const values = { person_type: type, status: data.status };
    for (const key of TEXT_FIELDS) values[key] = (data[key] ?? '').trim() || null;
    values.valid_until = type === 'guest' ? fromLocalInputValue(data.valid_until) : null;
    if (type !== 'guest') { values.host_name = null; values.visit_purpose = null; }
    else values.job_title = null;
    if (!isNew) values.is_inside = form.elements.is_inside.checked;
    return values;
  }

  const initial = JSON.stringify(readFormSafely());
  function readFormSafely() {
    setType(person?.person_type ?? 'user');
    return readForm();
  }
  const isDirty = () => queued.length > 0 || JSON.stringify(readForm()) !== initial;

  function changedFields(values) {
    const before = JSON.parse(initial);
    return Object.fromEntries(Object.entries(values).filter(([key, value]) => before[key] !== value));
  }

  async function save(event) {
    event.preventDefault();
    const values = readForm();
    const nameInput = form.elements.full_name;
    nameInput.setAttribute('aria-invalid', String(!values.full_name));
    if (!values.full_name) {
      toast('Enter a full name.', 'error');
      nameInput.focus();
      return;
    }
    if (isNew && !queued.length) {
      toast('Add at least one face photo so the camera can recognize them.', 'error');
      return;
    }
    await withBusy($('button[type="submit"]', form), async () => {
      try {
        if (isNew) {
          const fields = Object.fromEntries(Object.entries(values).filter(([, v]) => v !== null));
          const created = await api.postForm('/api/admin/people', buildForm(fields, queued.map((q) => q.blob)));
          const skipped = queued.length - created.sample_count;
          toast(`${created.full_name} added with ${plural(created.sample_count, 'photo')}${skipped ? ` (${skipped} without a clear face were skipped)` : ''}.`, 'success', 6000);
        } else {
          const patch = changedFields(values);
          if (Object.keys(patch).length) {
            await api.patch(`/api/admin/people/${current.id}`, patch);
            toast(`Saved changes to ${values.full_name}.`, 'success');
          }
        }
        changed = true;
        finish();
      } catch (err) {
        toast(err.message, 'error', 7000);
      }
    });
  }

  async function remove() {
    const ok = await confirmDialog({
      title: `Delete ${current.full_name}?`,
      message: `Removes their profile and ${plural(current.samples.length, 'face photo')}. Their past entries stay in the access log.`,
      confirmText: 'Delete',
      danger: true,
    });
    if (!ok) return;
    try {
      await api.del(`/api/admin/people/${current.id}`);
      toast(`${current.full_name} was deleted.`, 'success');
      changed = true;
      finish();
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  /* -------------------------------------------------------------- close */
  let closing = false;
  async function requestClose() {
    if (closing) return;
    if (isDirty()) {
      closing = true;
      const discard = await confirmDialog({
        title: 'Discard your changes?',
        message: queued.length ? `${plural(queued.length, 'photo')} and any edits will be lost.` : 'Your edits to this profile will be lost.',
        confirmText: 'Discard',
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
