/**
 * CourseChat.jsx
 * "Ask AI" for courses. Same experience and rules as the tutor-matching chat: the student describes
 * what they want to learn, the assistant asks at most one question at a time, and results come back
 * as course cards inside the chat. Every course shown is a real, published course from the backend
 * (/api/course-chat/...); the AI only reads the student's messages.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
    ActivityIndicator, KeyboardAvoidingView, Modal, Platform, SafeAreaView, ScrollView,
    StyleSheet, TextInput, TouchableOpacity, View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import {
    AlertCircle, BookOpen, CheckCircle, Clock, Download, Plus, Send, Sparkles, Star, TrendingUp, Users, X,
} from 'lucide-react-native';
import { colors, font, radius, Text, tones } from '../theme';
import { API_URL } from '../utils/config';
import { storage } from '../utils/storage';

const price = (p) => (Number(p || 0) === 0 ? 'Free' : `Rs ${Number(p).toLocaleString('en-US')}`);
const cap = (s) => (s ? String(s).charAt(0).toUpperCase() + String(s).slice(1) : '');
// "Doesn't cover…", "…not visual", "…above your budget": shown as a caution, not a tick
const isCaution = (w) => /^doesn'?t |\bnot\b|above your/i.test(w || '');
// The description without its "Visual learning style." opener (the badge already says it)
const shortDesc = (d) => String(d || '').replace(/^[^.]*learning style\.\s*/i, '').trim();
const scoreTone = (s) => (s >= 85 ? 'success' : s >= 65 ? 'primary' : 'warning');

const Fact = ({ icon: Icon, children }) => (
    <View style={st.fact}>
        <Icon size={13} color={colors.textMuted} />
        <Text style={st.factText} numberOfLines={1}>{children}</Text>
    </View>
);

// One course, built only from the course's database record (sent by the backend).
const CourseCard = ({ course, onView, onEnroll, enrolling }) => {
    const tone = tones[scoreTone(course.match_score)] || tones.primary;
    return (
        <View style={st.card}>
            <View style={st.cardTop}>
                <View style={st.cardIcon}><BookOpen size={20} color={colors.primary} /></View>
                <View style={{ flex: 1, minWidth: 0 }}>
                    <Text style={st.cardTitle} numberOfLines={2}>{course.title}</Text>
                    <Text style={st.cardSub} numberOfLines={1}>by {course.tutor_name || 'Unknown'}</Text>
                    <Text style={st.cardPrice}>{price(course.price)}</Text>
                </View>
                <View style={[st.scoreBox, { backgroundColor: tone.bg }]}>
                    <Text style={[st.score, { color: tone.fg }]}>{course.match_score}%</Text>
                    <Text style={[st.scoreLabel, { color: tone.fg }]}>match</Text>
                </View>
            </View>
            {course.learning_styles?.length || shortDesc(course.description) ? (
                <View style={{ gap: 4 }}>
                    {course.learning_styles?.length ? (
                        <View style={st.badgeRow}>
                            {course.learning_styles.map((s) => (
                                <View key={s} style={st.styleBadge}><Text style={st.styleBadgeText}>{s}</Text></View>
                            ))}
                        </View>
                    ) : null}
                    {shortDesc(course.description) ? (
                        <Text style={st.desc} numberOfLines={2}>{shortDesc(course.description)}</Text>
                    ) : null}
                </View>
            ) : null}
            {course.sections?.length ? (
                <Text style={st.covered} numberOfLines={2}>
                    <Text style={{ fontWeight: '700' }}>What's covered: </Text>{course.sections.slice(0, 4).join(' · ')}
                </Text>
            ) : null}
            <View style={st.facts}>
                <Fact icon={TrendingUp}>{[course.category, cap(course.level)].filter(Boolean).join(' · ') || 'Level not stated'}</Fact>
                {course.duration ? <Fact icon={Clock}>{course.duration}</Fact> : null}
                <Fact icon={Users}>
                    {course.rating > 0 ? `${Number(course.rating).toFixed(1)}/5 · ` : ''}
                    {`${course.total_students || 0} ${course.total_students === 1 ? 'student' : 'students'}`}
                </Fact>
                {course.offline_available ? <Fact icon={Download}>Available offline</Fact> : null}
            </View>
            {course.why?.length ? (
                <View style={st.whyBox}>
                    {course.why.slice(0, 3).map((w, i) => (
                        <View key={i} style={st.whyRow}>
                            {isCaution(w)
                                ? <AlertCircle size={13} color={colors.warning} />
                                : <CheckCircle size={13} color={colors.success} />}
                            <Text style={st.whyText}>{w}</Text>
                        </View>
                    ))}
                </View>
            ) : null}
            <View style={st.actions}>
                <TouchableOpacity onPress={onView} style={st.linkBtn} accessibilityRole="button">
                    <Text style={st.linkText}>View course</Text>
                </TouchableOpacity>
                <TouchableOpacity onPress={onEnroll} disabled={enrolling} accessibilityRole="button"
                    style={[st.smallBtn, st.smallBtnPrimary, enrolling && { opacity: 0.6 }]}>
                    <Text style={[st.smallBtnText, { color: '#fff' }]}>{enrolling ? 'Enrolling…' : 'Enroll'}</Text>
                </TouchableOpacity>
            </View>
        </View>
    );
};

const CourseChat = ({ visible = true, onClose, onOpenCourse, onEnroll }) => {
    const insets = useSafeAreaInsets();
    // Android draws modals under the system bars; React Native's SafeAreaView only pads on iOS.
    const sysPad = Platform.OS === 'android' ? { paddingTop: insets.top, paddingBottom: insets.bottom } : null;
    const [conv, setConv] = useState(null);
    const [messages, setMessages] = useState([]);
    const [input, setInput] = useState('');
    const [loading, setLoading] = useState(true);
    const [sending, setSending] = useState(false);
    const [error, setError] = useState(null);
    const [notice, setNotice] = useState(null);
    const [enrollingId, setEnrollingId] = useState(null);
    const scrollRef = useRef(null);

    const api = useCallback(async (path, options = {}) => {
        const token = await storage.getItem('token');
        const res = await fetch(`${API_URL}/api/course-chat${path}`, {
            ...options,
            headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}`, ...(options.headers || {}) },
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || data.success === false) throw new Error(data.error || `Server returned ${res.status}`);
        return data;
    }, []);

    const load = useCallback(async (fresh = false) => {
        setLoading(true); setError(null); setNotice(null);
        try {
            let data;
            if (!fresh) {
                const list = await api('/conversations');
                if (list.conversations?.length) data = await api(`/conversations/${list.conversations[0].id}`);
            }
            if (!data) data = await api('/conversations', { method: 'POST' });
            setConv(data.conversation);
            setMessages(data.conversation.messages || []);
        } catch (e) {
            setError(e.message);
        } finally {
            setLoading(false);
        }
    }, [api]);

    useEffect(() => { if (visible) load(); }, [visible, load]);
    useEffect(() => {
        const t = setTimeout(() => scrollRef.current?.scrollToEnd?.({ animated: true }), 80);
        return () => clearTimeout(t);
    }, [messages, sending]);

    const send = async (text) => {
        const body = (text ?? input).trim();
        if (!body || sending || !conv) return;
        setInput(''); setSending(true); setError(null);
        const temp = { id: `tmp-${Date.now()}`, role: 'user', kind: 'message', text: body, payload: {} };
        setMessages((m) => [...m, temp]);
        try {
            const data = await api(`/conversations/${conv.id}/messages`, { method: 'POST', body: JSON.stringify({ message: body }) });
            if (data.new_conversation) {
                setConv(data.conversation);
                setMessages(data.conversation.messages || []);
            } else {
                setConv((c) => ({ ...c, ...data.conversation }));
                setMessages((m) => [...m.filter((x) => x.id !== temp.id), data.user_message, ...data.messages]);
            }
            setNotice(data.notice || null);
        } catch (e) {
            setMessages((m) => m.filter((x) => x.id !== temp.id));
            setInput(body);
            setError(e.message);
        } finally {
            setSending(false);
        }
    };

    const enroll = async (course) => {
        if (!onEnroll) return;
        setEnrollingId(course.id);
        try { await onEnroll(course.id); } finally { setEnrollingId(null); }
    };

    const lastAssistant = [...messages].reverse().find((m) => m.role === 'assistant');
    const chips = conv?.profile?.chips || [];
    const quick = lastAssistant?.payload?.quick_replies?.length ? lastAssistant.payload.quick_replies
        : (lastAssistant?.payload?.options || []);

    return (
        <Modal visible={visible} animationType="slide" onRequestClose={onClose}>
            <SafeAreaView style={[st.root, sysPad]}>
                <View style={st.header}>
                    <View style={st.headerInner}>
                        <View style={st.botIcon}><Sparkles size={18} color="#fff" /></View>
                        <View style={{ flex: 1, minWidth: 0 }}>
                            <Text style={st.headerTitle}>Find a course</Text>
                            <Text style={st.headerSub} numberOfLines={1}>EduConnect AI · real courses only</Text>
                        </View>
                        <TouchableOpacity onPress={() => load(true)} style={st.iconBtn} accessibilityLabel="New chat">
                            <Plus size={18} color={colors.primary} />
                        </TouchableOpacity>
                        <TouchableOpacity onPress={onClose} style={st.iconBtn} accessibilityLabel="Close">
                            <X size={18} color={colors.text} />
                        </TouchableOpacity>
                    </View>
                    {chips.length > 0 && (
                        <View style={st.chipRow}>
                            {chips.map((c) => <View key={c} style={st.chip}><Text style={st.chipText}>{c}</Text></View>)}
                        </View>
                    )}
                </View>

                {loading ? (
                    <View style={st.centered}><ActivityIndicator size="large" color={colors.primary} /></View>
                ) : (
                    <KeyboardAvoidingView style={{ flex: 1, minHeight: 0 }} behavior={Platform.OS === 'web' ? undefined : 'padding'}>
                        <ScrollView ref={scrollRef} style={{ flex: 1 }} contentContainerStyle={st.scroll} keyboardShouldPersistTaps="handled">
                            {messages.map((m) => (
                                <View key={m.id}>
                                    {m.role === 'user' ? (
                                        <View style={[st.bubble, st.userBubble]}><Text style={st.userText}>{m.text}</Text></View>
                                    ) : (
                                        <View style={st.botRow}>
                                            <View style={st.botDot}><Sparkles size={12} color="#fff" /></View>
                                            <View style={[st.bubble, st.botBubble]}><Text style={st.botText}>{m.text}</Text></View>
                                        </View>
                                    )}
                                    {(m.payload?.groups || []).map((g) => (
                                        <View key={`${m.id}-${g.key}`} style={[st.group, (g.key === 'alternatives' || g.key === 'closest') && st.groupAlt]}>
                                            <View style={st.groupHead}>
                                                <View style={{ flex: 1, minWidth: 0 }}>
                                                    <Text style={[st.groupTitle, (g.key === 'alternatives' || g.key === 'closest') && { color: colors.warning }]}>{g.title}</Text>
                                                    {g.subtitle ? <Text style={st.groupSub}>{g.subtitle}</Text> : null}
                                                </View>
                                                <Text style={st.groupCount}>{g.matches.length}</Text>
                                            </View>
                                            {g.matches.map((c) => (
                                                <CourseCard key={`${m.id}-${c.id}`} course={c}
                                                    enrolling={enrollingId === c.id}
                                                    onView={() => onOpenCourse?.(c)}
                                                    onEnroll={() => enroll(c)} />
                                            ))}
                                        </View>
                                    ))}
                                </View>
                            ))}
                            {sending && (
                                <View style={st.botRow}>
                                    <View style={st.botDot}><Sparkles size={12} color="#fff" /></View>
                                    <View style={[st.bubble, st.botBubble]}><ActivityIndicator size="small" color={colors.primary} /></View>
                                </View>
                            )}
                            {!sending && quick.length > 0 && (
                                <View style={st.quickRow}>
                                    {quick.map((q) => (
                                        <TouchableOpacity key={q} style={st.quick} onPress={() => send(q)} accessibilityRole="button">
                                            <Text style={st.quickText}>{q}</Text>
                                        </TouchableOpacity>
                                    ))}
                                </View>
                            )}
                        </ScrollView>

                        {notice ? <Text style={st.notice}>{notice}</Text> : null}
                        {error ? <Text style={st.error}>{error}</Text> : null}
                        <View style={st.inputRow}>
                            <TextInput
                                style={st.input}
                                value={input}
                                onChangeText={setInput}
                                placeholder="What would you like to learn?"
                                placeholderTextColor={colors.textSubtle}
                                multiline
                                maxLength={1000}
                                onSubmitEditing={() => send()}
                                blurOnSubmit
                            />
                            <TouchableOpacity onPress={() => send()} disabled={!input.trim() || sending}
                                style={[st.sendBtn, (!input.trim() || sending) && { opacity: 0.5 }]} accessibilityLabel="Send message">
                                <Send size={18} color="#fff" />
                            </TouchableOpacity>
                        </View>
                    </KeyboardAvoidingView>
                )}
            </SafeAreaView>
        </Modal>
    );
};

export default CourseChat;

const WIDTH = 760;
const st = StyleSheet.create({
    root: { flex: 1, backgroundColor: colors.bg },
    centered: { flex: 1, alignItems: 'center', justifyContent: 'center' },
    header: { backgroundColor: colors.surface, borderBottomWidth: 1, borderBottomColor: colors.border, paddingHorizontal: 12, paddingVertical: 10 },
    headerInner: { width: '100%', maxWidth: WIDTH, alignSelf: 'center', flexDirection: 'row', alignItems: 'center', gap: 10 },
    botIcon: { width: 36, height: 36, borderRadius: 18, backgroundColor: colors.primary, alignItems: 'center', justifyContent: 'center' },
    headerTitle: { fontFamily: font, fontSize: 16, fontWeight: '800', color: colors.text },
    headerSub: { fontFamily: font, fontSize: 12, color: colors.textMuted },
    iconBtn: { width: 34, height: 34, borderRadius: 17, backgroundColor: colors.tile, alignItems: 'center', justifyContent: 'center' },
    chipRow: { width: '100%', maxWidth: WIDTH, alignSelf: 'center', flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginTop: 8 },
    chip: { backgroundColor: colors.tile, borderRadius: radius.pill, paddingHorizontal: 10, paddingVertical: 3 },
    chipText: { fontFamily: font, fontSize: 12, color: colors.text },

    scroll: { width: '100%', maxWidth: WIDTH, alignSelf: 'center', padding: 12, gap: 10 },
    bubble: { borderRadius: radius.lg, paddingHorizontal: 12, paddingVertical: 9, maxWidth: '88%' },
    userBubble: { alignSelf: 'flex-end', backgroundColor: colors.primary },
    userText: { fontFamily: font, fontSize: 14, color: '#fff', lineHeight: 20 },
    botRow: { flexDirection: 'row', alignItems: 'flex-start', gap: 8 },
    botDot: { width: 24, height: 24, borderRadius: 12, backgroundColor: colors.primary, alignItems: 'center', justifyContent: 'center', marginTop: 2 },
    botBubble: { backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, flexShrink: 1 },
    botText: { fontFamily: font, fontSize: 14, color: colors.text, lineHeight: 20 },

    group: { gap: 8, marginTop: 6 },
    groupAlt: { paddingTop: 6, borderTopWidth: 1, borderTopColor: colors.border, borderStyle: 'dashed' },
    groupHead: { flexDirection: 'row', alignItems: 'flex-end', paddingHorizontal: 2 },
    groupTitle: { fontFamily: font, fontSize: 13, fontWeight: '700', color: colors.primaryDark, textTransform: 'uppercase', letterSpacing: 0.4 },
    groupSub: { fontFamily: font, fontSize: 12, color: colors.textMuted, marginTop: 1 },
    groupCount: { fontFamily: font, fontSize: 13, fontWeight: '700', color: colors.textMuted },

    card: { backgroundColor: colors.surface, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border, padding: 12, gap: 8 },
    cardTop: { flexDirection: 'row', alignItems: 'flex-start', gap: 10 },
    cardIcon: { width: 40, height: 40, borderRadius: 10, backgroundColor: colors.primarySoft, alignItems: 'center', justifyContent: 'center' },
    cardTitle: { fontFamily: font, fontSize: 15, fontWeight: '700', color: colors.text },
    cardSub: { fontFamily: font, fontSize: 12, color: colors.textMuted, marginTop: 1 },
    cardPrice: { fontFamily: font, fontSize: 13, fontWeight: '700', color: colors.text, marginTop: 2 },
    scoreBox: { alignItems: 'center', borderRadius: radius.md, paddingHorizontal: 8, paddingVertical: 4, flexShrink: 0 },
    score: { fontFamily: font, fontSize: 16, fontWeight: '800' },
    scoreLabel: { fontFamily: font, fontSize: 10, fontWeight: '700', textTransform: 'uppercase', letterSpacing: 0.4 },
    facts: { gap: 4 },
    fact: { flexDirection: 'row', alignItems: 'center', gap: 6, minWidth: 0 },
    factText: { fontFamily: font, fontSize: 12, color: colors.text, flexShrink: 1 },
    badgeRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
    styleBadge: { backgroundColor: colors.primarySoft || '#EEF2FF', borderRadius: 999, paddingHorizontal: 8, paddingVertical: 2 },
    styleBadgeText: { fontSize: 11, fontWeight: '700', color: colors.primary },
    desc: { fontSize: 13, lineHeight: 18, color: colors.textMuted },
    covered: { fontSize: 12, lineHeight: 17, color: colors.text },
    whyBox: { gap: 4, backgroundColor: colors.successSoft, borderRadius: radius.md, paddingHorizontal: 10, paddingVertical: 8 },
    whyRow: { flexDirection: 'row', alignItems: 'flex-start', gap: 6 },
    whyText: { fontFamily: font, fontSize: 13, color: colors.text, flex: 1, lineHeight: 18 },
    actions: { flexDirection: 'row', alignItems: 'center', gap: 8 },
    linkBtn: { flex: 1, paddingVertical: 6 },
    linkText: { fontFamily: font, fontSize: 13, fontWeight: '700', color: colors.primary },
    smallBtn: { borderRadius: radius.pill, paddingHorizontal: 14, paddingVertical: 7, backgroundColor: colors.primarySoft },
    smallBtnPrimary: { backgroundColor: colors.primary },
    smallBtnText: { fontFamily: font, fontSize: 13, fontWeight: '700', color: colors.primary },

    quickRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, paddingLeft: 32 },
    quick: { borderWidth: 1, borderColor: colors.primaryRing || colors.border, backgroundColor: colors.surface, borderRadius: radius.pill, paddingHorizontal: 12, paddingVertical: 6 },
    quickText: { fontFamily: font, fontSize: 13, fontWeight: '600', color: colors.primary },

    notice: { fontFamily: font, fontSize: 12, color: colors.warning, textAlign: 'center', paddingHorizontal: 12, paddingTop: 4 },
    error: { fontFamily: font, fontSize: 13, color: colors.danger, textAlign: 'center', paddingHorizontal: 12, paddingTop: 4 },
    inputRow: { width: '100%', maxWidth: WIDTH, alignSelf: 'center', flexDirection: 'row', alignItems: 'flex-end', gap: 8, padding: 10, borderTopWidth: 1, borderTopColor: colors.border, backgroundColor: colors.surface },
    input: { flex: 1, minWidth: 0, maxHeight: 110, borderWidth: 1, borderColor: colors.border, borderRadius: radius.lg, paddingHorizontal: 12, paddingVertical: 9, fontFamily: font, fontSize: 14, color: colors.text, backgroundColor: colors.bg, ...(Platform.OS === 'web' ? { outlineStyle: 'none' } : {}) },
    sendBtn: { width: 42, height: 42, borderRadius: 21, backgroundColor: colors.primary, alignItems: 'center', justifyContent: 'center' },
});