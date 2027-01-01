// Privacy Notice viewer, consent checkboxes and the "notice has changed" prompt.
// The notice text and its version come from the backend (GET /api/legal/privacy-notice),
// so the version the user accepts is always the one they were shown.
import { Check, X } from 'lucide-react-native';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Modal, Pressable, ScrollView, StyleSheet, TouchableOpacity, View } from 'react-native';
import { Text, colors as C, radius } from '../theme';
import { API_URL } from '../utils/config';

export function usePrivacyNotice() {
    const [notice, setNotice] = useState(null);
    const [error, setError] = useState(false);
    const load = useCallback(async () => {
        setError(false);
        try {
            const res = await fetch(`${API_URL}/api/legal/privacy-notice`);
            if (!res.ok) throw new Error(String(res.status));
            setNotice(await res.json());
        } catch {
            setError(true);
        }
    }, []);
    useEffect(() => { load(); }, [load]);
    return { notice, error, reload: load };
}

export const ConsentCheckbox = ({ checked, onToggle, children, error }) => (
    <Pressable onPress={onToggle} style={p.checkRow} accessibilityRole="checkbox" accessibilityState={{ checked }} hitSlop={6}>
        <View style={[p.box, checked && p.boxOn, error && !checked && p.boxErr]}>
            {checked && <Check size={14} color="#fff" strokeWidth={3} />}
        </View>
        <View style={{ flex: 1 }}>{children}</View>
    </Pressable>
);

export const PrivacyNoticeModal = ({ visible, onClose, notice: given }) => {
    const { notice: fetched, error, reload } = usePrivacyNotice();
    const notice = given || fetched;
    return (
        <Modal transparent animationType="slide" visible={visible} onRequestClose={onClose}>
            <View style={p.backdrop}>
                <View style={p.sheet}>
                    <View style={p.header}>
                        <Text style={p.title}>{notice?.title || 'Privacy Notice'}</Text>
                        <TouchableOpacity onPress={onClose} hitSlop={12} style={p.close} accessibilityLabel="Close">
                            <X size={20} color={C.textMuted} />
                        </TouchableOpacity>
                    </View>
                    {!notice && !error && <ActivityIndicator color={C.primary} style={{ margin: 32 }} />}
                    {!notice && error && (
                        <View style={{ padding: 24, alignItems: 'center' }}>
                            <Text style={p.body}>The Privacy Notice could not be loaded.</Text>
                            <TouchableOpacity onPress={reload} style={[p.btn, { marginTop: 12 }]}>
                                <Text style={p.btnText}>Try again</Text>
                            </TouchableOpacity>
                        </View>
                    )}
                    {notice && (
                        <ScrollView contentContainerStyle={{ padding: 20, paddingBottom: 32 }}>
                            <Text style={p.version}>Version {notice.version}</Text>
                            {notice.sections.map((s) => (
                                <View key={s.title} style={{ marginBottom: 16 }}>
                                    <Text style={p.sectionTitle}>{s.title}</Text>
                                    <Text style={p.body}>{s.body}</Text>
                                </View>
                            ))}
                        </ScrollView>
                    )}
                </View>
            </View>
        </Modal>
    );
};

// Shown to a signed-in user who has not accepted the current notice (accounts created
// before consent records existed, or after the notice changes).
export const ConsentPrompt = ({ onAccept, onLogout }) => {
    const { notice, error, reload } = usePrivacyNotice();
    const [age, setAge] = useState(false);
    const [agree, setAgree] = useState(false);
    const [show, setShow] = useState(false);
    const [busy, setBusy] = useState(false);
    const [msg, setMsg] = useState('');

    const accept = async () => {
        if (!age || !agree || !notice) { setMsg('Please tick both boxes to continue.'); return; }
        setBusy(true); setMsg('');
        try {
            const res = await fetch(`${API_URL}/api/consent/me`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ privacy_notice_version: notice.version, age_confirmed: true }),
            });
            if (res.ok) { onAccept?.(); return; }
            const body = await res.json().catch(() => ({}));
            if (res.status === 409) { reload(); setAgree(false); }
            setMsg(body.message || 'Could not save your answer. Please try again.');
        } catch {
            setMsg('Network error. Please try again.');
        } finally {
            setBusy(false);
        }
    };

    return (
        <Modal transparent animationType="fade" visible onRequestClose={() => {}}>
            <View style={[p.backdrop, { justifyContent: 'center' }]}>
                <View style={p.card}>
                    <Text style={p.title}>Before you continue</Text>
                    <Text style={[p.body, { marginTop: 8, marginBottom: 16 }]}>
                        Please confirm your age and read how EduConnect uses your information.
                    </Text>
                    {error && <Text style={p.err}>The Privacy Notice could not be loaded.</Text>}
                    <ConsentCheckbox checked={age} onToggle={() => setAge((v) => !v)}>
                        <Text style={p.checkText}>I confirm that I am {notice?.min_age || 18} or over.</Text>
                    </ConsentCheckbox>
                    <ConsentCheckbox checked={agree} onToggle={() => setAgree((v) => !v)}>
                        <Text style={p.checkText}>
                            I have read and accept the{' '}
                            <Text style={p.link} onPress={() => setShow(true)}>Privacy Notice</Text>
                            {notice ? ` (version ${notice.version})` : ''}.
                        </Text>
                    </ConsentCheckbox>
                    {!!msg && <Text style={p.err}>{msg}</Text>}
                    <TouchableOpacity style={[p.btn, (busy || !notice) && { opacity: 0.6 }]} onPress={accept} disabled={busy || !notice}>
                        {busy ? <ActivityIndicator color="#fff" /> : <Text style={p.btnText}>Continue</Text>}
                    </TouchableOpacity>
                    <TouchableOpacity onPress={onLogout} style={{ alignItems: 'center', paddingVertical: 12 }}>
                        <Text style={[p.checkText, { color: C.textMuted }]}>Log out</Text>
                    </TouchableOpacity>
                </View>
            </View>
            <PrivacyNoticeModal visible={show} onClose={() => setShow(false)} notice={notice} />
        </Modal>
    );
};

const p = StyleSheet.create({
    backdrop: { flex: 1, backgroundColor: 'rgba(0,0,0,0.45)', justifyContent: 'flex-end' },
    sheet: { width: '100%', maxWidth: 560, alignSelf: 'center', backgroundColor: '#fff', borderTopLeftRadius: 24, borderTopRightRadius: 24, maxHeight: '90%' },
    header: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: 20, paddingVertical: 14, borderBottomWidth: 1, borderBottomColor: C.border },
    title: { flex: 1, fontSize: 18, fontWeight: '700', color: C.text },
    close: { width: 34, height: 34, borderRadius: 17, backgroundColor: C.tile, alignItems: 'center', justifyContent: 'center' },
    version: { fontSize: 12, color: C.textMuted, marginBottom: 12 },
    sectionTitle: { fontSize: 15, fontWeight: '700', color: C.text, marginBottom: 4 },
    body: { fontSize: 14, lineHeight: 21, color: C.text },
    card: { margin: 24, width: '88%', maxWidth: 460, alignSelf: 'center', backgroundColor: '#fff', borderRadius: radius.lg, padding: 22 },
    checkRow: { flexDirection: 'row', alignItems: 'flex-start', gap: 10, marginBottom: 12 },
    box: { width: 22, height: 22, borderRadius: 6, borderWidth: 2, borderColor: C.borderStrong || '#9CA3AF', alignItems: 'center', justifyContent: 'center', marginTop: 1 },
    boxOn: { backgroundColor: C.primary, borderColor: C.primary },
    boxErr: { borderColor: '#ef4444' },
    checkText: { fontSize: 14, lineHeight: 20, color: C.text },
    link: { color: C.primary, fontWeight: '600', textDecorationLine: 'underline' },
    err: { color: '#dc2626', fontSize: 13, marginBottom: 10 },
    btn: { backgroundColor: C.primary, borderRadius: radius.md, paddingVertical: 14, alignItems: 'center', marginTop: 6 },
    btnText: { color: '#fff', fontWeight: '700', fontSize: 15 },
});
