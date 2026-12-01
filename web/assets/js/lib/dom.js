// DOM helpers. Text passed as a child is always inserted as text, never parsed as HTML.

export const $ = (selector, root = document) => root.querySelector(selector);
export const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

/**
 * Create an element.
 *   h('button', { class: 'btn', onclick: save }, 'Save')
 * Attribute rules: `on*` functions become listeners, `dataset` is merged, booleans toggle the
 * attribute, `false`/`null`/`undefined` are skipped. Falsy children are skipped.
 */
export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs ?? {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith('on') && typeof value === 'function') {
      el.addEventListener(key.slice(2), value);
    } else if (key === 'class') {
      el.className = value;
    } else if (key === 'dataset') {
      Object.assign(el.dataset, value);
    } else if (key === 'style') {
      for (const [prop, v] of Object.entries(value)) el.style.setProperty(prop, v);
    } else if (value === true) {
      el.setAttribute(key, '');
      if (key in el) el[key] = true;
    } else if (key === 'value' && 'value' in el) {
      el.value = value;
      el.setAttribute('value', value);
    } else {
      el.setAttribute(key, value);
    }
  }
  append(el, children);
  return el;
}

function append(el, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false || child === '') continue;
    el.append(child instanceof Node ? child : String(child));
  }
}

/** Clone the first element of a <template> by id. */
export function fromTemplate(id) {
  const template = document.getElementById(id);
  if (!template) throw new Error(`Missing <template id="${id}">`);
  return template.content.firstElementChild.cloneNode(true);
}

/** Fill `[data-field]` elements with text (missing or empty values hide the element's row). */
export function fill(root, values) {
  for (const [name, value] of Object.entries(values)) {
    const el = root.querySelector(`[data-field="${name}"]`);
    if (!el) continue;
    el.textContent = value ?? '';
    const row = el.closest('[data-row]') ?? el;
    row.hidden = value === null || value === undefined || value === '';
  }
}
