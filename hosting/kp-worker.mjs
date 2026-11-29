// Hosted reader pages with an atomic, authenticated update of one R2 object.
const MAX_BYTES = 2 * 1024 * 1024;
const KEY = 'kp-coverage.json';
const REQUIRED = ['/index.html', '/static/site.css', '/static/kp-hosted.js',
  '/static/meetings.json', '/search/index.html', '/corrections/index.html'];
const allowed = path => REQUIRED.includes(path) || /^\/meetings\/[1-9]\d*\/index\.html$/.test(path)
  || ['/robots.txt', '/_headers'].includes(path);

export function validateBundle(value) {
  if (!value || value.format !== 'kp-reader-1' || !value.files || Array.isArray(value.files)) {
    throw new Error('Invalid reader bundle');
  }
  for (const [path, body] of Object.entries(value.files)) {
    if (!allowed(path) || typeof body !== 'string') throw new Error('Unexpected bundle file');
  }
  if (REQUIRED.some(path => !value.files[path])) throw new Error('Incomplete reader bundle');
  const meetings = JSON.parse(value.files['/static/meetings.json']);
  if (!Array.isArray(meetings) || !meetings.length) throw new Error('Missing meeting index');
  for (const meeting of meetings) {
    if (!Number.isSafeInteger(meeting.id) || meeting.id < 1 ||
        !value.files[`/meetings/${meeting.id}/index.html`]) throw new Error('Missing meeting page');
  }
  return value;
}

async function digest(bytes) {
  const hash = await crypto.subtle.digest('SHA-256', bytes);
  return [...new Uint8Array(hash)].map(x => x.toString(16).padStart(2, '0')).join('');
}
const json = (value, status = 200) => Response.json(value, {status,
  headers: {'cache-control': 'no-store', 'x-robots-tag': 'noindex, nofollow'}});

export function createWorker(fallback) {
  return {async fetch(request, env) {
    const path = new URL(request.url).pathname;
    const updateRoute = path.startsWith('/__coverage/');
    if (updateRoute) {
      // Additional secret keeps writes protected if the audience is changed later.
      const supplied = request.headers.get('Authorization') || '';
      if (!env.KP_UPLOAD_TOKEN || supplied !== `Bearer ${env.KP_UPLOAD_TOKEN}`) {
        return json({error: 'Unauthorized'}, 401);
      }
      if (!env.BUCKET) return json({error: 'Storage unavailable'}, 503);
      if (path === '/__coverage/status' && request.method === 'GET') {
        const saved = await env.BUCKET.get(KEY);
        if (!saved) return json({hash: null, meetings: 0});
        const current = await saved.json();
        return json({hash: current.hash,
          meetings: JSON.parse(current.bundle.files['/static/meetings.json']).length});
      }
      if (path !== '/__coverage/upload' || request.method !== 'PUT') {
        return json({error: 'Method not allowed'}, 405);
      }
      if (request.headers.get('content-type') !== 'application/json') {
        return json({error: 'Expected JSON'}, 415);
      }
      const advertised = Number(request.headers.get('content-length') || 0);
      if (advertised > MAX_BYTES) return json({error: 'Bundle too large'}, 413);
      let bytes = new Uint8Array();
      const reader = request.body?.getReader();
      if (!reader) return json({error: 'Empty request'}, 400);
      const chunks = []; let length = 0;
      while (true) {
        const {done, value} = await reader.read();
        if (done) break;
        length += value.length;
        if (length > MAX_BYTES) { await reader.cancel(); return json({error: 'Bundle too large'}, 413); }
        chunks.push(value);
      }
      bytes = new Uint8Array(length); let offset = 0;
      for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.length; }
      let bundle;
      try { bundle = validateBundle(JSON.parse(new TextDecoder().decode(bytes))); }
      catch { return json({error: 'Invalid or incomplete reader bundle'}, 400); }
      const hash = await digest(bytes);
      const saved = await env.BUCKET.get(KEY);
      if (saved && (await saved.json()).hash === hash) return json({hash, unchanged: true});
      // R2 replaces a single object atomically. An exception preserves its prior value.
      await env.BUCKET.put(KEY, JSON.stringify({hash, bundle}), {
        httpMetadata: {contentType: 'application/json'},
      });
      return json({hash, unchanged: false});
    }
    if (!['GET', 'HEAD'].includes(request.method)) return new Response('Method not allowed', {status:405});
    let bundle = fallback;
    if (env.BUCKET) {
      const saved = await env.BUCKET.get(KEY);
      if (saved) bundle = (await saved.json()).bundle;
    }
    const file = path === '/' ? '/index.html' : path.endsWith('/') ? `${path}index.html`
      : /\.[a-z]+$/.test(path) ? path : `${path}/index.html`;
    if (file === '/_headers' || !Object.hasOwn(bundle.files, file)) {
      return new Response('Not found', {status:404});
    }
    const type = file.endsWith('.html') ? 'text/html; charset=utf-8' :
      file.endsWith('.css') ? 'text/css; charset=utf-8' : file.endsWith('.js') ?
      'text/javascript; charset=utf-8' : file.endsWith('.json') ? 'application/json' : 'text/plain';
    return new Response(request.method === 'HEAD' ? null : bundle.files[file], {
      headers: {'content-type':type, 'cache-control':'no-store', 'x-robots-tag':'noindex, nofollow'},
    });
  }};
}
