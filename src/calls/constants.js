// Shared identifiers for the call notification system.
// CALL_CHANNEL / CALL_CATEGORY / action ids must match push.py on the server.

export const CALL_CATEGORY = 'incoming_call';
export const ACTION_ACCEPT = 'call_accept';
export const ACTION_DECLINE = 'call_decline';

// Android can't change a channel's sound/importance after it exists, so the
// channel id is versioned. Old ids are deleted on startup.
export const CHANNELS = {
    CALLS: 'incoming_calls_v5',
    MISSED_CALLS: 'missed_calls',
    MESSAGES: 'messages',
    GENERAL: 'general',
};
export const OBSOLETE_CHANNELS = ['calls', 'incoming_calls', 'incoming_calls_v2', 'incoming_calls_v3', 'incoming_calls_v4'];

// File name of the bundled ringtone — it must be listed under the
// expo-notifications plugin "sounds" option in app.json (see README).
export const CALL_SOUND = 'ringtone.wav';

export const BACKGROUND_TASK = 'EDUCONNECT_CALL_NOTIFICATIONS';
export const PUSH_TOKEN_KEY = 'push_device_token';
export const LEGACY_PUSH_TOKEN_KEY = 'fcm_token';

// Fallback only — the server decides when a call stops ringing.
export const LOCAL_RING_FALLBACK_MS = 60_000;
