// REST calls for the call system. Used by the app and by the background
// notification task (which has no socket), so everything goes over HTTP with
// the stored JWT.
import { API_URL } from '../utils/config';
import { storage } from '../utils/storage';

const TAG = '[CALLS-API]';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function request(path, { method = 'GET', body, timeoutMs = 10_000, retries = 0 } = {}) {
    const token = await storage.getItem('token');
    if (!token) return { ok: false, status: 0, error: 'not_logged_in', data: null };

    for (let attempt = 0; ; attempt++) {
        const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
        const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
        try {
            const res = await fetch(`${API_URL}${path}`, {
                method,
                headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
                body: body ? JSON.stringify(body) : undefined,
                signal: controller?.signal,
            });
            let data = null;
            try { data = await res.json(); } catch { /* empty body */ }
            if (!res.ok) console.warn(TAG, method, path, '→', res.status, data?.error || '');
            return { ok: res.ok, status: res.status, data, error: res.ok ? null : data?.error || `http_${res.status}` };
        } catch (e) {
            const error = e?.name === 'AbortError' ? 'timeout' : e?.message || 'network_error';
            if (attempt >= retries) {
                console.warn(TAG, method, path, 'failed:', error);
                return { ok: false, status: 0, data: null, error };
            }
            await sleep(600 * (attempt + 1));
        } finally {
            if (timer) clearTimeout(timer);
        }
    }
}

const id = (callId) => encodeURIComponent(callId);

export const callApi = {
    accept: (callId, opts) => request(`/api/calls/${id(callId)}/accept`, { method: 'POST', ...opts }),
    decline: (callId, opts) => request(`/api/calls/${id(callId)}/decline`, { method: 'POST', ...opts }),
    end: (callId, opts) => request(`/api/calls/${id(callId)}/end`, { method: 'POST', ...opts }),
    status: (callId, opts) => request(`/api/calls/${id(callId)}`, opts),
    pending: (opts) => request('/api/calls/pending', opts),
    registerDevice: (body) => request('/api/push/register', { method: 'POST', body, retries: 2 }),
    unregisterDevice: (token) => request('/api/push/unregister', { method: 'POST', body: { token }, timeoutMs: 5000 }),
    diagnostics: () => request('/api/push/diagnostics'),
    sendTestCall: () => request('/api/push/test-call', { method: 'POST' }),
};
