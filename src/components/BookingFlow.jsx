// Book the tutor a student selected from the AI recommendations.
// The tutor id from the match (match.tutor_id = tutor's user id) is kept for the whole
// flow, so the request always goes to exactly that tutor. Only slots the server
// reports as free are shown, and the server re-checks the slot when submitting.
import { Calendar, CheckCircle, GraduationCap, Languages, MessageSquare, Star, X } from 'lucide-react-native';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Modal, Platform, SafeAreaView, ScrollView, StyleSheet, TouchableOpacity, View } from 'react-native';
import { Avatar, Button, Card, Pill, Text, colors } from '../theme';
import { api } from '../utils/auth';
import { Banner, Chip, Field, KeyboardSafe, Label } from './shared';

const DAY_FMT = { weekday: 'short', day: 'numeric', month: 'short' };

export default function BookingFlow({ match, onClose, onBooked, onMessage }) {
    const tutorId = match?.tutor_id;
    const [info, setInfo] = useState(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');
    const [subject, setSubject] = useState('');
    const [topic, setTopic] = useState('');
    const [duration, setDuration] = useState(60);
    const [mode, setMode] = useState('online');
    const [slots, setSlots] = useState({});
    const [slotsLoading, setSlotsLoading] = useState(false);
    const [day, setDay] = useState(null);
    const [slot, setSlot] = useState(null);
    const [requirements, setRequirements] = useState('');
    const [step, setStep] = useState('form');          // form | review | done
    const [submitting, setSubmitting] = useState(false);
    const [booking, setBooking] = useState(null);

    useEffect(() => {
        let alive = true;
        (async () => {
            try {
                const d = await api(`/api/bookings/tutor/${tutorId}/info`);
                if (!alive) return;
                setInfo(d);
                if (d.subjects?.length === 1) setSubject(d.subjects[0]);
                const durations = d.durations || [60];
                const min = parseInt(d.min_session_length, 10);
                setDuration(durations.includes(60) && !(min > 60) ? 60 : durations.find((x) => !min || x >= min) || durations[0]);
                if (d.modality === 'in_person') setMode('in_person');
            } catch (e) { if (alive) setError(e.message); }
            finally { if (alive) setLoading(false); }
        })();
        return () => { alive = false; };
    }, [tutorId]);

    const loadSlots = useCallback(async () => {
        if (!info) return;
        setSlotsLoading(true); setSlot(null);
        try {
            const d = await api(`/api/availability/tutor/${tutorId}/slots`, { query: { duration, days: 21 } });
            setSlots(d.slots || {});
            const first = Object.keys(d.slots || {})[0] || null;
            setDay((cur) => (cur && d.slots?.[cur] ? cur : first));
        } catch (e) { setError(e.message); }
        finally { setSlotsLoading(false); }
    }, [info, tutorId, duration]);

    useEffect(() => { loadSlots(); }, [loadSlots]);

    const days = useMemo(() => Object.keys(slots), [slots]);
    const minLen = parseInt(info?.min_session_length, 10) || 0;
    const canReview = subject && slot && duration;
    const price = info?.hourly_rate ? Math.round(info.hourly_rate * duration / 60) : null;

    const submit = async () => {
        setSubmitting(true); setError('');
        try {
            const d = await api('/api/bookings', {
                method: 'POST',
                body: { tutor_user_id: tutorId, subject, topic: topic.trim() || undefined, start_at: slot.start_at,
                        duration_minutes: duration, mode, requirements: requirements.trim() || undefined,
                        match_score: typeof match?.match_score === 'number' ? match.match_score : undefined },
            });
            setBooking(d.booking); setStep('done');
            onBooked?.(d.booking);
        } catch (e) {
            setError(e.message);
            if (e.status === 409) { setStep('form'); loadSlots(); }   // slot was taken meanwhile
        } finally { setSubmitting(false); }
    };

    const body = () => {
        if (loading) return <ActivityIndicator style={{ marginTop: 40 }} color={colors.primary} />;
        if (!info) return <Banner tone="danger" title="Could not load this tutor" text={error} />;
        if (step === 'done' && booking) {
            return (
                <Card style={{ alignItems: 'center' }}>
                    <CheckCircle size={40} color={colors.success} />
                    <Text style={st.doneTitle}>{booking.status === 'pending' ? 'Request sent' : 'Session booked'}</Text>
                    <Text style={st.doneText}>
                        {booking.status === 'pending'
                            ? `${info.name} will confirm or decline. You'll get a notification either way.`
                            : 'Your session is confirmed.'}
                    </Text>
                    <Pill label={`Ref ${booking.reference}`} tone="primary" style={{ marginTop: 10 }} />
                    <Text style={st.doneMeta}>{booking.subject} · {booking.local_date} {booking.local_time} ({booking.timezone})</Text>
                    <View style={[st.row, { marginTop: 16, alignSelf: 'stretch' }]}>
                        {onMessage ? <Button label="Message tutor" variant="soft" icon={MessageSquare} onPress={() => onMessage(info)} style={{ flex: 1 }} /> : null}
                        <Button label="Done" onPress={onClose} style={{ flex: 1 }} />
                    </View>
                </Card>
            );
        }
        return (
            <>
                <Card>
                    <View style={st.tutorTop}>
                        <Avatar name={info.name} size={52} />
                        <View style={{ flex: 1 }}>
                            <Text style={st.tutorName}>{info.name}</Text>
                            <Text style={st.muted}>
                                {info.years_experience ? `${info.years_experience} yrs experience · ` : ''}
                                {info.hourly_rate ? `${info.currency} ${info.hourly_rate}/hr` : 'Rate on request'}
                            </Text>
                        </View>
                        {typeof match?.match_score === 'number' ? <Pill label={`${match.match_score}% match`} tone="success" /> : null}
                    </View>
                    <View style={st.facts}>
                        <Fact icon={GraduationCap} text={[info.qualifications?.education, ...(info.qualifications?.certifications || [])].filter(Boolean).join(', ') || 'Qualifications not listed'} />
                        <Fact icon={Languages} text={(info.languages || []).join(', ') || 'Languages not listed'} />
                        <Fact icon={Star} text={info.total_sessions ? `${info.rating?.toFixed?.(1) ?? info.rating} rating · ${info.total_sessions} sessions` : 'New tutor — no reviews yet'} />
                        <Fact icon={Calendar} text={info.modality === 'hybrid' ? 'Online or in person' : info.modality === 'in_person' ? `In person${info.location ? ` · ${info.location}` : ''}` : 'Online'} />
                    </View>
                </Card>

                {error ? <Banner tone="danger" title="Something needs attention" text={error} onClose={() => setError('')} /> : null}

                {step === 'form' ? (
                    <Card>
                        <Label>Subject</Label>
                        <View style={st.wrap}>
                            {(info.subjects || []).map((x) => <Chip key={x} label={x} active={subject === x} onPress={() => setSubject(x)} />)}
                        </View>
                        <Label>Topic (optional)</Label>
                        <Field value={topic} onChangeText={setTopic} placeholder="e.g. Quadratic equations" maxLength={200} />

                        <Label>Session length</Label>
                        <View style={st.wrap}>
                            {(info.durations || [60]).map((d) => (
                                <Chip key={d} label={`${d} min`} active={duration === d} disabled={minLen > d} onPress={() => setDuration(d)} />
                            ))}
                        </View>

                        {info.modality === 'hybrid' ? (
                            <>
                                <Label>Format</Label>
                                <View style={st.wrap}>
                                    <Chip label="Online" active={mode === 'online'} onPress={() => setMode('online')} />
                                    <Chip label="In person" active={mode === 'in_person'} onPress={() => setMode('in_person')} />
                                </View>
                            </>
                        ) : null}
                        {mode === 'in_person' ? (
                            <Text style={st.inPersonNote}>
                                In person{info.location ? ` in ${info.location}` : ''}. Agree the exact place with your tutor in chat once the session starts.
                            </Text>
                        ) : null}

                        <Label>Date</Label>
                        {slotsLoading ? <ActivityIndicator color={colors.primary} /> : days.length === 0 ? (
                            <Banner tone="warning" title="No free times in the next 3 weeks"
                                text={info.has_availability ? 'Try a shorter session, or message the tutor.' : `${info.name} hasn't published availability yet. You can message them to arrange a time.`} />
                        ) : (
                            <ScrollView horizontal showsHorizontalScrollIndicator={false}>
                                {days.map((d) => (
                                    <Chip key={d} label={new Date(`${d}T12:00:00`).toLocaleDateString([], DAY_FMT)}
                                        sub={`${slots[d].length} times`} active={day === d} onPress={() => { setDay(d); setSlot(null); }} />
                                ))}
                            </ScrollView>
                        )}
                        {day && slots[day] ? (
                            <>
                                <Label>Time ({info.timezone})</Label>
                                <View style={st.wrap}>
                                    {slots[day].map((x) => (
                                        <Chip key={x.start_at} label={x.local_time} active={slot?.start_at === x.start_at} onPress={() => setSlot(x)} />
                                    ))}
                                </View>
                            </>
                        ) : null}

                        <Label>Anything the tutor should know? (optional)</Label>
                        <Field value={requirements} onChangeText={setRequirements} multiline maxLength={2000}
                            placeholder="Your level, exam date, what you find difficult…" />

                        <Button label="Review booking" disabled={!canReview} onPress={() => setStep('review')} style={{ marginTop: 16 }} />
                    </Card>
                ) : (
                    <Card>
                        <Text style={st.reviewTitle}>Check your booking</Text>
                        <Row k="Tutor" v={info.name} />
                        <Row k="Subject" v={subject + (topic ? ` — ${topic}` : '')} />
                        <Row k="When" v={`${new Date(`${day}T12:00:00`).toLocaleDateString([], DAY_FMT)}, ${slot.local_time} (${info.timezone})`} />
                        <Row k="Length" v={`${duration} minutes`} />
                        <Row k="Format" v={mode === 'in_person' ? 'In person' : 'Online'} />
                        {price ? <Row k="Estimated cost" v={`${info.currency} ${price}`} /> : null}
                        {requirements ? <Row k="Notes" v={requirements} /> : null}
                        {info.requires_approval ? <Banner tone="info" text="The tutor confirms each request. The time is held for you while they decide." /> : null}
                        <View style={st.row}>
                            <Button label="Back" variant="outline" onPress={() => setStep('form')} style={{ flex: 1 }} />
                            <Button label="Send request" loading={submitting} onPress={submit} style={{ flex: 1 }} />
                        </View>
                    </Card>
                )}
            </>
        );
    };

    return (
        <Modal visible animationType="slide" onRequestClose={onClose} statusBarTranslucent>
            <SafeAreaView style={st.screen}>
                <View style={st.head}>
                    <Text style={st.headTitle}>Book a session</Text>
                    <TouchableOpacity onPress={onClose} hitSlop={10} accessibilityLabel="Close"><X size={20} color={colors.text} /></TouchableOpacity>
                </View>
                <KeyboardSafe>
                    <ScrollView contentContainerStyle={st.content} keyboardShouldPersistTaps="handled">{body()}</ScrollView>
                </KeyboardSafe>
            </SafeAreaView>
        </Modal>
    );
}

const Fact = ({ icon: Icon, text }) => (
    <View style={st.fact}><Icon size={15} color={colors.primary} /><Text style={st.factText} numberOfLines={2}>{text}</Text></View>
);
const Row = ({ k, v }) => (
    <View style={st.kv}><Text style={st.k}>{k}</Text><Text style={st.v}>{v}</Text></View>
);

const st = StyleSheet.create({
    inPersonNote: { fontSize: 13, color: colors.textMuted, marginTop: 6, lineHeight: 18 },
    screen: { flex: 1, backgroundColor: colors.bg, paddingTop: Platform.OS === 'android' ? 24 : 0 },
    head: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: 16, backgroundColor: colors.surface,
        borderBottomWidth: 1, borderBottomColor: colors.border },
    headTitle: { fontSize: 17, fontWeight: '700', color: colors.text },
    content: { padding: 14, width: '100%', maxWidth: 760, alignSelf: 'center', paddingBottom: 40 },
    tutorTop: { flexDirection: 'row', alignItems: 'center', gap: 12 },
    tutorName: { fontSize: 17, fontWeight: '700', color: colors.text },
    muted: { fontSize: 13, color: colors.textMuted, marginTop: 2 },
    facts: { marginTop: 12, gap: 8 },
    fact: { flexDirection: 'row', alignItems: 'center', gap: 8 },
    factText: { fontSize: 13, color: colors.text, flex: 1 },
    wrap: { flexDirection: 'row', flexWrap: 'wrap' },
    row: { flexDirection: 'row', gap: 10, marginTop: 14 },
    reviewTitle: { fontSize: 16, fontWeight: '700', color: colors.text, marginBottom: 8 },
    kv: { flexDirection: 'row', paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: colors.tile, gap: 12 },
    k: { width: 110, fontSize: 13, color: colors.textMuted },
    v: { flex: 1, fontSize: 14, color: colors.text, fontWeight: '600' },
    doneTitle: { fontSize: 19, fontWeight: '800', color: colors.text, marginTop: 10 },
    doneText: { fontSize: 14, color: colors.textMuted, textAlign: 'center', marginTop: 6 },
    doneMeta: { fontSize: 13, color: colors.text, marginTop: 10 },
});
