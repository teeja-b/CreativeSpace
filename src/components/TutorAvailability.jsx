// Tutor availability: weekly hours, one-off extra dates, and blocked dates.
// Saved to /api/availability/me/*; the booking screen only offers times derived
// from these rules minus existing bookings, so students never see a closed slot.
import { CalendarOff, CalendarPlus, Plus, Save, Trash2 } from 'lucide-react-native';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, TouchableOpacity, View } from 'react-native';
import { Button, Card, PAGE_WIDTH, Text, colors } from '../theme';
import { api } from '../utils/auth';
import { Banner, Chip, Field, KeyboardSafe, Label } from './shared';

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/;

const nextDays = (n) => Array.from({ length: n }, (_, i) => {
    const d = new Date(); d.setDate(d.getDate() + i);
    const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    return { iso, label: d.toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' }) };
});

export default function TutorAvailability() {
    const [loading, setLoading] = useState(true);
    const [tz, setTz] = useState('Indian/Mauritius');
    const [weekly, setWeekly] = useState([]);          // [{weekday, start, end}]
    const [dates, setDates] = useState([]);
    const [unavailable, setUnavailable] = useState([]);
    const [dirty, setDirty] = useState(false);
    const [saving, setSaving] = useState(false);
    const [msg, setMsg] = useState(null);
    const [newDate, setNewDate] = useState({ date: null, start: '09:00', end: '12:00' });
    const [blockDate, setBlockDate] = useState({ date: null, reason: '' });
    const days = nextDays(60);

    const load = useCallback(async () => {
        setLoading(true);
        try {
            const d = await api('/api/availability/me');
            setTz(d.timezone); setWeekly(d.weekly.map(({ weekday, start, end }) => ({ weekday, start, end })));
            setDates(d.dates); setUnavailable(d.unavailable); setDirty(false);
        } catch (e) { setMsg({ tone: 'danger', text: e.message }); }
        finally { setLoading(false); }
    }, []);
    useEffect(() => { load(); }, [load]);

    const setWin = (i, patch) => { setWeekly((w) => w.map((x, j) => (j === i ? { ...x, ...patch } : x))); setDirty(true); };
    const addWin = (weekday) => { setWeekly((w) => [...w, { weekday, start: '16:00', end: '18:00' }]); setDirty(true); };
    const delWin = (i) => { setWeekly((w) => w.filter((_, j) => j !== i)); setDirty(true); };

    const invalid = weekly.find((w) => !HHMM.test(w.start) || !HHMM.test(w.end) || w.start >= w.end);

    const saveWeekly = async () => {
        if (invalid) { setMsg({ tone: 'danger', text: 'Use HH:MM (24-hour) times, with the start before the end.' }); return; }
        setSaving(true);
        try {
            await api('/api/availability/me/weekly', { method: 'PUT', body: { timezone: tz, rules: weekly } });
            setMsg({ tone: 'success', text: 'Weekly availability saved.' }); await load();
        } catch (e) { setMsg({ tone: 'danger', text: e.message }); }
        finally { setSaving(false); }
    };

    const addDate = async () => {
        if (!newDate.date || !HHMM.test(newDate.start) || !HHMM.test(newDate.end) || newDate.start >= newDate.end) {
            setMsg({ tone: 'danger', text: 'Pick a date and valid start/end times.' }); return;
        }
        try { await api('/api/availability/me/dates', { method: 'POST', body: newDate }); setMsg({ tone: 'success', text: 'Extra time added.' }); load(); }
        catch (e) { setMsg({ tone: 'danger', text: e.message }); }
    };
    const removeRule = async (id) => {
        try { await api(`/api/availability/me/rules/${id}`, { method: 'DELETE' }); load(); }
        catch (e) { setMsg({ tone: 'danger', text: e.message }); }
    };
    const block = async () => {
        if (!blockDate.date) { setMsg({ tone: 'danger', text: 'Pick a date to block.' }); return; }
        try {
            const r = await api('/api/availability/me/unavailable', { method: 'POST', body: blockDate });
            setMsg({ tone: r.existing_bookings_on_date ? 'warning' : 'success',
                     text: r.existing_bookings_on_date ? `Date blocked. You still have ${r.existing_bookings_on_date} booking(s) that day — cancel them from Bookings if needed.` : 'Date blocked.' });
            setBlockDate({ date: null, reason: '' }); load();
        } catch (e) { setMsg({ tone: 'danger', text: e.message }); }
    };
    const unblock = async (id) => {
        try { await api(`/api/availability/me/unavailable/${id}`, { method: 'DELETE' }); load(); }
        catch (e) { setMsg({ tone: 'danger', text: e.message }); }
    };

    if (loading) return <ActivityIndicator color={colors.primary} style={{ marginTop: 40 }} />;
    return (
        <KeyboardSafe>
        <ScrollView contentContainerStyle={st.page} keyboardShouldPersistTaps="handled">
            <Text style={st.title}>Availability</Text>
            <Text style={st.sub}>Times are in {tz}. Students only see times that are free.</Text>
            {msg ? <Banner tone={msg.tone} text={msg.text} onClose={() => setMsg(null)} /> : null}

            <Card>
                <Text style={st.cardTitle}>Weekly hours</Text>
                {WEEKDAYS.map((name, wd) => {
                    const wins = weekly.map((w, i) => ({ ...w, i })).filter((w) => w.weekday === wd);
                    return (
                        <View key={name} style={st.dayRow}>
                            <Text style={st.dayName}>{name.slice(0, 3)}</Text>
                            <View style={{ flex: 1 }}>
                                {wins.length === 0 ? <Text style={st.off}>Unavailable</Text> : wins.map((w) => (
                                    <View key={w.i} style={st.win}>
                                        <Field value={w.start} onChangeText={(v) => setWin(w.i, { start: v })} style={st.time} maxLength={5} placeholder="16:00" />
                                        <Text style={st.dash}>–</Text>
                                        <Field value={w.end} onChangeText={(v) => setWin(w.i, { end: v })} style={st.time} maxLength={5} placeholder="18:00" />
                                        <TouchableOpacity onPress={() => delWin(w.i)} hitSlop={8} accessibilityLabel={`Remove ${name} window`}>
                                            <Trash2 size={17} color={colors.danger} />
                                        </TouchableOpacity>
                                    </View>
                                ))}
                            </View>
                            <TouchableOpacity onPress={() => addWin(wd)} hitSlop={8} accessibilityLabel={`Add ${name} window`}>
                                <Plus size={19} color={colors.primary} />
                            </TouchableOpacity>
                        </View>
                    );
                })}
                <Button label={dirty ? 'Save weekly hours' : 'Saved'} icon={Save} disabled={!dirty || !!invalid} loading={saving}
                    onPress={saveWeekly} style={{ marginTop: 12 }} />
            </Card>

            <Card>
                <Text style={st.cardTitle}>Extra available dates</Text>
                {dates.map((d) => (
                    <View key={d.id} style={st.listRow}>
                        <Text style={st.listText}>{d.date} · {d.start}–{d.end}</Text>
                        <TouchableOpacity onPress={() => removeRule(d.id)} hitSlop={8}><Trash2 size={17} color={colors.danger} /></TouchableOpacity>
                    </View>
                ))}
                <Label>Add a date</Label>
                <ScrollView horizontal showsHorizontalScrollIndicator={false}>
                    {days.map((d) => <Chip key={d.iso} label={d.label} active={newDate.date === d.iso} onPress={() => setNewDate({ ...newDate, date: d.iso })} />)}
                </ScrollView>
                <View style={st.win}>
                    <Field value={newDate.start} onChangeText={(v) => setNewDate({ ...newDate, start: v })} style={st.time} maxLength={5} />
                    <Text style={st.dash}>–</Text>
                    <Field value={newDate.end} onChangeText={(v) => setNewDate({ ...newDate, end: v })} style={st.time} maxLength={5} />
                    <Button label="Add" icon={CalendarPlus} variant="soft" onPress={addDate} />
                </View>
            </Card>

            <Card>
                <Text style={st.cardTitle}>Blocked dates</Text>
                {unavailable.map((u) => (
                    <View key={u.id} style={st.listRow}>
                        <Text style={st.listText}>{u.date}{u.reason ? ` · ${u.reason}` : ''}</Text>
                        <TouchableOpacity onPress={() => unblock(u.id)} hitSlop={8}><Trash2 size={17} color={colors.danger} /></TouchableOpacity>
                    </View>
                ))}
                <Label>Block a date</Label>
                <ScrollView horizontal showsHorizontalScrollIndicator={false}>
                    {days.map((d) => <Chip key={d.iso} label={d.label} active={blockDate.date === d.iso} onPress={() => setBlockDate({ ...blockDate, date: d.iso })} />)}
                </ScrollView>
                <Field value={blockDate.reason} onChangeText={(v) => setBlockDate({ ...blockDate, reason: v })} placeholder="Reason (optional, private)" maxLength={200} />
                <Button label="Block date" icon={CalendarOff} variant="outline" onPress={block} style={{ marginTop: 10 }} />
            </Card>
        </ScrollView>
        </KeyboardSafe>
    );
}

const st = StyleSheet.create({
    page: { padding: 14, width: '100%', maxWidth: PAGE_WIDTH, alignSelf: 'center', paddingBottom: 40 },
    title: { fontSize: 22, fontWeight: '800', color: colors.text },
    sub: { fontSize: 13, color: colors.textMuted, marginTop: 2, marginBottom: 12 },
    cardTitle: { fontSize: 16, fontWeight: '700', color: colors.text, marginBottom: 8 },
    dayRow: { flexDirection: 'row', alignItems: 'flex-start', gap: 10, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: colors.tile },
    dayName: { width: 40, fontSize: 14, fontWeight: '700', color: colors.text, paddingTop: 10 },
    off: { fontSize: 13, color: colors.textSubtle, paddingTop: 10 },
    win: { flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 6 },
    time: { width: 72, textAlign: 'center' },
    dash: { color: colors.textMuted },
    listRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingVertical: 8,
        borderBottomWidth: 1, borderBottomColor: colors.tile },
    listText: { fontSize: 14, color: colors.text },
});
