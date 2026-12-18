// Pure helpers (no React Native imports) for reading call data out of
// whatever shape expo-notifications / sockets hand us. Unit-tested in node.

const KNOWN_TYPES = new Set(['call', 'call_cancelled', 'missed_call', 'message']);
const CHILD_KEYS = ['data', 'notification', 'request', 'content', 'notificationResponse',
    'response', 'remoteMessage', 'payload', 'trigger'];

const parseJSON = (v) => {
    if (typeof v !== 'string') return v;
    try { return JSON.parse(v); } catch { return null; }
};

function withEmbeddedBody(obj) {
    // Raw FCM data maps carry our payload as a JSON string under "body"
    // (expo-notifications format); some SDK versions use "dataString".
    let out = obj;
    for (const key of ['body', 'dataString']) {
        if (typeof obj[key] === 'string' && obj[key].trim().startsWith('{')) {
            const inner = parseJSON(obj[key]);
            if (inner && typeof inner === 'object') out = { ...out, ...inner };
        }
    }
    return out;
}

/** Finds our payload ({ type: 'call' | ... }) anywhere inside a notification / response / task data object. */
export function extractPayload(input) {
    const queue = [[input, 0]];
    const seen = new Set();
    while (queue.length) {
        const [raw, depth] = queue.shift();
        const node = parseJSON(raw);
        if (!node || typeof node !== 'object' || seen.has(node) || depth > 7) continue;
        seen.add(node);
        const candidate = withEmbeddedBody(node);
        if (typeof candidate.type === 'string' && KNOWN_TYPES.has(candidate.type)) return candidate;
        for (const k of CHILD_KEYS) if (node[k] != null) queue.push([node[k], depth + 1]);
    }
    return null;
}

const toUserId = (v) => (v != null && /^\d+$/.test(String(v)) ? Number(v) : v ?? null);

/** Normalises a call from the socket, the REST API or a push payload. */
export function normalizeCall(p = {}) {
    const callId = p.callId || p.meetingId || p.meeting_id || null;
    const expires = Number(p.expiresAt);
    return {
        callId,
        meetingId: callId,
        callerId: toUserId(p.callerId ?? p.caller_id),
        callerName: p.callerName || p.caller_name || 'Unknown caller',
        callerRole: p.callerRole || '',
        expiresAt: Number.isFinite(expires) && expires > 0 ? expires : null,
        test: p.test === true || p.test === 'true',
    };
}

export const isCallPayload = (p) => p?.type === 'call' && !!(p.callId || p.meetingId);

export function describeRole(role) {
    if (!role) return '';
    return role.charAt(0).toUpperCase() + role.slice(1);
}
