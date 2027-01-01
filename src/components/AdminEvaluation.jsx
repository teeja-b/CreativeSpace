// Admin-only evaluation report: how well matching and moderation are working on real use.
// Data: GET /api/admin/matching/evaluation (suitable rate, lesson ratings, bookings from the top 5
// suggestions, and moderation reports found safe on review). Read-only: nothing changes here.
import { RefreshCw } from 'lucide-react-native';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { Button, Card, Text, colors, radius } from '../theme';
import { api } from '../utils/auth';
import { Banner, Chip } from './shared';

const PERIODS = [[30, '30 days'], [90, '90 days'], [365, '12 months']];

// Targets agreed for the pilot (kept in one place so they match the pitch documents)
const TARGETS = { suitable: 0.70, satisfaction: 4.0, conversion: 0.30, foundSafe: 0.10 };

const pct = (v) => (v == null ? '–' : `${Math.round(v * 100)}%`);

const Metric = ({ label, value, target, ok, help }) => (
    <View style={s.metric}>
        <Text style={s.metricValue}>{value}</Text>
        <Text style={s.metricLabel}>{label}</Text>
        {target ? (
            <Text style={[s.metricTarget, ok === true && { color: colors.success }, ok === false && { color: colors.danger }]}>
                Target {target}{ok === true ? ' · met' : ok === false ? ' · not met' : ''}
            </Text>
        ) : null}
        {help ? <Text style={s.metricHelp}>{help}</Text> : null}
    </View>
);

export default function AdminEvaluation() {
    const [days, setDays] = useState(90);
    const [data, setData] = useState(null);
    const [loading, setLoading] = useState(true);
    const [refreshing, setRefreshing] = useState(false);
    const [error, setError] = useState('');

    const load = useCallback(async () => {
        setError('');
        try {
            setData(await api('/api/admin/matching/evaluation', { query: { days } }));
        } catch (e) {
            setError(e.status === 403 ? 'This area is only available to the administrator.' : (e.message || 'Could not load the report.'));
        } finally {
            setLoading(false); setRefreshing(false);
        }
    }, [days]);
    useEffect(() => { setLoading(true); load(); }, [load]);

    const all = data?.algorithms?.all || {};
    const mod = data?.moderation?.all || {};
    const ai = data?.moderation?.ai_flagged || {};
    const judge = (v, t, higher = true) => (v == null ? undefined : higher ? v >= t : v <= t);

    return (
        <ScrollView contentContainerStyle={s.page}
            refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); load(); }} />}>
            <View style={s.titleRow}>
                <View style={{ flex: 1 }}>
                    <Text style={s.title}>Evaluation report</Text>
                    <Text style={s.sub}>How matching and moderation perform on real use</Text>
                </View>
                <Button label="Refresh" variant="soft" icon={RefreshCw} onPress={() => { setRefreshing(true); load(); }} />
            </View>
            <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginBottom: 12 }}>
                {PERIODS.map(([d, l]) => <Chip key={d} label={l} active={days === d} onPress={() => setDays(d)} />)}
            </ScrollView>
            {error ? <Banner tone="danger" text={error} /> : null}
            {loading && !data ? <ActivityIndicator color={colors.primary} style={{ margin: 30 }} /> : null}

            {data ? (
                <>
                    <Card style={{ marginBottom: 12 }}>
                        <Text style={s.section}>Tutor matching</Text>
                        <Text style={s.note}>
                            {all.recommendation_lists || 0} recommendation lists for {all.students || 0} students ·
                            {' '}{all.feedback_count || 0} feedback answers
                        </Text>
                        <View style={s.grid}>
                            <Metric label="Suggested tutors rated a good fit" value={pct(all.suitable_rate)}
                                target={pct(TARGETS.suitable)} ok={judge(all.suitable_rate, TARGETS.suitable)} />
                            <Metric label="Average lesson rating (out of 5)" value={all.avg_satisfaction ?? '–'}
                                target={String(TARGETS.satisfaction)} ok={judge(all.avg_satisfaction, TARGETS.satisfaction)} />
                            <Metric label={`Searches leading to a booking with a top-5 tutor within ${data.booking_window_days || 14} days`}
                                value={pct(all.booking_conversion)} target={pct(TARGETS.conversion)}
                                ok={judge(all.booking_conversion, TARGETS.conversion)}
                                help={`${all.booked_top5_within_window || 0} of ${all.recommendation_lists || 0} searches`} />
                            <Metric label="Teaching approach suited the student" value={pct(all.approach_matched_rate)} />
                            <Metric label="Would book the tutor again" value={pct(all.would_book_again_rate)} />
                        </View>
                    </Card>

                    <Card style={{ marginBottom: 12 }}>
                        <Text style={s.section}>Message moderation</Text>
                        <Text style={s.note}>{mod.reports || 0} reports · {mod.reviewed || 0} reviewed · {mod.open || 0} still open</Text>
                        <View style={s.grid}>
                            <Metric label="Reviewed reports found safe (false alarms)" value={pct(mod.found_safe_rate)}
                                target={`below ${pct(TARGETS.foundSafe)}`} ok={judge(mod.found_safe_rate, TARGETS.foundSafe, false)}
                                help={`${mod.found_safe || 0} of ${mod.reviewed || 0} reviewed`} />
                            <Metric label="AI-flagged messages found safe" value={pct(ai.found_safe_rate)}
                                help={`${ai.found_safe || 0} of ${ai.reviewed || 0} reviewed`} />
                        </View>
                    </Card>

                    {data.algorithms?.hybrid?.recommendation_lists ? (
                        <Card style={{ marginBottom: 12 }}>
                            <Text style={s.section}>Rules only vs rules + semantic model</Text>
                            {['baseline', 'hybrid'].map((k) => {
                                const a = data.algorithms[k] || {};
                                return (
                                    <Text key={k} style={s.note}>
                                        {k === 'baseline' ? 'Rules only' : 'With semantic model'}: {a.recommendation_lists || 0} lists ·
                                        good fit {pct(a.suitable_rate)} · rating {a.avg_satisfaction ?? '–'} · booking {pct(a.booking_conversion)}
                                    </Text>
                                );
                            })}
                        </Card>
                    ) : null}

                    <Text style={s.foot}>
                        Small numbers are not significant. Good-fit answers come from students on the suggested tutors;
                        lesson ratings from students after completed lessons; false alarms from reports marked "dismissed".
                    </Text>
                </>
            ) : null}
        </ScrollView>
    );
}

const s = StyleSheet.create({
    page: { padding: 14, width: '100%', maxWidth: 980, alignSelf: 'center', paddingBottom: 40 },
    titleRow: { flexDirection: 'row', alignItems: 'center', gap: 10, marginBottom: 10 },
    title: { fontSize: 22, fontWeight: '800', color: colors.text },
    sub: { fontSize: 12, color: colors.textMuted, marginTop: 2 },
    section: { fontSize: 16, fontWeight: '700', color: colors.text, marginBottom: 4 },
    note: { fontSize: 12, color: colors.textMuted, marginBottom: 10 },
    grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
    metric: { minWidth: 150, flexGrow: 1, flexBasis: '45%', backgroundColor: colors.surface, borderRadius: radius.lg,
        borderWidth: 1, borderColor: colors.border, padding: 12 },
    metricValue: { fontSize: 22, fontWeight: '800', color: colors.text },
    metricLabel: { fontSize: 12, color: colors.textMuted, marginTop: 2 },
    metricTarget: { fontSize: 11, color: colors.textMuted, marginTop: 6, fontWeight: '600' },
    metricHelp: { fontSize: 11, color: colors.textSubtle || colors.textMuted, marginTop: 2 },
    foot: { fontSize: 11, color: colors.textMuted, marginTop: 4 },
});
