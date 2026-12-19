// Small building blocks shared by the booking, availability and admin screens.
import { X } from 'lucide-react-native';
import { KeyboardAvoidingView, Modal, Platform, ScrollView, StyleSheet, TextInput, TouchableOpacity, View } from 'react-native';
import { Button, Text, colors, radius } from '../theme';

// Keyboard handling. The Android app runs edge-to-edge (required by Expo SDK 54), so Android no longer
// shrinks the screen when the keyboard opens: every screen with text boxes must move its own content up,
// on Android as well as iOS. Use KeyboardSafe around a screen or a modal's content.
export const KEYBOARD_BEHAVIOR = Platform.OS === 'web' ? undefined : 'padding';

export const KeyboardSafe = ({ style, children, offset = 0 }) => (
    <KeyboardAvoidingView style={[{ flex: 1 }, style]} behavior={KEYBOARD_BEHAVIOR} keyboardVerticalOffset={offset}>
        {children}
    </KeyboardAvoidingView>
);

export const Chip = ({ label, sub, active, onPress, disabled, style }) => (
    <TouchableOpacity onPress={onPress} disabled={disabled} activeOpacity={0.8}
        accessibilityRole="button" accessibilityState={{ selected: !!active, disabled: !!disabled }}
        style={[sh.chip, active && sh.chipOn, disabled && { opacity: 0.4 }, style]}>
        <Text style={[sh.chipText, active && sh.chipTextOn]}>{label}</Text>
        {sub ? <Text style={[sh.chipSub, active && sh.chipTextOn]}>{sub}</Text> : null}
    </TouchableOpacity>
);

export const Label = ({ children }) => <Text style={sh.label}>{children}</Text>;

export const Field = ({ style, ...props }) => (
    <TextInput placeholderTextColor={colors.textSubtle} {...props} style={[sh.input, props.multiline && sh.inputMulti, style]} />
);

export const Banner = ({ tone = 'info', title, text, onClose }) => {
    const palette = {
        info: [colors.primarySoft, colors.primary], success: [colors.successSoft, colors.successText],
        warning: [colors.warningSoft, colors.warning], danger: [colors.dangerSoft, colors.danger],
    }[tone] || [colors.tile, colors.text];
    return (
        <View style={[sh.banner, { backgroundColor: palette[0] }]}>
            <View style={{ flex: 1 }}>
                {title ? <Text style={[sh.bannerTitle, { color: palette[1] }]}>{title}</Text> : null}
                {text ? <Text style={sh.bannerText}>{text}</Text> : null}
            </View>
            {onClose ? <TouchableOpacity onPress={onClose} hitSlop={10}><X size={16} color={palette[1]} /></TouchableOpacity> : null}
        </View>
    );
};

const STATUS_TONES = {
    pending: ['#FEF5E7', '#B45309'], under_review: ['#E8EEFD', '#2F5BEA'], confirmed: ['#E6F7EF', '#059669'],
    resolved: ['#E6F7EF', '#059669'], completed: ['#F3F5FA', '#374151'], rejected: ['#FDECEC', '#DC2626'],
    cancelled: ['#F3F5FA', '#6B7280'], dismissed: ['#F3F5FA', '#6B7280'],
    low: ['#F3F5FA', '#6B7280'], medium: ['#FEF5E7', '#B45309'], high: ['#FDECEC', '#DC2626'], critical: ['#DC2626', '#FFFFFF'],
};
export const StatusPill = ({ value, label }) => {
    const [bg, fg] = STATUS_TONES[value] || ['#F3F5FA', '#374151'];
    return (
        <View style={[sh.status, { backgroundColor: bg }]}>
            <Text style={[sh.statusText, { color: fg }]}>{label || String(value || '').replace(/_/g, ' ')}</Text>
        </View>
    );
};

export const Dialog = ({ visible, title, onClose, children, footer, wide }) => (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
        <KeyboardSafe>
            <View style={sh.backdrop}>
                <View style={[sh.dialog, wide && { maxWidth: 760 }]}>
                    <View style={sh.dialogHead}>
                        <Text style={sh.dialogTitle}>{title}</Text>
                        <TouchableOpacity onPress={onClose} hitSlop={10} accessibilityLabel="Close"><X size={20} color={colors.text} /></TouchableOpacity>
                    </View>
                    <ScrollView style={{ maxHeight: 560 }} keyboardShouldPersistTaps="handled">{children}</ScrollView>
                    {footer ? <View style={sh.dialogFoot}>{footer}</View> : null}
                </View>
            </View>
        </KeyboardSafe>
    </Modal>
);

// Confirmation with an optional required reason
export const ConfirmDialog = ({ visible, title, message, confirmLabel = 'Confirm', danger, reason, onReason,
    reasonRequired, reasonPlaceholder = 'Reason', busy, error, onConfirm, onClose, children }) => (
    <Dialog visible={visible} title={title} onClose={onClose}
        footer={(
            <View style={sh.row}>
                <Button label="Back" variant="outline" onPress={onClose} style={{ flex: 1 }} />
                <Button label={confirmLabel} variant={danger ? 'danger' : 'primary'} loading={busy}
                    disabled={reasonRequired && !String(reason || '').trim()} onPress={onConfirm} style={{ flex: 1 }} />
            </View>
        )}>
        {message ? <Text style={sh.body}>{message}</Text> : null}
        {children}
        {onReason ? <Field value={reason} onChangeText={onReason} placeholder={reasonPlaceholder} multiline maxLength={2000} /> : null}
        {error ? <Text style={sh.error}>{error}</Text> : null}
    </Dialog>
);

export const fmtDateTime = (iso, opts = {}) => {
    if (!iso) return '';
    const d = new Date(iso);
    return d.toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', ...opts });
};

export const sh = StyleSheet.create({
    chip: { paddingHorizontal: 14, paddingVertical: 9, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border,
        backgroundColor: colors.surface, marginRight: 8, marginBottom: 8, alignItems: 'center' },
    chipOn: { backgroundColor: colors.primary, borderColor: colors.primary },
    chipText: { fontSize: 13, fontWeight: '600', color: colors.text },
    chipSub: { fontSize: 11, color: colors.textMuted, marginTop: 1 },
    chipTextOn: { color: '#fff' },
    label: { fontSize: 12, fontWeight: '700', color: colors.textMuted, textTransform: 'uppercase', marginTop: 14, marginBottom: 8 },
    input: { borderWidth: 1, borderColor: colors.border, borderRadius: radius.md, paddingHorizontal: 12, paddingVertical: 10,
        fontSize: 14, color: colors.text, backgroundColor: colors.surface },
    inputMulti: { minHeight: 84, textAlignVertical: 'top', marginTop: 8 },
    banner: { flexDirection: 'row', gap: 10, padding: 12, borderRadius: radius.md, marginBottom: 12, alignItems: 'flex-start' },
    bannerTitle: { fontSize: 13, fontWeight: '700' },
    bannerText: { fontSize: 13, color: colors.text, marginTop: 2, lineHeight: 18 },
    status: { paddingHorizontal: 10, paddingVertical: 4, borderRadius: radius.pill, alignSelf: 'flex-start' },
    statusText: { fontSize: 11, fontWeight: '700', textTransform: 'capitalize' },
    backdrop: { flex: 1, backgroundColor: 'rgba(17,24,39,0.45)', justifyContent: 'center', padding: 16 },
    dialog: { backgroundColor: colors.surface, borderRadius: radius.xl, padding: 18, width: '100%', maxWidth: 520, alignSelf: 'center' },
    dialogHead: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 },
    dialogTitle: { fontSize: 17, fontWeight: '700', color: colors.text, flex: 1, marginRight: 10 },
    dialogFoot: { marginTop: 12 },
    row: { flexDirection: 'row', gap: 10 },
    body: { fontSize: 14, color: colors.text, lineHeight: 20, marginBottom: 6 },
    error: { color: colors.danger, fontSize: 13, marginTop: 8 },
});
