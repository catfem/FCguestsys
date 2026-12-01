// Admin panel entry: authentication, hash router and page shell.
import { api } from '../api.js';
import { hydrateIcons } from '../icons.js';
import { $, $$, initials, toast } from '../ui.js';
import dashboard from './dashboard.js';
import events from './events.js';
import people from './people.js';
import system from './system.js';

const ROUTES = { dashboard, people, events, system };

const els = {
  login: $('#login'),
  loginForm: $('#login-form'),
  loginError: $('#login-error'),
  app: $('#app'),
  view: $('#view'),
  title: $('#page-title'),
  subtitle: $('#page-subtitle'),
  actions: $('#page-actions'),
  sidebar: $('#sidebar'),
  scrim: $('#scrim'),
};

let cleanup = null;

/* ------------------------------------------------------------------ auth */

function showLogin() {
  cleanup?.();
  cleanup = null;
  els.app.hidden = true;
  els.login.hidden = false;
  els.loginForm.elements.username.focus();
}

function showApp(username) {
  els.login.hidden = true;
  els.app.hidden = false;
  $('#account-name').textContent = username;
  $('#account-avatar').textContent = initials(username);
  route();
}

async function login(event) {
  event.preventDefault();
  const { username, password } = Object.fromEntries(new FormData(els.loginForm));
  const button = $('button[type="submit"]', els.loginForm);
  button.disabled = true;
  els.loginError.hidden = true;
  try {
    const session = await api.post('/api/auth/login', { username, password });
    els.loginForm.reset();
    showApp(session.username);
  } catch (err) {
    els.loginError.textContent = err.message;
    els.loginError.hidden = false;
  } finally {
    button.disabled = false;
  }
}

async function logout() {
  await api.post('/api/auth/logout').catch(() => {});
  showLogin();
}

// A 401 escaping from any view means the session expired.
window.addEventListener('unhandledrejection', (event) => {
  if (event.reason?.status === 401) {
    event.preventDefault();
    toast('Your session has expired. Please sign in again.', 'info');
    showLogin();
  }
});

/* ---------------------------------------------------------------- router */

async function route() {
  if (els.app.hidden) return;
  const requested = location.hash.replace(/^#\/?/, '') || 'dashboard';
  const name = requested in ROUTES ? requested : 'dashboard';
  const page = ROUTES[name];

  cleanup?.();
  cleanup = null;
  closeMenu();
  $$('.nav a').forEach((link) => {
    if (link.dataset.route === name) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });

  els.title.textContent = page.title;
  els.subtitle.textContent = page.subtitle ?? '';
  els.actions.replaceChildren();
  els.view.replaceChildren();
  document.title = `${page.title} · FCguestsys Admin`;

  try {
    cleanup = await page.render(els.view, {
      setActions: (...nodes) => els.actions.replaceChildren(...nodes),
    });
  } catch (err) {
    if (err.status === 401) showLogin();
    else toast(err.message, 'error');
  }
}

function openMenu() {
  els.sidebar.classList.add('open');
  els.scrim.hidden = false;
}

function closeMenu() {
  els.sidebar.classList.remove('open');
  els.scrim.hidden = true;
}

/* ------------------------------------------------------------------ init */

async function init() {
  hydrateIcons();
  els.loginForm.addEventListener('submit', login);
  $('#logout').addEventListener('click', logout);
  $('#menu-toggle').addEventListener('click', openMenu);
  els.scrim.addEventListener('click', closeMenu);
  window.addEventListener('hashchange', route);

  try {
    const session = await api.get('/api/auth/session');
    if (session.authenticated) showApp(session.username);
    else showLogin();
  } catch (err) {
    toast(err.message, 'error');
    showLogin();
  }
}

init();
