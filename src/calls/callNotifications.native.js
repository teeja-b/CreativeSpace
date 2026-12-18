// Call notifications on Android / iOS (expo-notifications).
//
// How an incoming call reaches the phone:
//   • Android: the server sends an FCM *data* message straight to this
//     device's FCM token. expo-notifications draws it natively on the
//     "incoming_calls_v3" channel with the "incoming_call" category, so the
//     Accept / Decline buttons are there even when the app is killed.
//   • iOS: Expo push with categoryId "incoming_call"; iOS draws the buttons.
//
// Accept  → opens the app → response listener → POST /accept → call screen.
// Decline → does NOT open the app → background task → POST /decline.
// Cancel  → server sends a headless "call_cancelled" push → background task
//           removes the notification.
//
// IMPORTANT: this module defines a background task, so it must be imported
// when the JS bundle starts (App.jsx imports it at the top).
import Constants from 'expo-constants';
import * as Device from 'expo-device';
import * as Notifications from 'expo-notifications';
import * as TaskManager from 'expo-task-manager';
import { AppState, Linking, Platform } from 'react-native';
import { storage } from '../utils/storage';
import { callApi } from './callApi';
import { isSocketConnected } from './callState';
import {
    ACTION_ACCEPT, ACTION_DECLINE, BACKGROUND_TASK, CALL_CATEGORY, CALL_SOUND, CHANNELS,
    LEGACY_PUSH_TOKEN_KEY, OBSOLETE_CHANNELS, PUSH_TOKEN_KEY,
} from './constants';
import { describeRole, extractPayload, isCallPayload, normalizeCall } from './payload';

const TAG = '[CALL-NOTIF]';
const log = (...a) => console.log(TAG, ...a);
const warn = (...a) => console.warn(TAG, ...a);

/* ───────────────────────── event bus → useCallController ───────────────────────── */
// Events that arrive before the app subscribes (cold start from a notification)
// are queued and delivered on subscribe.
const listeners = new Set();
const queued = [];

function emit(event) {
    if (listeners.size === 0) { queued.push(event); return; }
    listeners.forEach((fn) => { try { fn(event); } catch (e) { warn('listener error', e?.message); } });
}

export function onCallNotificationEvent(fn) {
    listeners.add(fn);
    queued.splice(0).forEach((ev) => { try { fn(ev); } catch (e) { warn('listener error', e?.message); } });
    return () => listeners.delete(fn);
}

/* ───────────────────────── channels + Accept/Decline category ───────────────────────── */

let setupPromise = null;

export function setupNotificationInfrastructure() {
    if (!setupPromise) {
        setupPromise = doSetup().catch((e) => {
            warn('setup failed:', e?.message);
            setupPromise = null;
        });
    }
    return setupPromise;
}

async function doSetup() {
    // Decline first, Accept second → Accept is the right-hand button like a phone call.
    await Notifications.setNotificationCategoryAsync(CALL_CATEGORY, [
        { identifier: ACTION_DECLINE, buttonTitle: 'Decline', options: { opensAppToForeground: false, isDestructive: true } },
        { identifier: ACTION_ACCEPT, buttonTitle: 'Accept', options: { opensAppToForeground: true } },
    ]);

    if (Platform.OS === 'android') {
        for (const id of OBSOLETE_CHANNELS) {
            try { await Notifications.deleteNotificationChannelAsync(id); } catch { /* not there */ }
        }
        await Notifications.setNotificationChannelAsync(CHANNELS.CALLS, {
            name: 'Incoming calls',
            description: 'Rings when someone calls you',
            importance: Notifications.AndroidImportance.MAX,
            sound: CALL_SOUND,
            vibrationPattern: [0, 1000, 800, 1000, 800, 1000, 800, 1000, 800, 1000],
            enableVibrate: true,
            lockscreenVisibility: Notifications.AndroidNotificationVisibility?.PUBLIC,
        });
        const ch = await Notifications.getNotificationChannelAsync(CHANNELS.CALLS);
        log('call channel', { id: ch?.id, sound: ch?.sound, importance: ch?.importance });
        await Notifications.setNotificationChannelAsync(CHANNELS.MISSED_CALLS, {
            name: 'Missed calls', importance: Notifications.AndroidImportance.HIGH, sound: 'default',
        });
        await Notifications.setNotificationChannelAsync(CHANNELS.MESSAGES, {
            name: 'Messages', importance: Notifications.AndroidImportance.HIGH, sound: 'default',
        });
        await Notifications.setNotificationChannelAsync(CHANNELS.GENERAL, {
            name: 'General', importance: Notifications.AndroidImportance.DEFAULT, sound: 'default',
        });
    }
    log('channels + call category ready');
}

/* ───────────────────────── notifications while the app is open ───────────────────────── */

const HIDE = { shouldShowAlert: false, shouldShowBanner: false, shouldShowList: false, shouldPlaySound: false, shouldSetBadge: false };
const SHOW = { shouldShowAlert: true, shouldShowBanner: true, shouldShowList: true, shouldPlaySound: true, shouldSetBadge: false };

Notifications.setNotificationHandler({
    handleNotification: async (notification) => {
        const p = extractPayload(notification);
        if (!p) return SHOW;
        switch (p.type) {
            case 'call':
                // App is open → the in-app incoming-call screen takes over (with ringtone).
                emit({ kind: 'incoming', call: normalizeCall(p), source: 'push' });
                return HIDE;
            case 'call_cancelled':
                return HIDE;
            case 'missed_call':
            case 'message':
                // The socket already shows an in-app banner when connected.
                return isSocketConnected() ? HIDE : SHOW;
            default:
                return SHOW;
        }
    },
});

// Headless pushes (call_cancelled) also reach this listener while the app is open.
Notifications.addNotificationReceivedListener((notification) => {
    const p = extractPayload(notification);
    if (p?.type === 'call_cancelled') emit({ kind: 'cancelled', callId: p.callId || p.meetingId, reason: p.reason });
    else if (isCallPayload(p)) emit({ kind: 'incoming', call: normalizeCall(p), source: 'push' });
});

/* ───────────────────────── taps and button presses ───────────────────────── */

const handledResponses = new Set();

function handleResponse(response, origin) {
    if (!response?.notification) return;
    const key = `${response.notification.request?.identifier}:${response.actionIdentifier}`;
    if (handledResponses.has(key)) return;
    handledResponses.add(key);

    const p = extractPayload(response.notification);
    const action = response.actionIdentifier;
    log('response', { origin, action, type: p?.type, callId: p?.callId });
    if (!p) return;

    if (isCallPayload(p)) {
        const call = normalizeCall(p);
        const kind = action === ACTION_ACCEPT ? 'accept' : action === ACTION_DECLINE ? 'decline' : 'open';
        emit({ kind: 'response', action: kind, call });
    } else if (p.type === 'missed_call') {
        emit({ kind: 'open-missed', callerId: p.callerId });
    } else if (p.type === 'message') {
        emit({ kind: 'open-message', conversationId: Number(p.conversationId) || null, senderId: p.senderId });
    }
    Notifications.clearLastNotificationResponseAsync?.().catch?.(() => { });
}

// Registered at module load so a tap that launches the app is not missed (iOS).
Notifications.addNotificationResponseReceivedListener((r) => handleResponse(r, 'listener'));

export async function consumeLaunchResponse() {
    try {
        const r = await Notifications.getLastNotificationResponseAsync();
        if (r) handleResponse(r, 'launch');
    } catch (e) {
        warn('getLastNotificationResponse failed:', e?.message);
    }
}

/* ───────────────────────── background task (app in background or killed) ───────────────────────── */

function findResponse(data) {
    for (const c of [data, data?.notificationResponse, data?.response, data?.data]) {
        if (c && typeof c === 'object' && c.actionIdentifier && c.notification) return c;
    }
    return null;
}

if (!TaskManager.isTaskDefined(BACKGROUND_TASK)) {
    TaskManager.defineTask(BACKGROUND_TASK, async ({ data, error }) => {
        if (error) { warn('background task error:', error?.message); return; }
        try {
            await setupNotificationInfrastructure();

            const response = findResponse(data);
            if (response) {
                const p = extractPayload(response.notification);
                if (!isCallPayload(p)) return;
                const call = normalizeCall(p);
                if (response.actionIdentifier === ACTION_DECLINE) {
                    log('Decline pressed in background', call.callId);
                    await dismissCallNotifications(call.callId);
                    if (!call.test) {
                        const res = await callApi.decline(call.callId, { retries: 2, timeoutMs: 8000 });
                        log('decline result', call.callId, res.status, res.data?.call?.status);
                    }
                }
                // Accept opens the app; the response listener handles it there.
                return;
            }

            const p = extractPayload(data);
            if (!p) return;
            if (p.type === 'call_cancelled') {
                await dismissCallNotifications(p.callId || p.meetingId);
            } else if (isCallPayload(p)) {
                // Incoming call (sent silently): show it on the "Incoming calls" channel,
                // with the ringtone and Accept / Decline. Fixed id → never shown twice.
                const call = normalizeCall(p);
                log('incoming call push', call.callId);
                await presentLocalCallNotification(call);
                if (!call.test) {
                    // Delivered late (phone was offline)? Remove it if the call is already over.
                    const res = await callApi.status(call.callId, { timeoutMs: 6000 });
                    if (res.ok && res.data?.call && !res.data.call.isRinging) {
                        log('call already over on arrival — removing notification', call.callId, res.data.call.status);
                        await dismissCallNotifications(call.callId);
                    }
                }
            }
        } catch (e) {
            warn('background task failed:', e?.message);
        }
    });
}

Notifications.registerTaskAsync(BACKGROUND_TASK)
    .then(() => log('background task registered'))
    .catch((e) => warn('background task registration failed:', e?.message));

/* ───────────────────────── showing / removing call notifications ───────────────────────── */

export async function dismissCallNotifications(callId) {
    if (!callId) return 0;
    let removed = 0;
    try {
        const presented = await Notifications.getPresentedNotificationsAsync();
        for (const n of presented) {
            const p = extractPayload(n);
            if (p?.type === 'call' && (p.callId === callId || p.meetingId === callId)) {
                await Notifications.dismissNotificationAsync(n.request.identifier);
                removed++;
            }
        }
    } catch (e) {
        warn('dismiss failed:', e?.message);
    }
    if (removed) log(`removed ${removed} notification(s) for`, callId);
    return removed;
}

// Used when the app goes to the background while its incoming-call screen is up:
// the system notification (with buttons) takes over from the in-app screen.
export async function presentLocalCallNotification(call) {
    if (!call?.callId) return;
    await setupNotificationInfrastructure();
    const role = describeRole(call.callerRole);
    try {
        await Notifications.scheduleNotificationAsync({
            identifier: `local-call-${call.callId}`,
            content: {
                title: `Incoming call from ${call.callerName}`,
                body: role ? `${role} · Voice call` : 'Voice call',
                data: { type: 'call', v: 2, ...call },
                categoryIdentifier: CALL_CATEGORY,
                sound: CALL_SOUND,
                priority: Notifications.AndroidNotificationPriority?.MAX,
                interruptionLevel: 'timeSensitive',
            },
            trigger: Platform.OS === 'android' ? { channelId: CHANNELS.CALLS } : null,
        });
    } catch (e) {
        warn('could not present local call notification:', e?.message);
    }
}

/* ───────────────────────── permission ───────────────────────── */

export async function ensurePermission({ ask = true } = {}) {
    try {
        let perm = await Notifications.getPermissionsAsync();
        if (!perm.granted && ask && perm.canAskAgain !== false) {
            perm = await Notifications.requestPermissionsAsync({
                ios: { allowAlert: true, allowSound: true, allowBadge: true },
            });
        }
        const result = { granted: !!perm.granted, canAskAgain: perm.canAskAgain !== false, status: perm.status };
        log('permission', result);
        return result;
    } catch (e) {
        warn('permission check failed:', e?.message);
        return { granted: false, canAskAgain: false, status: 'error' };
    }
}

export const openNotificationSettings = () => Linking.openSettings().catch(() => { });

/* ───────────────────────── push token registration ───────────────────────── */

let tokenListener = null;
let registering = null;
const REREGISTER_AFTER_MS = 12 * 60 * 60 * 1000;
const REGISTERED_AT_KEY = `${PUSH_TOKEN_KEY}_at`;

/** Registers this device's push token with the server. `force` skips the 12 h throttle. */
export function registerForPush({ force = false } = {}) {
    if (!registering) registering = doRegister(force).finally(() => { registering = null; });
    return registering;
}

async function doRegister(force) {
    if (!Device.isDevice) { warn('not a physical device — push unavailable'); return { ok: false, reason: 'not_device' }; }
    const perm = await ensurePermission({ ask: false });
    if (!perm.granted) return { ok: false, reason: 'permission' };

    let token;
    try {
        if (Platform.OS === 'android') {
            // Native FCM token — the server sends data messages straight to FCM.
            token = (await Notifications.getDevicePushTokenAsync()).data;
        } else {
            const projectId = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId;
            if (!projectId) { warn('no EAS projectId in app config'); return { ok: false, reason: 'no_project_id' }; }
            token = (await Notifications.getExpoPushTokenAsync({ projectId })).data;
        }
    } catch (e) {
        warn('could not get push token:', e?.message);
        return { ok: false, reason: 'token_error', error: e?.message };
    }

    const previous = (await storage.getItem(PUSH_TOKEN_KEY)) || (await storage.getItem(LEGACY_PUSH_TOKEN_KEY));
    const registeredAt = Number(await storage.getItem(REGISTERED_AT_KEY)) || 0;
    if (!force && previous === token && Date.now() - registeredAt < REREGISTER_AFTER_MS) {
        return { ok: true, cached: true };
    }
    const res = await callApi.registerDevice({
        token,
        platform: Platform.OS,
        previous_token: previous && previous !== token ? previous : undefined,
    });
    if (!res.ok) { warn('server rejected device registration:', res.error); return { ok: false, reason: 'server', error: res.error }; }

    await storage.setItem(PUSH_TOKEN_KEY, token);
    await storage.setItem(REGISTERED_AT_KEY, String(Date.now()));
    await storage.removeItem(LEGACY_PUSH_TOKEN_KEY);
    log('device registered for push', Platform.OS, res.data?.provider);

    if (!tokenListener) {
        tokenListener = Notifications.addPushTokenListener(() => {
            log('push token rotated — re-registering');
            registerForPush({ force: true });
        });
    }
    return { ok: true };
}

export async function unregisterForPush() {
    const token = await storage.getItem(PUSH_TOKEN_KEY);
    if (token) await callApi.unregisterDevice(token);
    await storage.removeItem(PUSH_TOKEN_KEY);
    await storage.removeItem(REGISTERED_AT_KEY);
    await storage.removeItem(LEGACY_PUSH_TOKEN_KEY);
}

/* ───────────────────────── web-only API (no-ops here) ───────────────────────── */

export const showBrowserCallNotification = () => { };
export const showBrowserMessageNotification = () => { };

export const isAppInForeground = () => AppState.currentState === 'active';
