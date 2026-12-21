// "My bookings" for students and the booking dashboard for tutors.
// Both read GET /api/bookings/mine (the server decides the view from the role), so
// a status change made by one side shows up for the other on the next load or
// as soon as a booking notification arrives over the socket.
import { CalendarClock, CheckCircle, CreditCard, RefreshCw, Star, XCircle } from 'lucide-react-native';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { Button, Card, EmptyState, PAGE_WIDTH, Text, colors } from '../theme';
import { api } from '../utils/auth';
import { TutorRatingModal } from './AITutorMatch';
import MockPayment from './MockPayment';
import { Banner, Chip, ConfirmDialog, StatusPill, fmtDateTime } from './shared';

const TABS = {
    student: [['upcoming', 'Upcoming'], ['pending', 'Pending'], ['confirmed', 'Confirmed'], ['completed', 'Completed'],
              ['rejected', 'Declined'], ['cancelled', 'Cancelled']],
    tutor: [['pending', 'Requests'], ['upcoming', 'Upcoming'], ['completed', 'Completed'], ['rejected', 'Declined'],
            ['cancelled', 'Cancelled']],
};

export default function MyBookings({ role = 'student', socket, onOpenAvailability }) {
    const tabs = TABS[role] || TABS.student;
    const [tab, setTab] = useState(tabs[0][0]);
    const [data, setData] = useState({ bookings: [], counts: {} });
    const [loading, setLoading] = useState(true);
    const [refreshing, setRefreshing] = useState(false);
    const [error, setError] = useState('');
    const [notice, setNotice] = useState(null);
    const [dialog, setDialog] = useState(null);      // { kind: 'cancel'|'reject', booking }
    const [reason, setReason] = useState('');
    const [busy, setBusy] = useState(null);
    const [rateTarget, setRateTarget] = useState(null);  // completed booking being rated
    const [payTarget, setPayTarget] = useState(null);    // confirmed booking being paid (mock)

    const load = useCallback(async (silent) => {
        if (!silent) setLoading(true);
        setError('');
        try { setData(await api('/api/bookings/mine', { query: { status: tab } })); }
        catch (e) { setError(e.message); }
        finally { setLoading(false); setRefreshing(false); }
    }, [tab]);

    useEffect(() => { load(); }, [load]);
    useEffect(() => {
        if (!socket) return undefined;
        const onNote = (n) => { if (String(n?.kind || '').startsWith('booking_') || n?.kind === 'chat_reopened') load(true); };
        socket.on('notification', onNote);
        return () => socket.off('notification', onNote);
    }, [socket, load]);

    const act = async (booking, action, body) => {
        setBusy(`${booking.id}:${action}`); setError('');
        try {
            await api(`/api/bookings/${booking.id}/${action}`, { method: 'POST', body: body || {} });
            setNotice({ accept: 'Booking confirmed.', reject: 'Request declined.', cancel: 'Booking cancelled.',
                        complete: 'Session marked as completed.' }[action]);
            setDialog(null); setReason('');
            load(true);
        } catch (e) {
            if (dialog) setDialog({ ...dialog, error: e.message }); else setError(e.message);
        } finally { setBusy(null); }
    };

    const partnerOf = (b) => (role === 'tutor' ? b.student : b.tutor);
    const counts = data.counts || {};

    return (
        <ScrollView contentContainerStyle={st.page}
            refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); load(true); }} />}>
            <View style={st.titleRow}>
                <Text style={st.title}>{role === 'tutor' ? 'Bookings' : 'My bookings'}</Text>
                {role === 'tutor' && onOpenAvailability ? (
                    <Button label="Availability" variant="soft" icon={CalendarClock} onPress={onOpenAvailability} />
                ) : null}
            </View>
            <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginBottom: 6 }}>
                {tabs.map(([k, label]) => (
                    <Chip key={k} label={counts[k] != null ? `${label} (${counts[k]})` : label} active={tab === k} onPress={() => setTab(k)} />
                ))}
            </ScrollView>
            {notice ? <Banner tone="success" text={notice} onClose={() => setNotice(null)} /> : null}
            {error ? <Banner tone="danger" title="Something went wrong" text={error} onClose={() => setError('')} /> : null}

            {loading ? <ActivityIndicator color={colors.primary} style={{ marginTop: 30 }} /> : data.bookings.length === 0 ? (
                <EmptyState icon={CalendarClock} title="Nothing here yet"
                    text={role === 'tutor' ? 'Booking requests from students appear here.' : 'Pick a tutor from your AI matches to book a session.'}
                    action={<Button label="Refresh" variant="soft" icon={RefreshCw} onPress={() => load()} />} />
            ) : data.bookings.map((b) => {
                const p = partnerOf(b);
                return (
                    <Card key={b.id}>
                        <View style={st.top}>
                            <View style={{ flex: 1 }}>
                                <Text style={st.subject}>{b.subject}{b.topic ? ` · ${b.topic}` : ''}</Text>
                                <Text style={st.meta}>{role === 'tutor' ? 'Student' : 'Tutor'}: {p?.name}{role === 'tutor' && p?.grade ? ` (${p.grade})` : ''}</Text>
                            </View>
                            <StatusPill value={b.status} />
                        </View>
                        <Text style={st.when}>{fmtDateTime(b.start_at)} · {b.duration_minutes} min · {b.mode === 'in_person' ? 'In person' : 'Online'}</Text>
                        <Text style={st.ref}>Ref {b.reference}{b.timezone ? ` · tutor time ${b.local_time} (${b.timezone})` : ''}</Text>
                        {b.requirements ? <Text style={st.notes}>“{b.requirements}”</Text> : null}
                        {b.status_reason ? <Text style={st.reason}>Reason: {b.status_reason}</Text> : null}
                        {['confirmed', 'completed'].includes(b.status) ? (
                            <Text style={[st.payLine, b.payment?.status === 'paid' ? st.payPaid : st.payDue]}>
                                {b.payment?.status === 'paid'
                                    ? `✓ Paid (test payment) · chat opens at session time`
                                    : role === 'student'
                                        ? 'Awaiting payment · pay so chat opens at session time'
                                        : 'Awaiting student payment'}
                            </Text>
                        ) : null}
                        <View style={st.actions}>
                            {role === 'tutor' && b.status === 'pending' ? (
                                <>
                                    <Button label="Decline" variant="outline" icon={XCircle} style={{ flex: 1 }}
                                        onPress={() => { setReason(''); setDialog({ kind: 'reject', booking: b }); }} />
                                    <Button label="Accept" variant="success" icon={CheckCircle} style={{ flex: 1 }}
                                        loading={busy === `${b.id}:accept`} onPress={() => act(b, 'accept')} />
                                </>
                            ) : null}
                            {role === 'tutor' && b.status === 'confirmed' && new Date(b.start_at) <= new Date() ? (
                                <Button label="Mark completed" variant="soft" style={{ flex: 1 }} loading={busy === `${b.id}:complete`}
                                    onPress={() => act(b, 'complete')} />
                            ) : null}
                            {role === 'student' && b.can_pay ? (
                                <Button label="Pay now (test)" icon={CreditCard} style={{ flex: 1 }}
                                    onPress={() => setPayTarget(b)} />
                            ) : null}
                            {role === 'student' && b.can_rate ? (
                                <Button label="Rate lesson" variant="soft" icon={Star} style={{ flex: 1 }}
                                    onPress={() => setRateTarget(b)} />
                            ) : null}
                            {role === 'student' && b.status === 'completed' && b.rated ? (
                                <Text style={st.rated}>✓ You rated this lesson</Text>
                            ) : null}
                            {b.can_cancel ? (
                                <Button label="Cancel booking" variant="ghost" style={{ flex: 1 }}
                                    onPress={() => { setReason(''); setDialog({ kind: 'cancel', booking: b }); }} />
                            ) : null}
                        </View>
                    </Card>
                );
            })}

            <ConfirmDialog visible={!!dialog}
                title={dialog?.kind === 'reject' ? 'Decline this request?' : 'Cancel this booking?'}
                message={dialog?.kind === 'reject'
                    ? 'The student will be told the request was declined. The time becomes available again.'
                    : role === 'student' && dialog?.booking?.status === 'confirmed'
                        ? 'Confirmed sessions can only be cancelled with enough notice. The tutor will be notified.'
                        : 'The other person will be notified and the time becomes available again.'}
                confirmLabel={dialog?.kind === 'reject' ? 'Decline' : 'Cancel booking'} danger
                reason={reason} onReason={setReason}
                reasonRequired={role === 'tutor' && dialog?.kind === 'cancel' && dialog?.booking?.status === 'confirmed'}
                reasonPlaceholder={role === 'tutor' ? 'Reason (shown to the student)' : 'Reason (optional)'}
                busy={!!busy} error={dialog?.error}
                onClose={() => setDialog(null)}
                onConfirm={() => act(dialog.booking, dialog.kind, { reason: reason.trim() || undefined })} />
            {payTarget && (
                <MockPayment booking={payTarget} onClose={() => { setPayTarget(null); load(true); }}
                    onPaid={() => { setNotice('Payment complete. Chat with your tutor opens when the session starts.'); load(true); }} />
            )}
            {rateTarget && (
                <TutorRatingModal visible tutorId={rateTarget.tutor?.id} tutorName={rateTarget.tutor?.name}
                    bookingId={rateTarget.id}
                    onClose={() => setRateTarget(null)}
                    onSubmit={() => load()} />
            )}
        </ScrollView>
    );
}

const st = StyleSheet.create({
    rated: { flex: 1, alignSelf: 'center', fontSize: 13, color: colors.textMuted },
    payLine: { fontSize: 13, fontWeight: '600', marginTop: 6 },
    payPaid: { color: colors.success },
    payDue: { color: '#B45309' },
    page: { padding: 14, width: '100%', maxWidth: PAGE_WIDTH, alignSelf: 'center', paddingBottom: 40 },
    titleRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 },
    title: { fontSize: 22, fontWeight: '800', color: colors.text },
    top: { flexDirection: 'row', alignItems: 'flex-start', gap: 10 },
    subject: { fontSize: 16, fontWeight: '700', color: colors.text },
    meta: { fontSize: 13, color: colors.textMuted, marginTop: 2 },
    when: { fontSize: 14, color: colors.text, marginTop: 10, fontWeight: '600' },
    ref: { fontSize: 12, color: colors.textSubtle, marginTop: 4 },
    notes: { fontSize: 13, color: colors.textMuted, marginTop: 8, fontStyle: 'italic' },
    reason: { fontSize: 13, color: colors.danger, marginTop: 6 },
    actions: { flexDirection: 'row', gap: 8, marginTop: 12, flexWrap: 'wrap' },
});
