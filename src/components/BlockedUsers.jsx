// Settings → Blocked users: list and unblock.
import { Ban, UserCheck } from 'lucide-react-native';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, View } from 'react-native';
import { Avatar, Button, Card, EmptyState, PAGE_WIDTH, Text, colors } from '../theme';
import { api } from '../utils/auth';
import { Banner, ConfirmDialog, fmtDateTime } from './shared';

export default function BlockedUsers() {
    const [rows, setRows] = useState([]);
    const [loading, setLoading] = useState(true);
    const [msg, setMsg] = useState(null);
    const [target, setTarget] = useState(null);
    const [busy, setBusy] = useState(false);

    const load = useCallback(async () => {
        setLoading(true);
        try { setRows((await api('/api/safety/blocks')).blocked || []); }
        catch (e) { setMsg({ tone: 'danger', text: e.message }); }
        finally { setLoading(false); }
    }, []);
    useEffect(() => { load(); }, [load]);

    const unblock = async () => {
        setBusy(true);
        try {
            await api(`/api/safety/blocks/${target.id}`, { method: 'DELETE' });
            setMsg({ tone: 'success', text: `${target.name} has been unblocked.` });
            setTarget(null); load();
        } catch (e) { setMsg({ tone: 'danger', text: e.message }); }
        finally { setBusy(false); }
    };

    return (
        <ScrollView contentContainerStyle={st.page}>
            <Text style={st.title}>Blocked users</Text>
            <Text style={st.sub}>People you block can't message you, start a conversation with you or book you.</Text>
            {msg ? <Banner tone={msg.tone} text={msg.text} onClose={() => setMsg(null)} /> : null}
            {loading ? <ActivityIndicator color={colors.primary} style={{ marginTop: 30 }} /> : rows.length === 0 ? (
                <EmptyState icon={Ban} title="You haven't blocked anyone" text="You can block someone from the ⋮ menu in a conversation." />
            ) : rows.map(({ user, blocked_at }) => (
                <Card key={user.id}>
                    <View style={st.row}>
                        <Avatar name={user.name} size={40} color={colors.textSubtle} />
                        <View style={{ flex: 1 }}>
                            <Text style={st.name}>{user.name}</Text>
                            <Text style={st.meta}>{user.role === 'tutor' ? 'Tutor' : 'Student'} · blocked {fmtDateTime(blocked_at, { hour: undefined, minute: undefined })}</Text>
                        </View>
                        <Button label="Unblock" variant="soft" icon={UserCheck} onPress={() => setTarget(user)} />
                    </View>
                </Card>
            ))}
            <ConfirmDialog visible={!!target} title={`Unblock ${target?.name}?`}
                message="They will be able to message you and book sessions with you again. Reports you filed are not affected."
                confirmLabel="Unblock" busy={busy} onClose={() => setTarget(null)} onConfirm={unblock} />
        </ScrollView>
    );
}

const st = StyleSheet.create({
    page: { padding: 14, width: '100%', maxWidth: PAGE_WIDTH, alignSelf: 'center', paddingBottom: 40 },
    title: { fontSize: 22, fontWeight: '800', color: colors.text },
    sub: { fontSize: 13, color: colors.textMuted, marginTop: 2, marginBottom: 12 },
    row: { flexDirection: 'row', alignItems: 'center', gap: 12 },
    name: { fontSize: 15, fontWeight: '700', color: colors.text },
    meta: { fontSize: 12, color: colors.textMuted, marginTop: 2 },
});
