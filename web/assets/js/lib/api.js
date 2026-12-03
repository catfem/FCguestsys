// JSON API client with timeouts, cancellation and a single place to detect expired sessions.

const DEFAULT_TIMEOUT_MS = 15000;

export class ApiError extends Error {
  /**
   * @param {string} message  Human-readable message, safe to show.
   * @param {number} status   HTTP status, 0 for network failures, -1 for timeouts.
   * @param {string} [code]    Stable error code from the server (see errors.* in the catalogs).
   * @param {object} [params]  Values used in the message, e.g. { name } for face_registered.
   */
  constructor(message, status, code = null, params = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.params = params ?? {};
  }

  get offline() {
    return this.status === 0 || this.status === -1;
  }
}

/** True for errors caused by our own cancellation (navigation, newer request). */
export const isAbort = (err) => err?.name === 'AbortError';

function describe(detail, fallback) {
  if (typeof detail === 'string' && detail) return detail;
  if (Array.isArray(detail) && detail.length) {
    // FastAPI validation errors: [{ loc: ['body', 'full_name'], msg: '...' }]
    return detail.map((d) => `${String(d.loc?.at(-1) ?? 'field').replaceAll('_', ' ')}: ${d.msg}`).join('; ');
  }
  return fallback;
}

function withQuery(url, query) {
  if (!query) return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== '') params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

/**
 * @param {string} method
 * @param {string} url
 * @param {{json?: unknown, form?: FormData, query?: object, signal?: AbortSignal, timeout?: number}} [options]
 */
export async function request(method, url, { json, form, query, signal, timeout = DEFAULT_TIMEOUT_MS } = {}) {
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => { timedOut = true; controller.abort(); }, timeout);
  const forwardAbort = () => controller.abort();
  signal?.addEventListener('abort', forwardAbort, { once: true });

  const init = { method, credentials: 'same-origin', headers: { Accept: 'application/json' }, signal: controller.signal };
  if (json !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(json);
  } else if (form) {
    init.body = form;
  }

  try {
    let response;
    try {
      response = await fetch(withQuery(url, query), init);
    } catch (err) {
      if (signal?.aborted) throw err; // caller cancelled: propagate AbortError untouched
      if (timedOut) throw new ApiError('The server took too long to answer.', -1, 'timeout');
      throw new ApiError('Cannot reach the server.', 0, 'offline');
    }

    if (response.status === 401 && !url.startsWith('/api/auth/')) {
      window.dispatchEvent(new CustomEvent('fc:unauthorized'));
    }
    if (response.status === 204) return null;

    const body = await response.json().catch(() => null);
    if (!response.ok) {
      const message = describe(body?.detail, `Request failed (${response.status}).`);
      throw new ApiError(message, response.status, body?.code ?? null, body?.params);
    }
    return body;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', forwardAbort);
  }
}

/** Multipart form from plain fields (empty values skipped; arrays repeat the field) plus images. */
export function buildForm(fields = {}, images = [], imageField = 'images') {
  const form = new FormData();
  for (const [key, value] of Object.entries(fields)) {
    if (Array.isArray(value)) value.forEach((item) => form.append(key, item));
    else if (value !== undefined && value !== null && value !== '') form.append(key, value);
  }
  images.forEach((blob, i) => form.append(imageField, blob, `face-${String(i + 1).padStart(2, '0')}.jpg`));
  return form;
}

export const api = {
  get: (url, query, opts) => request('GET', url, { query, ...opts }),
  post: (url, json, opts) => request('POST', url, { json, ...opts }),
  postForm: (url, form, opts) => request('POST', url, { form, timeout: 60000, ...opts }),
  patch: (url, json, opts) => request('PATCH', url, { json, ...opts }),
  put: (url, json, opts) => request('PUT', url, { json, ...opts }),
  del: (url, opts) => request('DELETE', url, opts),
};
