import { Audio } from 'expo-av';
import * as Device from 'expo-device';
import { Platform } from "react-native";
import { API_URL } from './utils/config';
import { storage } from './utils/storage';
// Push registration, notification channels and the Accept / Decline buttons
// live in the call system (src/calls). This file delegates to it.
import {
    registerForPush, setupNotificationInfrastructure, unregisterForPush,
} from './calls/callNotifications';

/* ─────────────────────────────────────────────────────────────
   SAFE IMPORT: expo-notifications ONLY on native
───────────────────────────────────────────────────────────── */

const Notifications =
    Platform.OS === "web"
        ? null
        : require("expo-notifications");

/* ─────────────────────────────────────────────────────────────
   RINGTONE
───────────────────────────────────────────────────────────── */

let soundObject = null;
let isRinging = false;
let ringToken = 0;        // bumps on every play/stop so a late-loading sound can tell it was cancelled
let ringTimeout = null;

export async function stopRingtone() {
    console.log('🔕 [RINGTONE] stopRingtone called');
    ringToken += 1;
    isRinging = false;
    clearTimeout(ringTimeout);
    ringTimeout = null;

    const sound = soundObject;
    soundObject = null;
    try {
        if (sound) {
            await sound.stopAsync();
            await sound.unloadAsync();
        }
        if (Notifications) {
            await Notifications.dismissAllNotificationsAsync();
        }
    } catch (error) {
        console.warn('⚠️ [RINGTONE] Stop error:', error.message);
    }
}

export async function playRingtone(callerName = 'Someone') {
    console.log('🔔 [RINGTONE] playRingtone called');

    if (isRinging) return;
    isRinging = true;
    const myToken = ++ringToken;

    try {
        await Audio.setAudioModeAsync({
            playsInSilentModeIOS: true,
            staysActiveInBackground: true,
            shouldDuckAndroid: false,
        });

        const { sound } = await Audio.Sound.createAsync(
            require('./assets/ringtone.wav'),
            { isLooping: true, volume: 1.0 }
        );

        // The call was cancelled/answered while the sound was loading — before,
        // the sound started anyway and kept ringing because nothing held a
        // reference to stop it.
        if (myToken !== ringToken) {
            await sound.unloadAsync();
            return;
        }

        soundObject = sound;
        await sound.playAsync();

        ringTimeout = setTimeout(() => {
            if (myToken === ringToken) stopRingtone();
        }, 45_000);

    } catch (error) {
        console.error('❌ [RINGTONE] FAILED:', error.message);
        if (myToken === ringToken) isRinging = false;
    }
}

/* ─────────────────────────────────────────────────────────────
   LOCAL NOTIFICATIONS (shown by the app itself)
   Used for messages and calls that arrive over the socket while the app
   is in the background (native) or the tab is hidden (web).
───────────────────────────────────────────────────────────── */

export async function requestWebNotificationPermission() {
    if (Platform.OS !== 'web' || typeof window === 'undefined' || !('Notification' in window)) return;
    try {
        if (window.Notification.permission === 'default') await window.Notification.requestPermission();
    } catch { /* ignore */ }
}

export async function showLocalNotification({ title, body, data = {}, channelId = 'general', onClick }) {
    try {
        if (Platform.OS === 'web') {
            if (typeof window === 'undefined' || !('Notification' in window)) return;
            if (window.Notification.permission !== 'granted') return;
            const n = new window.Notification(title, { body, tag: data.tag || undefined });
            n.onclick = () => { window.focus(); onClick?.(); n.close(); };
            return;
        }
        if (!Notifications) return;
        await Notifications.scheduleNotificationAsync({
            content: { title, body, data, sound: 'default' },
            trigger: Platform.OS === 'android' ? { channelId } : null,
        });
    } catch (e) {
        console.warn('⚠️ [NOTIF] Could not show local notification:', e?.message);
    }
}

// Whether a call screen is open — the app keeps its socket connected in the
// background during a call, and disconnects it otherwise (see App.jsx).
let inCall = false;
export const setInCall = (v) => { inCall = !!v; };
export const isInCall = () => inCall;

// Which chat is open right now, so a message from that person doesn't also
// pop a notification. Set by the messaging screens.
let activeChatPartnerId = null;
export const setActiveChatPartner = (id) => { activeChatPartnerId = id == null ? null : String(id); };
export const getActiveChatPartner = () => activeChatPartnerId;

/* ─────────────────────────────────────────────────────────────
   BACKEND TOKEN REGISTRATION
───────────────────────────────────────────────────────────── */

/* ─────────────────────────────────────────────────────────────
   NOTIFICATION HANDLER (SAFE)
───────────────────────────────────────────────────────────── */

export function registerNotificationHandler() {
    // The call system installs the handler when it is imported
    // (calls/callNotifications.native.js): incoming calls go to the in-app
    // call screen, messages show as banners. Nothing to do here any more.
}

async function setupChannelsAndPermission() {
    if (!Notifications) return false;
    // ── ANDROID CHANNELS + Accept / Decline buttons (call system)
    await setupNotificationInfrastructure();

    // ── PERMISSIONS
    const { status: existingStatus } = await Notifications.getPermissionsAsync();
    let finalStatus = existingStatus;

    if (existingStatus !== 'granted') {
        const { status } = await Notifications.requestPermissionsAsync();
        finalStatus = status;
    }

    return finalStatus === 'granted';

}

/* ─────────────────────────────────────────────────────────────
   FCM INIT
───────────────────────────────────────────────────────────── */

export async function initializeFCM(onMessageCallback) {
    const authToken = await storage.getItem('token');
    if (!authToken) return false;

    if (Platform.OS === "web") {
        await requestWebNotificationPermission();
        console.log("⚠️ [FCM] Push skipped on web — using browser notifications");
        return false;
    }

    // Channels + permission are needed for local notifications too, so set
    // them up before the physical-device check below.
    await setupChannelsAndPermission();

    if (!Device.isDevice) {
        console.warn('⚠️ [FCM] Push notifications only work on physical devices');
        return false;
    }

    const { status: finalStatus } = await Notifications.getPermissionsAsync();
    if (finalStatus !== 'granted') {
        console.warn('⚠️ [FCM] Notification permission denied');
        return false;
    }

    // ── PUSH TOKEN (forced at login so this phone is bound to this user)
    await registerPushToken({ force: true });

    // ── LISTENER
    if (onMessageCallback && Notifications) {
        Notifications.addNotificationReceivedListener(onMessageCallback);
    }

    console.log('✅ [FCM] Notifications initialized');
    return true;
}

/* ─────────────────────────────────────────────────────────────
   PUSH TOKEN REGISTRATION (with retries)
   Called at login and every time the app comes back to the foreground,
   so the server always has this phone's current token — before, it was
   sent once, and if that one attempt failed (slow network right after
   install, app closed too quickly) the server had no token and could not
   push calls until something else happened to re-register it.
───────────────────────────────────────────────────────────── */

export async function registerPushToken({ force = false } = {}) {
    if (!Notifications || Platform.OS === 'web' || !Device.isDevice) return false;
    // Android registers its native FCM token: the server then sends data
    // messages and the app draws the call notification itself, with
    // Accept / Decline buttons, even when the app is closed.
    for (let attempt = 1; attempt <= 3; attempt++) {
        const res = await registerForPush({ force: force || attempt > 1 });
        if (res?.ok) return true;
        if (res?.reason === 'permission' || res?.reason === 'not_device') return false;
        console.warn(`⚠️ [FCM] Push registration attempt ${attempt} failed:`, res?.reason, res?.error || '');
        await new Promise((r) => setTimeout(r, attempt * 3000));
    }
    console.warn('❌ [FCM] Could not register push token with the server');
    return false;
}

// Create the Android channels as soon as the app starts (no permission
// needed). Pushes sent to a channel that doesn't exist yet are dropped.
export async function setupNotificationChannels() {
    if (!Notifications || Platform.OS !== 'android') return;
    await setupNotificationInfrastructure();
}

/* ─────────────────────────────────────────────────────────────
   UNREGISTER TOKEN
───────────────────────────────────────────────────────────── */

export async function unregisterFCMToken() {
    // Called on logout, before the tokens are cleared, so this phone stops
    // ringing for the account that logged out.
    try {
        await unregisterForPush();
    } catch (e) {
        console.warn('⚠️ [FCM] Unregister failed:', e?.message);
    }
    await storage.removeItem('fcm_token');
    return true;
}
