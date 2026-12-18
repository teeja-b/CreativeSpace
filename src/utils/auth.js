// Session handling: short-lived access tokens + rotating refresh tokens.
//
// installAuthFetch() wraps global fetch once at startup, so every existing
// `fetch(`${API_URL}/...`)` call in the app keeps working unchanged:
//   • adds `Authorization: Bearer <token>` to API requests that don't set one
//   • on 401 "expired/revoked", refreshes once (single flight) and retries
//   • if refreshing fails, clears the session and notifies listeners (logout)
import { API_URL } from './config';
import { storage } from './storage';

const AUTH_PATHS = ['/api/auth/login', '/api/auth/register', '/api/auth/refresh', '/api/login',
  '/api/auth/forgot-password', '/api/auth/reset-password'];
const listeners = new Set();
let refreshing = null;
let originalFetch = null;

const B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
function b64urlDecode(s) {
  const str = s.replace(/-/g, '+').replace(/_/g, '/');
  let out = '', buf = 0, bits = 0;
  for (const ch of str) {
    if (ch === '=') break;
    const v = B64.indexOf(ch);
    if (v < 0) continue;
    buf = (buf << 6) | v; bits += 6;
    if (bits >= 8) { bits -= 8; out += String.fromCharCode((buf >> bits) & 0xff); }
  }
  try { return decodeURIComponent(escape(out)); } catch { return out; }
}

export function decodeJwt(token) {
  try { return JSON.parse(b64urlDecode(String(token).split('.')[1])); } catch { return null; }
}

export function onSessionExpired(cb) { listeners.add(cb); return () => listeners.delete(cb); }

export async function saveSession({ token, access_token, refresh_token, user } = {}) {
  const access = access_token || token;
  if (access) await storage.setItem('token', access);
  if (refresh_token) await storage.setItem('refreshToken', refresh_token);
  if (user && typeof user.is_admin === 'boolean') await storage.setItem('isAdmin', user.is_admin ? 'true' : 'false');
}

export async function clearSession() {
  await storage.removeItem('token');
  await storage.removeItem('refreshToken');
  await storage.removeItem('isAdmin');
}

async function doRefresh() {
  const refresh = await storage.getItem('refreshToken');
  if (!refresh) return null;
  const f = originalFetch || fetch;
  try {
    const res = await f(`${API_URL}/api/auth/refresh`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refresh }),
    });
    if (!res.ok) {
      // 401/403 = refresh token revoked, reused, expired, or account suspended
      if (res.status === 401 || res.status === 403) {
        let reason = 'expired';
        try { reason = (await res.json()).error || reason; } catch { /* ignore */ }
        await clearSession();
        listeners.forEach((cb) => { try { cb(reason); } catch { /* ignore */ } });
      }
      return null;
    }
    const data = await res.json();
    await saveSession(data);
    return data.access_token || data.token;
  } catch {
    return null;   // offline: keep the session, try again later
  }
}

export function refreshTokens() {
  if (!refreshing) refreshing = doRefresh().finally(() => { refreshing = null; });
  return refreshing;
}

// Returns a token that is valid for at least `minSeconds` more (refreshing if needed).
export async function getFreshAccessToken(minSeconds = 60) {
  const token = await storage.getItem('token');
  if (!token) return null;
  const claims = decodeJwt(token);
  if (claims?.exp && claims.exp * 1000 - Date.now() > minSeconds * 1000) return token;
  return (await refreshTokens()) || token;
}

// Some older screens hard-code the production URL instead of importing API_URL.
const API_BASES = [API_URL, process.env.EXPO_PUBLIC_API_URL, 'https://hult-663884308553.europe-west9.run.app']
  .filter(Boolean).map((b) => b.replace(/\/+$/, ''));

function isApiUrl(url) {
  return typeof url === 'string' && url.includes('/api/') && API_BASES.some((b) => url.startsWith(b + '/'));
}

function withAuth(init, token) {
  const headers = init?.headers;
  if (headers && typeof headers.set === 'function') { headers.set('Authorization', `Bearer ${token}`); return { ...init, headers }; }
  const plain = { ...(headers || {}) };
  Object.keys(plain).forEach((k) => { if (k.toLowerCase() === 'authorization') delete plain[k]; });
  return { ...init, headers: { ...plain, Authorization: `Bearer ${token}` } };
}

export function installAuthFetch() {
  if (originalFetch || typeof global.fetch !== 'function') return;
  originalFetch = global.fetch.bind(global);
  global.fetch = async (input, init = {}) => {
    const url = typeof input === 'string' ? input : input?.url;
    if (!isApiUrl(url) || AUTH_PATHS.some((p) => url.includes(p))) return originalFetch(input, init);

    // The app has one signed-in user, so the stored (fresh) token always replaces whatever
    // token a screen captured earlier — older screens keep working after a refresh.
    let req = init;
    const token = await getFreshAccessToken(30);
    const usesStoredToken = !!token;
    if (token) req = withAuth(init, token);
    let res = await originalFetch(input, req);
    if (res.status === 401 && usesStoredToken) {
      let body = null;
      try { body = await res.clone().json(); } catch { /* ignore */ }
      const err = String(body?.error || '').toLowerCase();
      if (err.includes('expired') || err.includes('revoked') || err.includes('invalid') || err.includes('authorization')) {
        const fresh = await refreshTokens();
        if (fresh) res = await originalFetch(input, withAuth(init, fresh));
      }
    }
    return res;
  };
}

// Small JSON helper for new screens: throws { status, error, message } on failure.
export async function api(path, { method = 'GET', body, query } = {}) {
  const qs = query ? '?' + Object.entries(query).filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join('&') : '';
  const res = await fetch(`${API_URL}${path}${qs}`, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) {
    const e = new Error(data?.message || data?.error || `Request failed (${res.status})`);
    e.status = res.status; e.error = data?.error; e.data = data;
    throw e;
  }
  return data;
}

export async function serverLogout() {
  const refresh = await storage.getItem('refreshToken');
  try {
    await fetch(`${API_URL}/api/auth/logout`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refresh }),
    });
  } catch { /* offline: tokens are still cleared locally */ }
  await clearSession();
}
