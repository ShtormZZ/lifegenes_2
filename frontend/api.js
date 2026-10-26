// Thin wrapper over the backend HTTP API: commands, settings, cell details. The status,
// statistics, the view and the pictures come over the WebSocket (ws.js).

// Each tab has its own view of the shared world (mode, zoom, selected cell): the server
// keys it by this id. sessionStorage keeps it across reloads of the same tab.
// (crypto.randomUUID needs a secure context, so plain http on a LAN address has no UUID.)
function newClientId() {
  return crypto.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}

let currentId = null;

export function clientId() {
  if (currentId) return currentId;
  try {
    currentId = sessionStorage.getItem('clientId');
  } catch { /* storage unavailable */ }
  if (!currentId) renewClientId();
  return currentId;
}

// A new id, e.g. when this tab is a duplicate of another one (same sessionStorage).
export function renewClientId() {
  currentId = newClientId();
  try { sessionStorage.setItem('clientId', currentId); } catch { /* storage unavailable */ }
}

async function request(path, options = {}) {
  const r = await fetch(path, { ...options, headers: { ...options.headers, 'X-Client-Id': clientId() } });
  if (!r.ok) {
    let detail = null;
    try { detail = (await r.json()).detail; } catch { /* not JSON */ }
    const err = new Error(typeof detail === 'string' ? detail : `${path}: HTTP ${r.status}`);
    err.status = r.status;
    throw err;
  }
  return r;
}

const getJson = async (path) => (await request(path)).json();
const sendJson = async (path, method, body) => (await request(path, {
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})).json();

export const api = {
  health: () => getJson('/api/health'),
  info: () => getJson('/api/info'),
  species: () => getJson('/api/info/species'),
  control: async (name) => (await request(`/api/control/${name}`, { method: 'POST' })).json(),
  autorestart: (on) => sendJson('/api/autorestart', 'PUT', { on }),
  // Admin, Refresh > SYNC: the world at `fps` and the zoom of every iteration; 0 ends it
  refresh: (body) => sendJson('/api/refresh', 'PUT', body),
  quality: (level) => sendJson('/api/quality', 'PUT', { level }),
  cellDetails: () => getJson('/api/cell/details'),
  // Admin sign-in (/admin): { admin, admin_enabled }; the session is an HttpOnly cookie
  me: () => getJson('/api/me'),
  login: (password) => sendJson('/api/login', 'POST', { password }),
  logout: async () => (await request('/api/logout', { method: 'POST' })).json(),
  viewModes: () => getJson('/api/view'),
  // Settings window: { tabs, values }; saving returns the status with the new `settings`
  settings: () => getJson('/api/settings'),
  saveSettings: (values, restart) => sendJson(`/api/settings${restart ? '?restart=true' : ''}`, 'PUT', values),
  // Admin: where the time of an iteration goes; only { version } while `since` is current
  statsHistory: (k) => getJson(`/api/stats/history/${k}`),
  perf: (since) => getJson(since == null ? '/api/perf' : `/api/perf?since=${since}`),
};
