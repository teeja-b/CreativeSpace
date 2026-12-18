// Administrator → Reports Management. Every number and row comes from the
// /api/admin/* endpoints (admin-only on the server; this screen is only linked
// for the administrator account, but the server is what enforces it).
import { AlertTriangle, ArrowLeft, ChevronLeft, ChevronRight, Clock, Filter,
    MessageSquareOff, RefreshCw, Search, ShieldAlert, UserX } from 'lucide-react-native';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, RefreshControl, ScrollView, StyleSheet, TouchableOpacity, View } from 'react-native';
import { Button, Card, EmptyState, Pill, Text, colors, radius, useCompact } from '../theme';
import { api } from '../utils/auth';
import { Banner, Chip, ConfirmDialog, Field, Label, StatusPill, fmtDateTime } from './shared';

const CATEGORIES = [['', 'All'], ['harassment', 'Harassment'], ['abusive_language', 'Abusive language'],
    ['sexual_content', 'Sexual content'], ['grooming', 'Grooming'], ['child_safety', 'Child safety'],
    ['spam_scam', 'Spam / scam'], ['other', 'Other']];
const SEVERITIES = [['', 'All'], ['critical', 'Critical'], ['high', 'High'], ['medium', 'Medium'], ['low', 'Low']];
const STATUSES = [['', 'All'], ['pending', 'Pending'], ['under_review', 'Under review'], ['resolved', 'Resolved'], ['dismissed', 'Dismissed']];
const SORTS = [['priority', 'Priority'], ['newest', 'Newest'], ['oldest', 'Oldest']];

export default function AdminReportsDashboard({ socket }) {
    const [openId, setOpenId] = useState(null);
    const [stats, setStats] = useState(null);
    const [list, setList] = useState({ reports: [], total: 0, pages: 0, page: 1 });
    const [filters, setFilters] = useState({ search: '', category: '', severity: '', status: '', source: '', sort: 'priority', page: 1 });
    const [searchText, setSearchText] = useState('');
    const [showFilters, setShowFilters] = useState(false);
    const [loading, setLoading] = useState(true);
    const [refreshing, setRefreshing] = useState(false);
    const [error, setError] = useState('');
    const compact = useCompact();

    const load = useCallback(async () => {
        setError('');
        try {
            const [s, l] = await Promise.all([
                api('/api/admin/reports/statistics'),
                api('/api/admin/reports', { query: { ...filters, per_page: 15 } }),
            ]);
            setStats(s); setList(l);
        } catch (e) { setError(e.status === 403 ? 'This area is only available to the administrator.' : e.message); }
        finally { setLoading(false); setRefreshing(false); }
    }, [filters]);
    useEffect(() => { load(); }, [load]);
    useEffect(() => {
        if (!socket) return undefined;
        const onNote = (n) => { if (n?.kind === 'moderation_incident') load(); };
        socket.on('notification', onNote);
        return () => socket.off('notification', onNote);
    }, [socket, load]);

    const setF = (patch) => setFilters((f) => ({ ...f, page: 1, ...patch }));

    if (openId) return <ReportDetail id={openId} onBack={() => { setOpenId(null); load(); }} />;

    const StatTile = ({ label, value, tone, onPress }) => (
        <TouchableOpacity style={[st.stat, compact && { width: '47%' }, tone === 'danger' && { borderColor: '#F8C9C9', backgroundColor: colors.dangerSoft }]}
            onPress={onPress} disabled={!onPress}>
            <Text style={[st.statValue, tone === 'danger' && { color: colors.danger }]}>{value ?? '–'}</Text>
            <Text style={st.statLabel}>{label}</Text>
        </TouchableOpacity>
    );

    return (
        <ScrollView contentContainerStyle={st.page} keyboardShouldPersistTaps="handled"
            refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); load(); }} />}>
            <View style={st.titleRow}>
                <View style={{ flex: 1 }}>
                    <Text style={st.title}>Reports management</Text>
                    <Text style={st.sub}>User reports and AI moderation incidents{stats?.generated_at ? ` · updated ${fmtDateTime(stats.generated_at)}` : ''}</Text>
                </View>
                <Button label="Refresh" variant="soft" icon={RefreshCw} onPress={() => { setRefreshing(true); load(); }} />
            </View>
            {error ? <Banner tone="danger" text={error} /> : null}
            {stats?.open_critical > 0 ? (
                <Banner tone="danger" title={`${stats.open_critical} critical incident(s) need review`}
                    text="Critical child-safety incidents are listed first." />
            ) : null}

            <View style={st.stats}>
                <StatTile label="Total" value={stats?.total} onPress={() => setF({ status: '', severity: '' })} />
                <StatTile label="Pending" value={stats?.pending} onPress={() => setF({ status: 'pending' })} />
                <StatTile label="Under review" value={stats?.under_review} onPress={() => setF({ status: 'under_review' })} />
                <StatTile label="Resolved" value={stats?.resolved} onPress={() => setF({ status: 'resolved' })} />
                <StatTile label="Dismissed" value={stats?.dismissed} onPress={() => setF({ status: 'dismissed' })} />
                <StatTile label="High severity" value={stats?.high_severity} onPress={() => setF({ severity: 'high' })} />
                <StatTile label="Critical child safety" value={stats?.critical_child_safety} tone="danger"
                    onPress={() => setF({ severity: 'critical', status: '' })} />
            </View>

            <Card>
                <View style={st.searchRow}>
                    <Search size={17} color={colors.textMuted} />
                    <Field value={searchText} onChangeText={setSearchText} placeholder="Search by name, email or report ID"
                        style={st.search} returnKeyType="search" onSubmitEditing={() => setF({ search: searchText.trim() })} />
                    <Button label="Search" variant="soft" onPress={() => setF({ search: searchText.trim() })} />
                    <TouchableOpacity onPress={() => setShowFilters((v) => !v)} style={st.filterBtn} accessibilityLabel="Filters">
                        <Filter size={18} color={showFilters ? colors.primary : colors.textMuted} />
                    </TouchableOpacity>
                </View>
                {showFilters ? (
                    <View>
                        {[['Category', 'category', CATEGORIES], ['Severity', 'severity', SEVERITIES], ['Status', 'status', STATUSES],
                          ['Source', 'source', [['', 'All'], ['user', 'User reports'], ['ai', 'AI incidents']]], ['Sort', 'sort', SORTS]]
                            .map(([title, key, opts]) => (
                                <View key={key}>
                                    <Label>{title}</Label>
                                    <ScrollView horizontal showsHorizontalScrollIndicator={false}>
                                        {opts.map(([v, l]) => <Chip key={v || 'all'} label={l} active={filters[key] === v} onPress={() => setF({ [key]: v })} />)}
                                    </ScrollView>
                                </View>
                            ))}
                    </View>
                ) : null}
            </Card>

            {loading ? <ActivityIndicator color={colors.primary} style={{ marginTop: 20 }} /> : list.reports.length === 0 ? (
                <EmptyState icon={ShieldAlert} title="No reports match" text="Change the filters or search." />
            ) : list.reports.map((r) => (
                <TouchableOpacity key={r.id} onPress={() => setOpenId(r.id)} activeOpacity={0.85}>
                    <Card highlighted={r.severity === 'critical' && ['pending', 'under_review'].includes(r.status)}>
                        <View style={st.rowTop}>
                            <Text style={st.ref}>{r.reference}</Text>
                            {r.is_child_safety ? <Pill icon={AlertTriangle} label="Child safety" tone="danger" /> : null}
                            {r.source === 'ai' ? <Pill label="AI" tone="neutral" /> : null}
                            <View style={{ flex: 1 }} />
                            <StatusPill value={r.severity} />
                            <StatusPill value={r.status} />
                        </View>
                        <Text style={st.cat}>{r.category_label}</Text>
                        <Text style={st.people}>
                            Reported: <Text style={st.bold}>{r.reported_user?.name || 'Deleted user'}</Text> ({r.reported_user?.role || '—'})
                            {'  ·  '}By: <Text style={st.bold}>{r.reporter?.name}</Text> ({r.reporter?.role})
                        </Text>
                        <Text style={st.when}>{fmtDateTime(r.created_at)}</Text>
                    </Card>
                </TouchableOpacity>
            ))}

            {list.pages > 1 ? (
                <View style={st.pager}>
                    <Button label="Previous" variant="outline" icon={ChevronLeft} disabled={filters.page <= 1}
                        onPress={() => setFilters((f) => ({ ...f, page: f.page - 1 }))} />
                    <Text style={st.pageText}>Page {list.page} of {list.pages} · {list.total} reports</Text>
                    <Button label="Next" variant="outline" icon={ChevronRight} disabled={filters.page >= list.pages}
                        onPress={() => setFilters((f) => ({ ...f, page: f.page + 1 }))} />
                </View>
            ) : null}
        </ScrollView>
    );
}

// ── Investigation view ───────────────────────────────────────────────────────

const ACTIONS = {
    warn: { label: 'Issue warning', icon: AlertTriangle, danger: false, msg: 'The user receives a warning notification. Nothing else changes.' },
    restrict_messaging: { label: 'Restrict messaging', icon: MessageSquareOff, danger: true, duration: 168,
        msg: 'The user cannot send messages until the restriction ends.' },
    suspend_temporary: { label: 'Suspend temporarily', icon: Clock, danger: true, duration: 72,
        msg: 'The user is signed out everywhere and cannot use EduConnect until the suspension ends.' },
    suspend_permanent: { label: 'Suspend permanently', icon: UserX, danger: true,
        msg: 'The account is suspended with no end date. Only do this after reviewing the evidence yourself — never on the AI result alone.' },
};

function ReportDetail({ id, onBack }) {
    const [d, setD] = useState(null);
    const [error, setError] = useState('');
    const [notice, setNotice] = useState(null);
    const [statusDlg, setStatusDlg] = useState(null);
    const [actionDlg, setActionDlg] = useState(null);
    const [reason, setReason] = useState('');
    const [hours, setHours] = useState('');
    const [busy, setBusy] = useState(false);
    const [dlgError, setDlgError] = useState('');

    const load = useCallback(async () => {
        try { setD(await api(`/api/admin/reports/${id}`)); }
        catch (e) { setError(e.message); }
    }, [id]);
    useEffect(() => { load(); }, [load]);

    const changeStatus = async () => {
        setBusy(true); setDlgError('');
        try {
            await api(`/api/admin/reports/${id}/status`, { method: 'PATCH', body: { status: statusDlg, reason: reason.trim() || undefined } });
            setNotice(`Status changed to ${statusDlg.replace('_', ' ')}.`); setStatusDlg(null); setReason(''); load();
        } catch (e) { setDlgError(e.message); }
        finally { setBusy(false); }
    };
    const runAction = async () => {
        setBusy(true); setDlgError('');
        try {
            const body = { action: actionDlg.action, reason: reason.trim(), target_user_id: actionDlg.targetId };
            if (ACTIONS[actionDlg.action]?.duration) body.duration_hours = parseInt(hours, 10);
            if (actionDlg.action === 'suspend_permanent') body.confirm = true;
            if (actionDlg.action === 'lift_sanction') body.sanction_id = actionDlg.sanctionId;
            await api(`/api/admin/reports/${id}/actions`, { method: 'POST', body });
            setNotice('Action applied and recorded in the audit log.'); setActionDlg(null); setReason(''); load();
        } catch (e) { setDlgError(e.message); }
        finally { setBusy(false); }
    };

    if (error) return <View style={st.page}><Button label="Back" variant="outline" icon={ArrowLeft} onPress={onBack} /><Banner tone="danger" text={error} /></View>;
    if (!d) return <ActivityIndicator color={colors.primary} style={{ marginTop: 40 }} />;
    const r = d.report, ev = d.evidence, mod = ev.moderation;
    const activeSanctions = (d.reported_user_sanctions || []).filter((s) => s.active && s.type !== 'warning');

    return (
        <ScrollView contentContainerStyle={st.page} keyboardShouldPersistTaps="handled">
            <TouchableOpacity onPress={onBack} style={st.back}><ArrowLeft size={18} color={colors.primary} /><Text style={st.backText}>All reports</Text></TouchableOpacity>
            {notice ? <Banner tone="success" text={notice} onClose={() => setNotice(null)} /> : null}

            <Card highlighted={r.severity === 'critical'}>
                <View style={st.rowTop}>
                    <Text style={st.detailRef}>{r.reference}</Text>
                    <View style={{ flex: 1 }} />
                    <StatusPill value={r.severity} /><StatusPill value={r.status} />
                </View>
                <Text style={st.cat}>{r.category_label}{r.is_child_safety ? '  ·  CHILD SAFETY' : ''}</Text>
                <KV k="Submitted" v={fmtDateTime(r.created_at)} />
                <KV k="Reporter" v={r.source === 'ai' ? 'AI moderation (automatic)' : `${r.reporter?.name} · ${r.reporter?.role} · ${r.reporter?.email}`} />
                <KV k="Reported user" v={r.reported_user ? `${r.reported_user.name} · ${r.reported_user.role} · ${r.reported_user.email}` : 'Deleted user'} />
                {r.description ? <KV k="Description" v={r.description} /> : null}
                {r.status_reason ? <KV k="Status note" v={r.status_reason} /> : null}
                <Label>Change status</Label>
                <View style={st.wrap}>
                    {['pending', 'under_review', 'resolved', 'dismissed'].map((s) => (
                        <Chip key={s} label={s.replace('_', ' ')} active={r.status === s} disabled={r.status === s}
                            onPress={() => { setReason(''); setDlgError(''); setStatusDlg(s); }} />
                    ))}
                </View>
            </Card>

            <Card>
                <Text style={st.section}>AI moderation</Text>
                {mod ? (
                    <>
                        <KV k="Decision" v={`${mod.decision} · ${mod.category} · ${mod.severity}`} />
                        <KV k="Confidence" v={`${Math.round((mod.confidence || 0) * 100)}%${mod.needs_human_review ? ' · flagged for human review' : ''}`} />
                        <KV k="Language" v={`${({ en: 'English', fr: 'French', mfe: 'Kreol Morisien', mixed: 'Mixed', unknown: 'Unknown' })[mod.detected_language] || mod.detected_language}`
                            + ((mod.language_segments || []).length ? ` (${mod.language_segments.map((x) => `${x.lang} ${Math.round(x.share * 100)}%`).join(', ')})` : '')} />
                        <KV k="Explanation" v={mod.explanation} />
                        <KV k="Engine" v={mod.engine} />
                    </>
                ) : <Text style={st.muted}>No moderation result is linked to this report.</Text>}
            </Card>

            <Card>
                <Text style={st.section}>Evidence ({ev.context.length} messages)</Text>
                <Text style={st.muted}>Only the reported message and the messages around it are shown.</Text>
                {ev.context.length === 0 ? <Text style={st.muted}>No conversation is linked.</Text> : ev.context.map((m) => (
                    <View key={m.id} style={[st.msg, m.is_reported && st.msgReported, m.sender_id === r.reported_user?.id ? st.msgThem : null]}>
                        <Text style={st.msgHead}>{m.sender_name} · {fmtDateTime(m.timestamp)}{m.moderation_status !== 'delivered' ? ` · ${m.moderation_status.toUpperCase()}` : ''}</Text>
                        <Text style={st.msgText}>{m.text || (m.file_name ? `📎 ${m.file_name}` : '(attachment)')}</Text>
                        {m.moderation && m.moderation.decision !== 'allow' ? (
                            <Text style={st.msgMod}>AI: {m.moderation.category} / {m.moderation.severity} ({Math.round(m.moderation.confidence * 100)}%) · {m.moderation.detected_language}</Text>
                        ) : null}
                    </View>
                ))}
            </Card>

            <Card>
                <Text style={st.section}>Actions on {r.reported_user?.name || 'user'}</Text>
                {activeSanctions.map((s) => (
                    <View key={s.id} style={st.sanction}>
                        <Text style={{ flex: 1, fontSize: 13, color: colors.text }}>
                            Active: {s.type.replace(/_/g, ' ')}{s.ends_at ? ` until ${fmtDateTime(s.ends_at)}` : ' (no end date)'}{s.automatic ? ' · automatic' : ''}
                        </Text>
                        <Button label="Lift" variant="soft" onPress={() => { setReason(''); setDlgError(''); setActionDlg({ action: 'lift_sanction', sanctionId: s.id, targetId: r.reported_user.id }); }} />
                    </View>
                ))}
                {r.reported_user ? (
                    <View style={st.wrap}>
                        {Object.entries(ACTIONS).map(([k, a]) => (
                            <Button key={k} label={a.label} icon={a.icon} variant={a.danger ? 'outline' : 'soft'} style={st.actionBtn}
                                onPress={() => { setReason(''); setHours(String(a.duration || '')); setDlgError(''); setActionDlg({ action: k, targetId: r.reported_user.id }); }} />
                        ))}
                    </View>
                ) : <Text style={st.muted}>The reported account no longer exists.</Text>}
            </Card>

            {d.related_reports.length ? (
                <Card>
                    <Text style={st.section}>Other reports about this user</Text>
                    {d.related_reports.map((o) => (
                        <View key={o.id} style={st.related}>
                            <Text style={{ flex: 1, fontSize: 13 }}>{o.reference} · {o.category.replace(/_/g, ' ')} · {fmtDateTime(o.created_at)}</Text>
                            <StatusPill value={o.severity} /><StatusPill value={o.status} />
                        </View>
                    ))}
                </Card>
            ) : null}

            <Card>
                <Text style={st.section}>History</Text>
                {d.status_history.map((h, i) => (
                    <Text key={`h${i}`} style={st.hist}>{fmtDateTime(h.at)} · {h.old_status ? `${h.old_status} → ` : ''}{h.new_status}{h.reason ? ` · ${h.reason}` : ''}</Text>
                ))}
                {d.audit_log.filter((a) => a.action !== 'view_report').map((a, i) => (
                    <Text key={`a${i}`} style={st.hist}>{fmtDateTime(a.at)} · {a.action.replace(/_/g, ' ')}{a.reason ? ` · ${a.reason}` : ''}</Text>
                ))}
            </Card>

            <ConfirmDialog visible={!!statusDlg} title={`Mark as ${statusDlg?.replace('_', ' ')}?`}
                message={statusDlg === 'dismissed' ? 'A reason is required to dismiss a report. The reporter is told it was reviewed.' : 'The change is saved and kept in the report history.'}
                reason={reason} onReason={setReason} reasonRequired={statusDlg === 'dismissed'}
                reasonPlaceholder={statusDlg === 'dismissed' ? 'Why is this report being dismissed?' : 'Note (optional)'}
                busy={busy} error={dlgError} onClose={() => setStatusDlg(null)} onConfirm={changeStatus} confirmLabel="Save" />

            <ConfirmDialog visible={!!actionDlg}
                title={actionDlg?.action === 'lift_sanction' ? 'Lift this restriction?' : ACTIONS[actionDlg?.action]?.label}
                message={actionDlg?.action === 'lift_sanction' ? 'The user regains the access that was restricted.' : ACTIONS[actionDlg?.action]?.msg}
                danger={actionDlg?.action !== 'lift_sanction' && actionDlg?.action !== 'warn'}
                confirmLabel={actionDlg?.action === 'suspend_permanent' ? 'Suspend permanently' : 'Apply'}
                reason={reason} onReason={setReason} reasonRequired reasonPlaceholder="Reason (recorded in the audit log)"
                busy={busy} error={dlgError} onClose={() => setActionDlg(null)} onConfirm={runAction}>
                {ACTIONS[actionDlg?.action]?.duration ? (
                    <>
                        <Label>Duration (hours)</Label>
                        <Field value={hours} onChangeText={(v) => setHours(v.replace(/\D/g, ''))} keyboardType="number-pad" maxLength={4} />
                    </>
                ) : null}
            </ConfirmDialog>
        </ScrollView>
    );
}

const KV = ({ k, v }) => (
    <View style={st.kv}><Text style={st.k}>{k}</Text><Text style={st.v}>{v}</Text></View>
);

const st = StyleSheet.create({
    page: { padding: 14, width: '100%', maxWidth: 980, alignSelf: 'center', paddingBottom: 40 },
    titleRow: { flexDirection: 'row', alignItems: 'center', gap: 10, marginBottom: 10 },
    title: { fontSize: 22, fontWeight: '800', color: colors.text },
    sub: { fontSize: 12, color: colors.textMuted, marginTop: 2 },
    stats: { flexDirection: 'row', flexWrap: 'wrap', gap: 10, marginBottom: 14 },
    stat: { minWidth: 120, flexGrow: 1, backgroundColor: colors.surface, borderRadius: radius.lg, borderWidth: 1,
        borderColor: colors.border, padding: 14 },
    statValue: { fontSize: 24, fontWeight: '800', color: colors.text },
    statLabel: { fontSize: 12, color: colors.textMuted, marginTop: 2 },
    searchRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
    search: { flex: 1 },
    filterBtn: { padding: 8 },
    rowTop: { flexDirection: 'row', alignItems: 'center', gap: 6, flexWrap: 'wrap' },
    ref: { fontSize: 13, fontWeight: '800', color: colors.text, letterSpacing: 0.3 },
    detailRef: { fontSize: 18, fontWeight: '800', color: colors.text },
    cat: { fontSize: 15, fontWeight: '700', color: colors.text, marginTop: 8 },
    people: { fontSize: 13, color: colors.textMuted, marginTop: 4 },
    bold: { fontWeight: '700', color: colors.text },
    when: { fontSize: 12, color: colors.textSubtle, marginTop: 6 },
    pager: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, marginTop: 6 },
    pageText: { fontSize: 12, color: colors.textMuted, flex: 1, textAlign: 'center' },
    back: { flexDirection: 'row', alignItems: 'center', gap: 6, marginBottom: 10 },
    backText: { color: colors.primary, fontWeight: '700' },
    section: { fontSize: 16, fontWeight: '700', color: colors.text, marginBottom: 8 },
    kv: { flexDirection: 'row', gap: 12, paddingVertical: 6, borderBottomWidth: 1, borderBottomColor: colors.tile },
    k: { width: 110, fontSize: 13, color: colors.textMuted },
    v: { flex: 1, fontSize: 13, color: colors.text },
    muted: { fontSize: 13, color: colors.textMuted, marginBottom: 8 },
    wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
    msg: { padding: 10, borderRadius: radius.md, backgroundColor: colors.tile, marginTop: 8 },
    msgThem: { backgroundColor: '#FFF7ED' },
    msgReported: { borderWidth: 2, borderColor: colors.danger },
    msgHead: { fontSize: 11, color: colors.textMuted, marginBottom: 3 },
    msgText: { fontSize: 14, color: colors.text },
    msgMod: { fontSize: 11, color: colors.danger, marginTop: 4 },
    actionBtn: { flexGrow: 1 },
    sanction: { flexDirection: 'row', alignItems: 'center', gap: 8, padding: 10, borderRadius: radius.md,
        backgroundColor: colors.warningSoft, marginBottom: 10 },
    related: { flexDirection: 'row', alignItems: 'center', gap: 6, paddingVertical: 6, borderBottomWidth: 1, borderBottomColor: colors.tile },
    hist: { fontSize: 12, color: colors.textMuted, paddingVertical: 3 },
});
