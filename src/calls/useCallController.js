// One place that decides what to do with an incoming call, whichever way it
// arrives (socket, push while the app is open, notification tap / button,
// or "is anything ringing for me?" when the app comes back to the foreground).
// The server is the source of truth: Accept only succeeds while the call is
// still ringing there.
import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, AppState, Platform } from 'react-native';
import { callApi } from './callApi';
import {
    consumeLaunchResponse, dismissCallNotifications, ensurePermission, onCallNotificationEvent,
    openNotificationSettings, presentLocalCallNotification, registerForPush,
    setupNotificationInfrastructure, showBrowserCallNotification,
} from './callNotifications';
import { isInCall } from './callState';
import { LOCAL_RING_FALLBACK_MS } from './constants';
import { normalizeCall } from './payload';
import { playRingtone, stopRingtone } from './ringtone';

const TAG = '[CALLS]';
const log = (...a) => console.log(TAG, ...a);
const isWeb = Platform.OS === 'web';
const appVisible = () => (isWeb ? typeof document === 'undefined' || !document.hidden : AppState.currentState === 'active');

const GONE_TEXT = {
    cancelled: 'Missed call',
    missed: 'Missed call',
    no_answer: 'Missed call',
    caller_disconnected: 'Missed call',
    accepted: 'Answered on another device',
    declined: 'Declined on another device',
};

export function useCallController({ socket, enabled, onAccepted, onToast, onOpenConversation, onOpenChat }) {
    const [incomingCall, setIncomingCall] = useState(null);
    const [phase, setPhase] = useState('idle');          // idle | ringing | accepting
    const incomingRef = useRef(null);
    const phaseRef = useRef('idle');
    const handled = useRef(new Map());                   // callId → outcome (never ring again)
    const fallbackTimer = useRef(null);
    const cb = useRef({});
    cb.current = { onAccepted, onToast, onOpenConversation, onOpenChat };

    const setPhaseBoth = (p) => { phaseRef.current = p; setPhase(p); };

    const markHandled = (callId, outcome) => {
        handled.current.set(callId, outcome);
        if (handled.current.size > 100) handled.current.delete(handled.current.keys().next().value);
    };

    const clear = useCallback((callId) => {
        if (callId && incomingRef.current?.callId !== callId) return;
        clearTimeout(fallbackTimer.current);
        stopRingtone();
        incomingRef.current = null;
        setIncomingCall(null);
        setPhaseBoth('idle');
    }, []);

    // ── show the in-app incoming-call screen ────────────────────────────────
    const show = useCallback((raw, source) => {
        const call = normalizeCall(raw);
        if (!call.callId) return;
        if (handled.current.has(call.callId)) { log('ignore', source, call.callId, '— already', handled.current.get(call.callId)); return; }
        if (incomingRef.current?.callId === call.callId) return;          // duplicate (socket + push)
        if (isInCall()) { log('ignore', source, call.callId, '— already in a call'); return; }
        if (!isWeb && !appVisible()) { log('app in background — system notification handles', call.callId); return; }

        log('incoming call', source, call.callId, 'from', call.callerName);
        incomingRef.current = call;
        setIncomingCall(call);
        setPhaseBoth('ringing');
        playRingtone();
        if (!isWeb) dismissCallNotifications(call.callId);              // in-app screen takes over
        if (isWeb && !appVisible()) showBrowserCallNotification(call);

        clearTimeout(fallbackTimer.current);
        fallbackTimer.current = setTimeout(async () => {
            if (incomingRef.current?.callId !== call.callId || phaseRef.current !== 'ringing') return;
            const res = await callApi.status(call.callId);
            if (!res.ok || !res.data?.call?.isRinging) {
                markHandled(call.callId, 'timeout');
                clear(call.callId);
                cb.current.onToast?.({ kind: 'call', title: 'Missed call', body: `from ${call.callerName}` });
            }
        }, LOCAL_RING_FALLBACK_MS);
    }, [clear]);

    // ── accept ──────────────────────────────────────────────────────────────
    const accept = useCallback(async (callArg) => {
        const call = callArg ? normalizeCall(callArg) : incomingRef.current;
        if (!call?.callId) return;
        if (handled.current.get(call.callId) === 'accepted') return;
        if (phaseRef.current === 'accepting' && incomingRef.current?.callId === call.callId) return;

        stopRingtone();
        dismissCallNotifications(call.callId);
        incomingRef.current = call;
        setIncomingCall(call);
        setPhaseBoth('accepting');                                       // screen shows "Connecting…"

        if (call.test) {
            markHandled(call.callId, 'accepted');
            clear(call.callId);
            cb.current.onToast?.({ kind: 'call', title: 'Test call: Accept works', body: 'The notification buttons are working.' });
            return;
        }

        log('accepting', call.callId);
        const res = await callApi.accept(call.callId, { retries: 2 });
        if (res.ok) {
            markHandled(call.callId, 'accepted');
            clear(call.callId);
            const server = res.data?.call || {};
            cb.current.onAccepted?.({
                ...call,
                callerId: server.callerId ?? call.callerId,
                callerName: server.callerName || call.callerName,
                callerRole: server.callerRole || call.callerRole,
            });
            return;
        }
        if (res.status === 0) {
            // Network problem — the call may still be ringing, let them try again.
            setPhaseBoth('ringing');
            cb.current.onToast?.({ kind: 'call', title: "Couldn't connect", body: 'Check your connection and tap Accept again.' });
            return;
        }
        markHandled(call.callId, 'failed');
        clear(call.callId);
        const status = res.data?.call?.status;
        cb.current.onToast?.({
            kind: 'call',
            title: status === 'accepted' ? 'Answered on another device' : 'Call no longer available',
            body: status === 'accepted' ? '' : `${call.callerName} is no longer calling`,
        });
    }, [clear]);

    // ── decline ─────────────────────────────────────────────────────────────
    const decline = useCallback(async (callArg) => {
        const call = callArg ? normalizeCall(callArg) : incomingRef.current;
        if (!call?.callId || handled.current.has(call.callId)) return;
        markHandled(call.callId, 'declined');
        clear(call.callId);
        dismissCallNotifications(call.callId);
        if (call.test) return;
        log('declining', call.callId);
        const res = await callApi.decline(call.callId, { retries: 2 });
        if (!res.ok && res.status === 0 && socket?.connected) {
            socket.emit('call_declined', { meetingId: call.callId });   // HTTP failed; try the socket
        }
    }, [clear, socket]);

    // ── notification tapped (not a button) ──────────────────────────────────
    const openFromNotification = useCallback(async (call) => {
        if (call.test) { show(call, 'tap'); return; }
        const res = await callApi.status(call.callId);
        if (res.ok && res.data?.call?.isRinging) {
            show({ ...call, ...res.data.call }, 'tap');
        } else if (res.ok) {
            markHandled(call.callId, res.data?.call?.status || 'over');
            dismissCallNotifications(call.callId);
            cb.current.onToast?.({ kind: 'call', title: 'Missed call', body: `from ${call.callerName}` });
            cb.current.onOpenChat?.();
        } else {
            show(call, 'tap');     // offline: show it; Accept is still verified by the server
        }
    }, [show]);

    // ── the call stopped ringing (answered/declined elsewhere, cancelled, missed) ─
    const handleGone = useCallback((callId, status) => {
        if (!callId) return;
        dismissCallNotifications(callId);
        const cur = incomingRef.current;
        if (!cur || cur.callId !== callId || phaseRef.current === 'accepting') return;
        log('call no longer ringing', callId, status);
        markHandled(callId, status || 'gone');
        clear(callId);
        const title = GONE_TEXT[status] || 'Missed call';
        cb.current.onToast?.({ kind: 'call', title, body: title === 'Missed call' ? `from ${cur.callerName}` : '' });
    }, [clear]);

    // ── notification events (buttons, taps, pushes while open) ──────────────
    useEffect(() => {
        if (!enabled) return undefined;
        const unsubscribe = onCallNotificationEvent((ev) => {
            switch (ev.kind) {
                case 'incoming': show(ev.call, ev.source || 'push'); break;
                case 'cancelled': handleGone(ev.callId, ev.reason); break;
                case 'response':
                    if (ev.action === 'accept') accept(ev.call);
                    else if (ev.action === 'decline') decline(ev.call);
                    else openFromNotification(ev.call);
                    break;
                case 'open-message': cb.current.onOpenConversation?.(ev.conversationId); break;
                case 'open-missed': cb.current.onOpenChat?.(); break;
                default: break;
            }
        });
        consumeLaunchResponse();       // app was launched by tapping a notification / Accept
        return unsubscribe;
    }, [enabled, show, handleGone, accept, decline, openFromNotification]);

    // ── socket events ───────────────────────────────────────────────────────
    useEffect(() => {
        if (!socket) return undefined;
        const onIncoming = (d) => show(d, 'socket');
        const onState = (v = {}) => { if (v.status && v.status !== 'ringing') handleGone(v.callId, v.status === 'missed' ? v.reason : v.status); };
        const onEnded = (d = {}) => handleGone(d.callId || d.meetingId, d.reason || 'cancelled');
        socket.on('incoming_video_call', onIncoming);
        socket.on('call_state', onState);
        socket.on('call_ended', onEnded);
        return () => {
            socket.off('incoming_video_call', onIncoming);
            socket.off('call_state', onState);
            socket.off('call_ended', onEnded);
        };
    }, [socket, show, handleGone]);

    // ── permission, push registration, catch-up on foreground ───────────────
    const syncPending = useCallback(async () => {
        const res = await callApi.pending();
        if (res.ok && res.data?.call) show(res.data.call, 'sync');
    }, [show]);

    const [permission, setPermission] = useState(null);
    useEffect(() => {
        if (!enabled) return undefined;
        let cancelled = false;
        (async () => {
            await setupNotificationInfrastructure();
            const perm = await ensurePermission({ ask: true });
            if (cancelled) return;
            setPermission(perm);
            if (perm.granted) registerForPush({ force: true });      // login: bind this phone to this user
            else if (!isWeb) {
                Alert.alert(
                    'Turn on notifications',
                    'EduConnect needs notifications to ring when someone calls you while the app is closed.',
                    perm.canAskAgain
                        ? [{ text: 'Not now', style: 'cancel' }]
                        : [{ text: 'Not now', style: 'cancel' }, { text: 'Open settings', onPress: openNotificationSettings }],
                );
            }
            syncPending();
        })();

        const sub = AppState.addEventListener('change', (state) => {
            const cur = incomingRef.current;
            if (state === 'active') {
                syncPending();
                registerForPush();
            } else if (state === 'background' && cur && phaseRef.current === 'ringing' && !isWeb) {
                // Leaving the app while it rings → hand over to a system notification with buttons.
                log('app backgrounded while ringing — moving call to a notification', cur.callId);
                stopRingtone();
                incomingRef.current = null;
                setIncomingCall(null);
                setPhaseBoth('idle');
                presentLocalCallNotification(cur);
            }
        });
        return () => { cancelled = true; sub?.remove?.(); };
    }, [enabled, syncPending]);

    // logged out → drop any ringing screen
    useEffect(() => { if (!enabled) clear(); }, [enabled, clear]);

    return { incomingCall, phase, accept, decline, permission };
}
