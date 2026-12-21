// MOCK QR payment for a confirmed booking. A TEST SIMULATION: no payment provider, no real money.
// Shows a one-time QR code (valid ~15 min) and a scanner; "Paid" skips the camera. Either way the
// server checks the booking, the token and that it hasn't been paid already (mock_payment.py).
//
// Needs: npx expo install expo-camera react-native-qrcode-svg
// The camera is native code: it only exists in an app build made after expo-camera was installed.
// It is loaded lazily and only when present, so an older build still works ("Paid" button) instead
// of crashing at start-up with "Cannot find native module 'ExpoCamera'".
import { requireOptionalNativeModule } from 'expo';
import { CheckCircle, QrCode, RefreshCw, ScanLine, X } from 'lucide-react-native';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Modal, Platform, ScrollView, StyleSheet, TouchableOpacity, View } from 'react-native';
import QRCodeSvg from 'react-native-qrcode-svg';
import { Button, Text, colors } from '../theme';
import { api } from '../utils/auth';
import { Banner, KeyboardSafe, fmtDateTime } from './shared';

// true when this build contains the camera's native module (always true on web)
const CAMERA_AVAILABLE = Platform.OS === 'web' || !!requireOptionalNativeModule('ExpoCamera');

// Rendered only when CAMERA_AVAILABLE, so expo-camera is never loaded in a build without it.
function QrScanner({ onScanned, onDenied, paused }) {
    const { CameraView, useCameraPermissions } = require('expo-camera');
    const [permission, requestPermission] = useCameraPermissions();
    useEffect(() => {
        if (permission && !permission.granted) {
            if (permission.canAskAgain) requestPermission().then(p => { if (!p?.granted) onDenied(); });
            else onDenied();
        }
    }, [permission?.granted, permission?.canAskAgain]);
    if (!permission?.granted) {
        return <View style={st.cameraWrap}><ActivityIndicator color="#fff" style={{ marginTop: 110 }} /></View>;
    }
    return (
        <View style={st.cameraWrap}>
            <CameraView style={StyleSheet.absoluteFill} facing="back"
                barcodeScannerSettings={{ barcodeTypes: ['qr'] }}
                onBarcodeScanned={paused ? undefined : onScanned} />
            <View style={st.scanFrame} pointerEvents="none" />
            <Text style={st.scanHint}>Point the camera at the payment QR code</Text>
        </View>
    );
}

const money = (amount, currency) => (amount == null ? null : `${currency || 'MUR'} ${Number(amount).toLocaleString(undefined, { maximumFractionDigits: 2 })}`);

export default function MockPayment({ booking, onClose, onPaid }) {
    const [qr, setQr] = useState(null);
    const [loading, setLoading] = useState(true);
    const [paying, setPaying] = useState(false);
    const [error, setError] = useState('');
    const [done, setDone] = useState(false);
    const [scanning, setScanning] = useState(false);
    const [secondsLeft, setSecondsLeft] = useState(0);
    const scannedRef = useRef(false);

    const newCode = useCallback(async () => {
        setLoading(true); setError(''); setScanning(false); scannedRef.current = false;
        try {
            const d = await api(`/api/bookings/${booking.id}/payment/qr`, { method: 'POST' });
            setQr(d);
        } catch (e) {
            if (e.error === 'already_paid') setDone(true);
            else setError(e.message);
        } finally { setLoading(false); }
    }, [booking.id]);

    useEffect(() => { newCode(); }, [newCode]);

    // countdown to the code's expiry
    useEffect(() => {
        if (!qr?.expires_at) return undefined;
        const tick = () => setSecondsLeft(Math.max(0, Math.round((new Date(qr.expires_at) - Date.now()) / 1000)));
        tick();
        const t = setInterval(tick, 1000);
        return () => clearInterval(t);
    }, [qr?.expires_at]);

    const confirm = async (method, value) => {
        if (paying) return;
        setPaying(true); setError('');
        try {
            await api(`/api/bookings/${booking.id}/payment/confirm`, { method: 'POST', body: { method, token: value } });
            setDone(true); setScanning(false);
            onPaid?.();
        } catch (e) {
            if (e.error === 'already_paid') { setDone(true); onPaid?.(); }
            else setError(e.message);
            scannedRef.current = false;
        } finally { setPaying(false); }
    };

    const startScan = () => {
        setError('');
        scannedRef.current = false;
        setScanning(true);
    };
    const onCameraDenied = () => {
        setScanning(false);
        setError('Camera permission is needed to scan. You can tap "Paid" instead.');
    };

    const onScanned = ({ data }) => {
        if (scannedRef.current || !data) return;
        scannedRef.current = true;                    // the camera fires many times per second
        if (!String(data).startsWith('EDUCONNECT-MOCKPAY:')) {
            setError('That is not an EduConnect test payment code.');
            setTimeout(() => { scannedRef.current = false; }, 1500);
            return;
        }
        confirm('scan', data);
    };

    const expired = qr && secondsLeft <= 0;
    const amount = money(qr?.amount, qr?.currency);

    return (
        <Modal visible animationType="slide" onRequestClose={onClose} statusBarTranslucent>
            <KeyboardSafe style={st.screen}>
                <View style={st.head}>
                    <Text style={st.headTitle}>Pay for your session</Text>
                    <TouchableOpacity onPress={onClose} hitSlop={10} accessibilityLabel="Close"><X size={20} color={colors.text} /></TouchableOpacity>
                </View>
                <ScrollView contentContainerStyle={st.content}>
                    <View style={st.mockTag}>
                        <Text style={st.mockTagText}>TEST PAYMENT · MOCK SIMULATION · NO REAL MONEY IS CHARGED</Text>
                    </View>

                    <Text style={st.subject}>{booking.subject}{booking.topic ? ` · ${booking.topic}` : ''}</Text>
                    <Text style={st.meta}>with {booking.tutor?.name} · {fmtDateTime(booking.start_at)} · {booking.duration_minutes} min</Text>
                    {amount ? <Text style={st.amount}>{amount}</Text> : null}

                    {done ? (
                        <View style={st.doneBox}>
                            <CheckCircle size={48} color={colors.success} />
                            <Text style={st.doneTitle}>Payment complete</Text>
                            <Text style={st.doneText}>Your session is booked. Chat with {booking.tutor?.name || 'your tutor'} opens when the session starts and closes when it ends.</Text>
                            <Button label="Done" onPress={onClose} style={{ alignSelf: 'stretch' }} />
                        </View>
                    ) : loading ? (
                        <ActivityIndicator color={colors.primary} style={{ marginVertical: 40 }} />
                    ) : !qr ? (
                        <View style={{ gap: 12, marginTop: 16 }}>
                            <Banner tone="danger" text={error || 'Could not create a payment code.'} />
                            <Button label="Try again" icon={RefreshCw} variant="soft" onPress={newCode} />
                        </View>
                    ) : (
                        <>
                            {scanning && CAMERA_AVAILABLE ? (
                                <QrScanner onScanned={onScanned} onDenied={onCameraDenied} paused={paying} />
                            ) : (
                                <View style={[st.qrBox, expired && { opacity: 0.25 }]}>
                                    <QRCodeSvg value={qr.qr_payload} size={200} />
                                </View>
                            )}
                            <Text style={[st.expiry, expired && { color: colors.danger }]}>
                                {expired ? 'This code has expired.' : `Code valid for ${Math.floor(secondsLeft / 60)}:${String(secondsLeft % 60).padStart(2, '0')}`}
                            </Text>

                            {error ? <Banner tone="danger" text={error} /> : null}

                            {expired ? (
                                <Button label="Get a new code" icon={RefreshCw} onPress={newCode} />
                            ) : (
                                <View style={{ gap: 10 }}>
                                    {!CAMERA_AVAILABLE ? (
                                        <Text style={st.note}>The scanner needs the latest app build. Tap "Paid" to continue.</Text>
                                    ) : scanning ? (
                                        <Button label="Show QR code" icon={QrCode} variant="outline" onPress={() => setScanning(false)} />
                                    ) : (
                                        <Button label="Scan QR code" icon={ScanLine} variant="outline" onPress={startScan}
                                            disabled={Platform.OS === 'web' && !navigator?.mediaDevices} />
                                    )}
                                    <Button label="Paid" icon={CheckCircle} loading={paying} onPress={() => confirm('button', qr.token)} />
                                    <Text style={st.note}>
                                        Test mode: tap "Paid" to simulate a successful payment, or scan this code from another
                                        device. Nothing is charged.
                                    </Text>
                                </View>
                            )}
                        </>
                    )}
                </ScrollView>
            </KeyboardSafe>
        </Modal>
    );
}

const st = StyleSheet.create({
    screen: { flex: 1, backgroundColor: colors.bg },
    head: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: 16, paddingTop: 48,
            borderBottomWidth: 1, borderBottomColor: colors.border, backgroundColor: '#fff' },
    headTitle: { fontSize: 18, fontWeight: '800', color: colors.text },
    content: { padding: 16, gap: 12, width: '100%', maxWidth: 480, alignSelf: 'center' },
    mockTag: { backgroundColor: '#FEF5E7', borderRadius: 8, paddingVertical: 6, paddingHorizontal: 10, alignSelf: 'flex-start' },
    mockTagText: { fontSize: 11, fontWeight: '800', color: '#B45309', letterSpacing: 0.3 },
    subject: { fontSize: 18, fontWeight: '700', color: colors.text },
    meta: { fontSize: 13, color: colors.textMuted },
    amount: { fontSize: 26, fontWeight: '800', color: colors.text, marginTop: 4 },
    qrBox: { alignSelf: 'center', padding: 16, backgroundColor: '#fff', borderRadius: 16, borderWidth: 1, borderColor: colors.border, marginTop: 8 },
    cameraWrap: { alignSelf: 'center', width: 260, height: 260, borderRadius: 16, overflow: 'hidden', backgroundColor: '#000', marginTop: 8 },
    scanFrame: { position: 'absolute', top: 40, left: 40, right: 40, bottom: 40, borderWidth: 3, borderColor: '#fff', borderRadius: 12 },
    scanHint: { position: 'absolute', bottom: 8, left: 0, right: 0, textAlign: 'center', color: '#fff', fontSize: 12 },
    expiry: { textAlign: 'center', fontSize: 13, color: colors.textMuted, fontVariant: ['tabular-nums'] },
    note: { fontSize: 12, color: colors.textMuted, textAlign: 'center', lineHeight: 17 },
    doneBox: { alignItems: 'center', gap: 10, marginTop: 24 },
    doneTitle: { fontSize: 20, fontWeight: '800', color: colors.text },
    doneText: { fontSize: 14, color: colors.textMuted, textAlign: 'center', marginBottom: 8 },
});
