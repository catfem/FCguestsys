// Admin entry point: session handling, hash router and page chrome.
//
// Routes look like  #/people?view=guests&q=jensen . Each page gets an AbortSignal that is
// cancelled when the user navigates away, so slow responses can never paint over a newer page.
// Switching language re-renders the current page in place.
import { api, isAbort } from '../lib/api.js';
import { $, $$, h } from '../lib/dom.js';
import {
  applyServerDefault, errorText, getLanguage, initLanguage, languageSwitch, onLanguageChange, t, tNodes,
} from '../lib/i18n.js';
import { setTimeZone } from '../lib/format.js';
import { hydrateIcons, toast } from '../lib/ui.js';
import accounts from './accounts.js';
import { account, can, changePasswordDialog, setAccount } from './auth.js';
import calendar from './calendar.js';
import cards from './cards.js';
import hours from './hours.js';
import log from './log.js';
import messages from './messages.js';
import overview from './overview.js';
import people from './people.js';
import { linkMyPhone } from './phone-link.js';
import { qrSignIn } from './qr-signin.js';
import points from './points.js';
import presence from './presence.js';
import { errorState, loadingState } from './shared.js';
import system from './system.js';

const ROUTES = { overview, presence, messages, people, cards, calendar, points, hours, log, accounts, system };
const DEFAULT_ROUTE = 'overview';

const els = {
  login: $('#login'),
  loginForm: $('#login-form'),
  loginError: $('#login-error'),
  loginNotice: $('#login-notice'),
  app: $('#app'),
  view: $('#view'),
  kicker: $('#page-kicker'),
  title: $('#page-title'),
  lede: $('#page-lede'),
  actions: $('#page-actions'),
  sidebar: $('#sidebar'),
  scrim: $('#scrim'),
  menuToggle: $('#menu-toggle'),
};

const current = { controller: null, cleanup: null, name: null };
const session = { notice: null, config: { location_name: '', location_name_zh: '' } };

/** The workshop's name in the current language. */
const locationName = () => (getLanguage() === 'zh-Hant' && session.config.location_name_zh
  ? session.config.location_name_zh
  : session.config.location_name);

/* ------------------------------------------------------------------ routing */

function parseHash() {
  const [path, query = ''] = location.hash.replace(/^#\/?/, '').split('?');
  const name = path in ROUTES ? path : DEFAULT_ROUTE;
  return { name, params: Object.fromEntries(new URLSearchParams(query)) };
}

/** Update the query part of the hash without re-rendering the page. */
function setParams(params) {
  const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v !== '' && v !== null && v !== undefined));
  const qs = new URLSearchParams(clean).toString();
  history.replaceState(null, '', `#/${current.name}${qs ? `?${qs}` : ''}`);
}

function teardown() {
  current.controller?.abort();
  current.cleanup?.();
  current.controller = null;
  current.cleanup = null;
}

async function route() {
  if (els.app.hidden) return;
  const { name, params } = parseHash();
  const page = ROUTES[name];
  const index = Object.keys(ROUTES).indexOf(name) + 1;

  teardown();
  closeMenu();
  current.name = name;
  const controller = new AbortController();
  current.controller = controller;

  $$('.nav a').forEach((link) => {
    if (link.dataset.route === name) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  const title = t(page.titleKey);
  els.kicker.textContent = `${String(index).padStart(2, '0')} / ${title}`;
  els.title.textContent = t(page.headingKey ?? page.titleKey);
  els.lede.textContent = page.ledeKey ? t(page.ledeKey) : '';
  els.actions.replaceChildren();
  els.view.replaceChildren(loadingState());
  document.title = `${t('admin.pageTitle', { page: title })} · FCguestsys`;

  const ctx = {
    signal: controller.signal,
    params,
    setParams,
    setActions: (...nodes) => { if (!controller.signal.aborted) els.actions.replaceChildren(...nodes); },
    setLede: (text) => { if (!controller.signal.aborted) els.lede.textContent = text; },
  };
  try {
    const cleanup = await page.render(els.view, ctx);
    if (controller.signal.aborted) cleanup?.();
    else current.cleanup = cleanup ?? null;
  } catch (err) {
    if (isAbort(err) || controller.signal.aborted || err.status === 401) return;
    els.view.replaceChildren(errorState(err, errorText(err), route));
  }
}

/* ----------------------------------------------------------- unread badge */

const BADGE_MS = 30000;
let badgeTimer = null;

/** Students' messages no mentor has read yet, on the Messages link (mentors and admins). */
async function refreshBadge() {
  const badge = $('#messages-badge');
  if (!badge) return;
  if (els.app.hidden || !can('mentor')) {
    badge.hidden = true;
    return;
  }
  try {
    const alerts = await api.get('/api/auth/alerts', null, { timeout: 8000 });
    const unread = alerts.messages?.unread ?? 0;
    badge.textContent = unread > 99 ? '99+' : String(unread);
    badge.hidden = unread === 0;
    badge.setAttribute('aria-label', t('admin.messages.unread', { count: unread }));
  } catch { /* the page itself reports connection problems */ }
}

function startBadge() {
  clearInterval(badgeTimer);
  refreshBadge();
  badgeTimer = setInterval(() => { if (!document.hidden) refreshBadge(); }, BADGE_MS);
}

document.addEventListener('messages:read', () => refreshBadge());

/* ---------------------------------------------------------------- session */

// A sign-in lasts while its tab is open: the tab that signed in notes it in sessionStorage
// (kept on reload, gone when the tab closes), and a tab without that note signs out first.
// The server leaves Max-Age off the cookie (`forget_on_close`), so quitting the browser ends it too.
const TAB_KEY = 'fc-admin-signed-in';

function markTab(signedIn) {
  try {
    if (signedIn) sessionStorage.setItem(TAB_KEY, '1');
    else sessionStorage.removeItem(TAB_KEY);
  } catch { /* storage blocked: the session cookie still ends with the browser */ }
}

function tabSignedIn() {
  try {
    return sessionStorage.getItem(TAB_KEY) === '1';
  } catch {
    return true; // no storage to remember the tab in: don't sign out on every reload
  }
}

/** Signed in in this tab: note it, then open the panel. */
function signedIn(info) {
  markTab(true);
  showApp(info);
}

function renderLoginCopy() {
  $('#login-lede').replaceChildren(...tNodes('admin.login.lede', {
    location: h('span', {}, locationName() || '—'),
  }));
  els.loginNotice.textContent = session.notice ? t(session.notice) : '';
  els.loginNotice.hidden = !session.notice;
}

function showLogin(noticeKey = null) {
  teardown();
  session.notice = noticeKey;
  els.app.hidden = true;
  els.login.hidden = false;
  renderLoginCopy();
  els.loginForm.elements.username.focus();
}

async function showApp(info) {
  setAccount(info);
  els.login.hidden = true;
  els.app.hidden = false;
  renderAccount();
  // A temporary password has to be replaced before anything else works.
  if (info.must_change_password) {
    const changed = await changePasswordDialog({ forced: true });
    if (!changed) return;
    renderAccount();
  }
  startBadge();
  route();
}

const renderAccount = () => {
  const me = account();
  $('#account-line').textContent = me
    ? t('admin.nav.signedInAs', { name: me.display_name ?? me.username, role: t(`admin.accounts.roles.${me.role}`) })
    : '';
  $('#sidebar-location').textContent = locationName() || t('kiosk.workshop');
};

async function submitLogin(event) {
  event.preventDefault();
  const { username, password } = Object.fromEntries(new FormData(els.loginForm));
  const button = $('button[type="submit"]', els.loginForm);
  els.loginError.hidden = true;
  if (!username || !password) {
    els.loginError.textContent = t('admin.login.missing');
    els.loginError.hidden = false;
    return;
  }
  button.disabled = true;
  try {
    const result = await api.post('/api/auth/login', { username, password, forget_on_close: true });
    els.loginForm.reset();
    signedIn(result);
  } catch (err) {
    els.loginError.textContent = errorText(err);
    els.loginError.hidden = false;
    els.loginForm.elements.password.select();
  } finally {
    button.disabled = false;
  }
}

async function logout() {
  clearInterval(badgeTimer);
  markTab(false);
  await api.post('/api/auth/logout').catch(() => {});
  setAccount(null);
  showLogin('admin.login.signedOut');
}

/* ----------------------------------------------------------------- chrome */

function openMenu() {
  els.sidebar.classList.add('open');
  els.scrim.hidden = false;
  els.menuToggle.setAttribute('aria-expanded', 'true');
}

function closeMenu() {
  els.sidebar.classList.remove('open');
  els.scrim.hidden = true;
  els.menuToggle.setAttribute('aria-expanded', 'false');
}

async function loadSiteConfig() {
  try {
    session.config = await api.get('/api/kiosk/config');
    $$('[data-config]').forEach((el) => { el.textContent = session.config[el.dataset.config] ?? el.textContent; });
    setTimeZone(session.config.timezone);
    applyServerDefault(session.config.default_language);
    if (!els.login.hidden) renderLoginCopy();
    if (!els.app.hidden) renderAccount();
  } catch { /* cosmetic only */ }
}

/* ------------------------------------------------------------------- boot */

async function init() {
  initLanguage();
  hydrateIcons();
  $('#login-lang-slot').replaceWith(languageSwitch());
  $('#sidebar-lang-slot').replaceWith(languageSwitch());
  onLanguageChange(() => {
    if (!els.login.hidden) renderLoginCopy();
    if (!els.app.hidden) {
      renderAccount();
      route(); // re-render the current page in the new language
    }
  });

  els.loginForm.addEventListener('submit', submitLogin);
  $('#qr-signin').addEventListener('click', () => qrSignIn((info) => {
    els.loginForm.reset();
    signedIn(info);
  }));
  $('#logout').addEventListener('click', logout);
  $('#change-password').addEventListener('click', () => changePasswordDialog().then(() => renderAccount()));
  $('#link-phone').addEventListener('click', () => { closeMenu(); linkMyPhone(); });
  els.menuToggle.addEventListener('click', openMenu);
  els.scrim.addEventListener('click', closeMenu);
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeMenu(); });
  window.addEventListener('hashchange', route);
  window.addEventListener('fc:unauthorized', () => {
    if (!els.app.hidden) showLogin('admin.login.expired');
  });
  loadSiteConfig();

  try {
    const result = await api.get('/api/auth/session');
    if (result.authenticated && tabSignedIn()) {
      showApp(result);
    } else if (result.authenticated) {
      // Signed in from a tab that has since closed: sign in again.
      await api.post('/api/auth/logout').catch(() => {});
      showLogin();
    } else {
      markTab(false);
      showLogin();
    }
  } catch (err) {
    showLogin();
    toast(errorText(err), 'error');
  }
}

init();
