// Call notifications in the browser.
// Calls reach the web app over the socket (the tab must be open). If the tab
// is hidden, a browser notification is shown; clicking it focuses the tab,
// where the in-app incoming-call screen has the Accept / Decline buttons.
// (Browsers only support action buttons through a service worker, which this
// Expo web build does not register.)

const TAG = '[CALL-NOTIF:web]';
const hasApi = () => typeof window !== 'undefined' && 'Notification' in window;

const listeners = new Set();
const queued = [];
function emit(event) {
    if (listeners.size === 0) { queued.push(event); return; }
    listeners.forEach((fn) => fn(event));
}
export function onCallNotificationEvent(fn) {
    listeners.add(fn);
    queued.splice(0).forEach(fn);
    return () => listeners.delete(fn);
}

export const setupNotificationInfrastructure = async () => { };
export const consumeLaunchResponse = async () => { };
export const registerForPush = async () => ({ ok: false, reason: 'web' });
export const unregisterForPush = async () => { };
export const presentLocalCallNotification = async () => { };
export const openNotificationSettings = () => { };
export const isAppInForeground = () => typeof document === 'undefined' || !document.hidden;

export async function ensurePermission({ ask = true } = {}) {
    if (!hasApi()) return { granted: false, canAskAgain: false, status: 'unsupported' };
    let status = window.Notification.permission;
    if (status === 'default' && ask) {
        try { status = await window.Notification.requestPermission(); } catch { /* old Safari */ }
    }
    return { granted: status === 'granted', canAskAgain: status === 'default', status };
}

const open = new Map();   // callId -> Notification

export function showBrowserCallNotification(call) {
    if (!hasApi() || window.Notification.permission !== 'granted' || !call?.callId) return;
    if (open.has(call.callId)) return;
    try {
        const n = new window.Notification(`Incoming call from ${call.callerName}`, {
            body: 'Click to answer or decline',
            tag: `call-${call.callId}`,          // same tag → never shown twice
            requireInteraction: true,
        });
        n.onclick = () => {
            window.focus();
            emit({ kind: 'response', action: 'open', call });
            n.close();
        };
        n.onclose = () => open.delete(call.callId);
        open.set(call.callId, n);
    } catch (e) {
        console.warn(TAG, 'could not show notification:', e?.message);
    }
}

export async function dismissCallNotifications(callId) {
    const n = open.get(callId);
    if (n) { n.close(); open.delete(callId); return 1; }
    return 0;
}

export function showBrowserMessageNotification({ title, body, tag, onClick }) {
    if (!hasApi() || window.Notification.permission !== 'granted') return;
    try {
        const n = new window.Notification(title, { body, tag });
        n.onclick = () => { window.focus(); onClick?.(); n.close(); };
    } catch (e) {
        console.warn(TAG, 'could not show message notification:', e?.message);
    }
}
