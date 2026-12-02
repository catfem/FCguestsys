// Interface language: message lookup, language choice and translation of static HTML.
//
// Choosing the language, first match wins:
//   1. ?lang=zh-Hant (or zh-TW, zh-HK, en) in the URL — pins a kiosk, not remembered
//   2. the visitor's own choice from the language switch (localStorage)
//   3. the server default, FC_DEFAULT_LANGUAGE (unless "auto")
//   4. the browser's preferred languages
//   5. English
//
// Static HTML uses data-i18n="key" (text), data-i18n-placeholder / -title / -aria-label.
import en from '../i18n/en.js';
import zhHant from '../i18n/zh-Hant.js';

const CATALOGS = { en, 'zh-Hant': zhHant };
export const LANGUAGES = Object.keys(CATALOGS);
const STORAGE_KEY = 'fc.lang';

let current = 'en';
let explicit = false; // chosen by URL or by the visitor, so the server default must not override it
const listeners = new Set();

/* --------------------------------------------------------------- lookup */

function lookup(catalog, key) {
  let node = catalog;
  for (const part of key.split('.')) {
    if (node === null || typeof node !== 'object' || !(part in node)) return undefined;
    node = node[part];
  }
  return node;
}

const fill = (template, vars) =>
  template.replace(/\{(\w+)\}/g, (match, name) => (name in vars ? String(vars[name]) : match));

export const has = (key) => lookup(CATALOGS[current], key) !== undefined || lookup(en, key) !== undefined;

/** Translate `key`, filling `{placeholders}` from `vars`. Falls back to English, then the key. */
export function t(key, vars = {}) {
  const message = lookup(CATALOGS[current], key) ?? lookup(en, key);
  if (message === undefined) {
    console.warn(`Missing translation: ${key}`);
    return key;
  }
  return typeof message === 'function' ? message(vars) : fill(String(message), vars);
}

/**
 * Like t(), but variables may be DOM nodes, which are inserted as-is (for emphasis or links
 * inside a sentence whose word order differs between languages). Returns an array for append().
 */
export function tNodes(key, vars = {}) {
  const message = lookup(CATALOGS[current], key) ?? lookup(en, key) ?? key;
  const text = typeof message === 'function' ? message(vars) : String(message);
  return text.split(/(\{\w+\})/).filter(Boolean).map((part) => {
    const name = /^\{(\w+)\}$/.exec(part)?.[1];
    if (!name || !(name in vars)) return part;
    return vars[name] instanceof Node ? vars[name] : String(vars[name]);
  });
}

/** A human message for an API or camera error, in the current language. */
export function errorText(err) {
  if (err?.code && has(`errors.${err.code}`)) return t(`errors.${err.code}`, err.params ?? {});
  return err?.message ?? String(err);
}

/* ------------------------------------------------------------- choosing */

/** Map browser/URL language tags to a supported language, or null. */
export function normalize(tag) {
  if (!tag) return null;
  const lower = String(tag).toLowerCase().replace('_', '-');
  if (lower === 'zh-hant' || /^zh-(hant|tw|hk|mo)\b/.test(lower)) return 'zh-Hant';
  if (lower.startsWith('en')) return 'en';
  return null; // includes zh-CN / zh-Hans: not supported, fall through to the next source
}

function readStored() {
  try { return normalize(localStorage.getItem(STORAGE_KEY)); } catch { return null; }
}

function writeStored(lang) {
  try { localStorage.setItem(STORAGE_KEY, lang); } catch { /* storage blocked: choice lasts this page only */ }
}

const fromBrowser = () => (navigator.languages ?? [navigator.language]).map(normalize).find(Boolean) ?? null;

export const getLanguage = () => current;

/** BCP 47 locale for Intl formatters. English keeps the browser's English region if it has one. */
export function intlLocale() {
  if (current === 'zh-Hant') return 'zh-Hant-TW';
  return (navigator.languages ?? []).find((l) => l.toLowerCase().startsWith('en')) ?? 'en-GB';
}

/** Pick the starting language before anything renders. Call once at boot. */
export function initLanguage() {
  const fromUrl = normalize(new URLSearchParams(location.search).get('lang'));
  const stored = readStored();
  explicit = Boolean(fromUrl || stored);
  apply(fromUrl ?? stored ?? fromBrowser() ?? 'en', { notify: false });
  return current;
}

/** Apply FC_DEFAULT_LANGUAGE once the server config arrives, unless the visitor already chose. */
export function applyServerDefault(serverDefault) {
  const lang = normalize(serverDefault);
  if (!explicit && lang && lang !== current) apply(lang);
}

/** Switch language because the visitor asked to. Remembered in this browser. */
export function setLanguage(lang) {
  const chosen = normalize(lang) ?? 'en';
  explicit = true;
  writeStored(chosen);
  if (chosen !== current) apply(chosen);
}

export function onLanguageChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

function apply(lang, { notify = true } = {}) {
  current = CATALOGS[lang] ? lang : 'en';
  document.documentElement.lang = t('meta.htmlLang');
  translateDom(document);
  if (notify) listeners.forEach((fn) => fn(current));
}

/* ------------------------------------------------------------------ DOM */

const ATTRIBUTES = [
  ['i18nPlaceholder', 'placeholder'],
  ['i18nTitle', 'title'],
  ['i18nAriaLabel', 'aria-label'],
];

/** Translate every [data-i18n*] element under `root`, including inside <template>s. */
export function translateDom(root = document) {
  const scopes = [root, ...[...root.querySelectorAll('template')].map((tpl) => tpl.content)];
  for (const scope of scopes) {
    if (scope instanceof Element && scope.dataset.i18n) scope.textContent = t(scope.dataset.i18n);
    scope.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = t(el.dataset.i18n); });
    for (const [dataKey, attribute] of ATTRIBUTES) {
      const selector = `[data-${dataKey.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`)}]`;
      scope.querySelectorAll(selector).forEach((el) => el.setAttribute(attribute, t(el.dataset[dataKey])));
    }
  }
}

/** A small "EN | 繁中" switch. Re-renders its pressed state on every change. */
export function languageSwitch(className = '') {
  const group = document.createElement('div');
  group.className = `lang-switch ${className}`.trim();
  group.setAttribute('role', 'group');
  const render = () => {
    group.setAttribute('aria-label', t('common.language'));
    group.replaceChildren(...LANGUAGES.map((lang) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.lang = CATALOGS[lang].meta.htmlLang;
      button.textContent = CATALOGS[lang].meta.short;
      button.title = CATALOGS[lang].meta.name;
      button.setAttribute('aria-pressed', String(lang === current));
      button.addEventListener('click', () => setLanguage(lang));
      return button;
    }));
  };
  render();
  onLanguageChange(render);
  return group;
}
