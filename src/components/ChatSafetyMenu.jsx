// Three-dot action menu for a conversation: Block / Unblock user and Report user.
// Blocking and reporting are enforced and stored by the backend (/api/safety/*);
// this component only collects the user's choice and shows the result.
import { AlertTriangle, Ban, CheckCircle, Flag, MoreVertical, X } from 'lucide-react-native';
import { useEffect, useState } from 'react';
import { Modal, ScrollView, StyleSheet, TextInput, TouchableOpacity, View } from 'react-native';
import { Button, Text, colors, radius } from '../theme';
import { api } from '../utils/auth';
import { KeyboardSafe } from './shared';

const FALLBACK_CATEGORIES = [
    { id: 'harassment', label: 'Harassment or bullying' },
    { id: 'abusive_language', label: 'Abusive or threatening language' },
    { id: 'sexual_content', label: 'Sexual harassment or inappropriate content' },
    { id: 'grooming', label: 'Suspected grooming or exploitation' },
    { id: 'child_safety', label: 'Child safety concern' },
    { id: 'spam_scam', label: 'Spam or scam' },
    { id: 'other', label: 'Other' },
];

const Sheet = ({ visible, onClose, title, children }) => (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
        <KeyboardSafe>
            <View style={s.backdrop}>
                <View style={s.sheet}>
                    <View style={s.sheetHead}>
                        <Text style={s.sheetTitle}>{title}</Text>
                        <TouchableOpacity onPress={onClose} hitSlop={10} accessibilityLabel="Close">
                            <X size={20} color={colors.text} />
                        </TouchableOpacity>
                    </View>
                    {children}
                </View>
            </View>
        </KeyboardSafe>
    </Modal>
);

export default function ChatSafetyMenu({ partner, conversationId, messages = [], blockedByMe = false,
    onBlockChange, onNotice, iconColor = colors.text }) {
    const [menu, setMenu] = useState(false);
    const [confirmBlock, setConfirmBlock] = useState(false);
    const [reporting, setReporting] = useState(false);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');

    const notice = (title, body, tone = 'success') => onNotice?.({ title, body, tone });

    const block = async () => {
        setBusy(true); setError('');
        try {
            await api('/api/safety/blocks', { method: 'POST', body: { user_id: partner.id } });
            setConfirmBlock(false);
            onBlockChange?.(true);
            notice('User blocked', `${partner.name} can no longer message you. You can unblock them in Settings → Blocked users.`);
        } catch (e) { setError(e.message); }
        finally { setBusy(false); }
    };

    const unblock = async () => {
        setMenu(false);
        try {
            await api(`/api/safety/blocks/${partner.id}`, { method: 'DELETE' });
            onBlockChange?.(false);
            notice('User unblocked', `You can message ${partner.name} again.`);
        } catch (e) { notice('Could not unblock', e.message, 'danger'); }
    };

    if (!partner?.id) return null;
    return (
        <>
            <TouchableOpacity onPress={() => setMenu(true)} hitSlop={10} style={s.dots}
                accessibilityRole="button" accessibilityLabel="Conversation options">
                <MoreVertical size={20} color={iconColor} />
            </TouchableOpacity>

            <Sheet visible={menu} onClose={() => setMenu(false)} title="Conversation options">
                {blockedByMe ? (
                    <TouchableOpacity style={s.item} onPress={unblock}>
                        <CheckCircle size={18} color={colors.successText} />
                        <Text style={s.itemText}>Unblock {partner.name}</Text>
                    </TouchableOpacity>
                ) : (
                    <TouchableOpacity style={s.item} onPress={() => { setMenu(false); setError(''); setConfirmBlock(true); }}>
                        <Ban size={18} color={colors.danger} />
                        <Text style={[s.itemText, { color: colors.danger }]}>Block user</Text>
                    </TouchableOpacity>
                )}
                <TouchableOpacity style={s.item} onPress={() => { setMenu(false); setReporting(true); }}>
                    <Flag size={18} color={colors.warning} />
                    <Text style={s.itemText}>Report user</Text>
                </TouchableOpacity>
            </Sheet>

            <Sheet visible={confirmBlock} onClose={() => setConfirmBlock(false)} title={`Block ${partner.name}?`}>
                <Text style={s.body}>If you block this user:</Text>
                {['Neither of you will be able to send new messages in this chat.',
                  'They will not be able to start a new conversation with you or book sessions with you.',
                  'Your conversation history is kept so it can be reviewed if you report them.',
                  'You can unblock them later from Settings → Blocked users.'].map((t) => (
                    <Text key={t} style={s.bullet}>•  {t}</Text>
                ))}
                {error ? <Text style={s.error}>{error}</Text> : null}
                <View style={s.row}>
                    <Button label="Cancel" variant="outline" onPress={() => setConfirmBlock(false)} style={{ flex: 1 }} />
                    <Button label="Block" variant="danger" icon={Ban} loading={busy} onPress={block} style={{ flex: 1 }} />
                </View>
            </Sheet>

            {reporting && (
                <ReportUserModal partner={partner} conversationId={conversationId} messages={messages}
                    onClose={() => setReporting(false)}
                    onDone={(ref) => { setReporting(false); notice('Report submitted', `Reference ${ref}. Our safety team will review it.`); }} />
            )}
        </>
    );
}

export function ReportUserModal({ partner, conversationId, messages = [], onClose, onDone }) {
    const [categories, setCategories] = useState(FALLBACK_CATEGORIES);
    const [category, setCategory] = useState(null);
    const [description, setDescription] = useState('');
    const [messageId, setMessageId] = useState(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    // Only persisted messages written by the reported user can be attached as evidence
    const theirs = messages.filter((m) => String(m.sender_id) === String(partner.id) && Number.isInteger(Number(m.id))
        && !String(m.id).includes('-')).slice(-15).reverse();

    useEffect(() => {
        api('/api/safety/report-categories').then((d) => d?.categories?.length && setCategories(d.categories)).catch(() => {});
    }, []);

    const submit = async () => {
        if (!category) { setError('Please choose a reason.'); return; }
        setBusy(true); setError('');
        try {
            const d = await api('/api/safety/reports', {
                method: 'POST',
                body: { reported_user_id: partner.id, category, description: description.trim() || undefined,
                        conversation_id: conversationId || undefined, message_id: messageId || undefined },
            });
            onDone?.(d.report.reference);
        } catch (e) {
            if (e.status === 409 && e.data?.report) onDone?.(`${e.data.report.reference} (already submitted)`);
            else setError(e.message);
        } finally { setBusy(false); }
    };

    return (
        <Sheet visible onClose={onClose} title={`Report ${partner.name}`}>
            <ScrollView style={{ maxHeight: 460 }} keyboardShouldPersistTaps="handled">
                <Text style={s.label}>Reason</Text>
                {categories.map((c) => (
                    <TouchableOpacity key={c.id} style={[s.option, category === c.id && s.optionOn]} onPress={() => setCategory(c.id)}
                        accessibilityRole="radio" accessibilityState={{ selected: category === c.id }}>
                        <View style={[s.radio, category === c.id && s.radioOn]} />
                        <Text style={s.optionText}>{c.label}</Text>
                    </TouchableOpacity>
                ))}
                {(category === 'child_safety' || category === 'grooming') && (
                    <View style={s.urgent}>
                        <AlertTriangle size={16} color={colors.danger} />
                        <Text style={s.urgentText}>Child-safety reports are reviewed first. If someone is in immediate danger, call the police on 999 or 112 now.</Text>
                    </View>
                )}
                {theirs.length > 0 && (
                    <>
                        <Text style={s.label}>Which message? (optional)</Text>
                        {theirs.map((m) => (
                            <TouchableOpacity key={m.id} style={[s.option, messageId === m.id && s.optionOn]}
                                onPress={() => setMessageId(messageId === m.id ? null : m.id)}>
                                <View style={[s.radio, messageId === m.id && s.radioOn]} />
                                <Text style={s.optionText} numberOfLines={2}>{m.text || m.file_name || 'Attachment'}</Text>
                            </TouchableOpacity>
                        ))}
                    </>
                )}
                <Text style={s.label}>Details (optional)</Text>
                <TextInput style={s.input} multiline maxLength={2000} value={description} onChangeText={setDescription}
                    placeholder="What happened?" placeholderTextColor={colors.textSubtle} />
                <Text style={s.hint}>{description.length}/2000</Text>
            </ScrollView>
            {error ? <Text style={s.error}>{error}</Text> : null}
            <View style={s.row}>
                <Button label="Cancel" variant="outline" onPress={onClose} style={{ flex: 1 }} />
                <Button label="Submit report" icon={Flag} loading={busy} disabled={!category} onPress={submit} style={{ flex: 1 }} />
            </View>
        </Sheet>
    );
}

export const s = StyleSheet.create({
    dots: { padding: 6, marginLeft: 4 },
    backdrop: { flex: 1, backgroundColor: 'rgba(17,24,39,0.45)', justifyContent: 'center', padding: 20 },
    sheet: { backgroundColor: colors.surface, borderRadius: radius.xl, padding: 20, maxWidth: 520, width: '100%', alignSelf: 'center' },
    sheetHead: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 },
    sheetTitle: { fontSize: 17, fontWeight: '700', color: colors.text, flex: 1, marginRight: 12 },
    item: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 14, borderTopWidth: 1, borderTopColor: colors.border },
    itemText: { fontSize: 15, color: colors.text, fontWeight: '600' },
    body: { fontSize: 14, color: colors.text, marginBottom: 6 },
    bullet: { fontSize: 14, color: colors.textMuted, marginBottom: 6, lineHeight: 20 },
    row: { flexDirection: 'row', gap: 10, marginTop: 14 },
    error: { color: colors.danger, marginTop: 10, fontSize: 13 },
    label: { fontSize: 13, fontWeight: '700', color: colors.textMuted, marginTop: 12, marginBottom: 6, textTransform: 'uppercase' },
    option: { flexDirection: 'row', alignItems: 'center', gap: 10, padding: 12, borderRadius: radius.md, borderWidth: 1,
        borderColor: colors.border, marginBottom: 6 },
    optionOn: { borderColor: colors.primary, backgroundColor: colors.primarySoft },
    optionText: { flex: 1, fontSize: 14, color: colors.text },
    radio: { width: 16, height: 16, borderRadius: 8, borderWidth: 2, borderColor: colors.borderStrong },
    radioOn: { borderColor: colors.primary, backgroundColor: colors.primary },
    input: { borderWidth: 1, borderColor: colors.border, borderRadius: radius.md, padding: 12, minHeight: 90,
        textAlignVertical: 'top', fontSize: 14, color: colors.text },
    hint: { fontSize: 11, color: colors.textSubtle, textAlign: 'right', marginTop: 4 },
    urgent: { flexDirection: 'row', gap: 8, backgroundColor: colors.dangerSoft, padding: 10, borderRadius: radius.md, marginTop: 4 },
    urgentText: { flex: 1, fontSize: 12, color: colors.danger, lineHeight: 17 },
});
