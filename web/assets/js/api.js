// Thin fetch wrapper around the JSON API.

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

function describe(detail) {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    // FastAPI validation errors: [{loc: [...], msg: "..."}]
    return detail.map((d) => `${d.loc?.at(-1) ?? 'field'}: ${d.msg}`).join('; ');
  }
  return 'Request failed';
}

export async function request(method, url, { json, form, query } = {}) {
  if (query) {
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== null && v !== '') params.set(k, v);
    const qs = params.toString();
    if (qs) url += `?${qs}`;
  }
  const options = { method, credentials: 'same-origin', headers: { Accept: 'application/json' } };
  if (json !== undefined) {
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(json);
  } else if (form) {
    options.body = form;
  }

  let response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new ApiError('Cannot reach the server. Check your connection.', 0);
  }
  if (response.status === 204) return null;

  const body = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(describe(body?.detail) || response.statusText, response.status);
  return body;
}

/** Build multipart form data from plain fields plus image blobs. */
export function buildForm(fields = {}, images = [], imageField = 'images') {
  const form = new FormData();
  for (const [key, value] of Object.entries(fields)) {
    if (value !== undefined && value !== null && value !== '') form.append(key, value);
  }
  images.forEach((blob, i) => form.append(imageField, blob, `face-${i + 1}.jpg`));
  return form;
}

export const api = {
  get: (url, query) => request('GET', url, { query }),
  post: (url, json) => request('POST', url, { json }),
  postForm: (url, form) => request('POST', url, { form }),
  patch: (url, json) => request('PATCH', url, { json }),
  del: (url) => request('DELETE', url),
};
