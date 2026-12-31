/**
 * CourseMaterialViewer.jsx
 * Course materials are PDFs and videos, view-only: the app asks the server for a
 * short-lived link (GET /api/materials/<id>/view) and shows the file in-app.
 * PDFs open in the server's pdf.js viewer page, videos in the app's own player.
 * There are no Download / Open-in-browser buttons and no file links in the app.
 * While this screen is open, screenshots and screen recording are blocked
 * (expo-screen-capture: fully on Android; on iOS recordings and screenshots are
 * hidden where the OS allows; not possible on the web).
 * Dependencies: react-native-webview, expo-av, expo-screen-capture, @expo/vector-icons
 */

import React, { useState, useEffect } from 'react';
import {
  View,
  ScrollView,
  TouchableOpacity,
  ActivityIndicator,
  StyleSheet,
  SafeAreaView,
  BackHandler,
  Platform,
  Image,
} from 'react-native';
import { Text, colors as C, font, radius, shadow } from '../theme';
import { WebView } from 'react-native-webview';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Feather as Icon } from '@expo/vector-icons';
import { Video, ResizeMode } from 'expo-av';
import { API_URL as CONFIG_API_URL } from '../utils/config';
import { getFreshAccessToken } from '../utils/auth';
import { requireOptionalNativeModule } from 'expo';

// Load expo-screen-capture only if this build of the app contains it, so an older
// APK without the native part keeps working (it just can't block screenshots).
let ScreenCapture = null;
if (Platform.OS !== 'web' && requireOptionalNativeModule('ExpoScreenCapture')) {
  try { ScreenCapture = require('expo-screen-capture'); } catch { ScreenCapture = null; }
}
const CAPTURE_KEY = 'course-materials';

const CourseMaterialsViewer = ({ course, onClose, API_URL = CONFIG_API_URL }) => {
  const [sections, setSections] = useState([]);
  const [loading, setLoading] = useState(true);
  const [selectedMaterial, setSelectedMaterial] = useState(null);
  const [expandedSections, setExpandedSections] = useState({});
  // { loading, kind, src, error } for the material being viewed
  const [viewer, setViewer] = useState(null);
  const [playerVisible, setPlayerVisible] = useState(false);

  const courseId = course?.course_id ?? course?.id;
  // Android draws modals edge-to-edge (under the status bar and the
  // navigation buttons), and React Native's SafeAreaView only pads on iOS,
  // so pad by the system-bar insets ourselves - same approach as App.jsx.
  const insets = useSafeAreaInsets();
  const sysPad = Platform.OS === 'android' ? { paddingTop: insets.top, paddingBottom: insets.bottom } : null;

  useEffect(() => {
    if (courseId) fetchSections();
  }, [courseId]);

  // Android back button closes the player first (it is no longer a Modal).
  useEffect(() => {
    if (!playerVisible || Platform.OS !== 'android') return undefined;
    const sub = BackHandler.addEventListener('hardwareBackPress', () => { closePlayer(); return true; });
    return () => sub.remove();
  }, [playerVisible]);

  // No screenshots or screen recording while the student is in the course materials.
  useEffect(() => {
    if (!ScreenCapture) {
      if (Platform.OS !== 'web') console.warn('[COURSE] expo-screen-capture is not in this build: screenshots are NOT blocked. Run "npx expo install expo-screen-capture" and rebuild the app.');
      return undefined;
    }
    ScreenCapture.preventScreenCaptureAsync(CAPTURE_KEY)
      .then(() => console.log('[COURSE] screenshot blocking on'))
      .catch((e) => console.warn('[COURSE] screenshot blocking failed:', e?.message));
    return () => { ScreenCapture.allowScreenCaptureAsync(CAPTURE_KEY).catch(() => {}); };
  }, []);

  const fetchSections = async () => {
    setLoading(true);
    try {
      const response = await fetch(`${API_URL}/api/courses/${courseId}/sections`);
      if (!response.ok) throw new Error('Failed to fetch sections');
      const data = await response.json();
      setSections(data.sections || []);
      const expanded = {};
      (data.sections || []).forEach(s => { expanded[s.id] = true; });
      setExpandedSections(expanded);
    } catch (error) {
      console.error(error);
      setSections([]);
    } finally {
      setLoading(false);
    }
  };

  /** 'pdf' | 'video' | null. The server says what each material is; it sends no file links. */
  const kindOf = (m) => m?.kind || (['pdf', 'video'].includes(m?.type) ? m.type : null);

  // ─── Handlers ────────────────────────────────────────────────────
  const handleViewMaterial = async (material) => {
    if (!kindOf(material)) return;
    setSelectedMaterial(material);
    setViewer({ loading: true });
    setPlayerVisible(true);
    try {
      const token = await getFreshAccessToken(30);
      const res = await fetch(`${API_URL}/api/materials/${material.id}/view`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.message || 'This material could not be opened.');
      setViewer({
        kind: data.kind,
        src: `${API_URL}${data.kind === 'pdf' ? data.viewer_url : data.content_url}`,
        loading: true,
      });
    } catch (e) {
      setViewer({ error: e.message || 'This material could not be opened.' });
    }
  };

  const closePlayer = () => {
    setPlayerVisible(false);
    setViewer(null);
  };

  const toggleSection = (sectionId) => {
    setExpandedSections(prev => ({ ...prev, [sectionId]: !prev[sectionId] }));
  };

  const getMaterialColor = (type) => {
    switch (type) {
      case 'video': return '#EF4444';
      case 'pdf': return '#DC2626';
      case 'image': return '#3B82F6';
      case 'presentation': return '#F97316';
      case 'document': return '#059669';
      default: return '#6B7280';
    }
  };

  const getMaterialIconName = (type) => {
    switch (type) {
      case 'video': return 'video';
      case 'pdf': return 'file-text';
      case 'image': return 'image';
      case 'presentation': return 'monitor';
      case 'document': return 'file-text';
      default: return 'file';
    }
  };

  // ─── Material Player Modal (view only) ──────────────────────────
  const renderPlayerModal = () => {
    if (!selectedMaterial || !playerVisible) return null;
    const v = viewer || {};
    const done = () => setViewer(cur => (cur && !cur.error ? { ...cur, loading: false } : cur));
    const fail = (msg) => setViewer({ error: msg || 'This material could not be loaded. Close it and try again.' });
    const apiOrigin = (v.src || '').split('/api/')[0];

    const renderBody = () => {
      if (v.error) {
        return (
          <View style={styles.errorContainer}>
            <Icon name="alert-circle" size={40} color="#FBBF24" />
            <Text style={styles.errorTitle}>Can't open this material</Text>
            <Text style={styles.errorSub}>{v.error}</Text>
          </View>
        );
      }
      if (!v.src) return null;

      if (v.kind === 'video') {
        if (Platform.OS === 'web') {
          return React.createElement('video', {
            key: v.src,
            src: v.src,
            controls: true,
            autoPlay: true,
            playsInline: true,
            controlsList: 'nodownload noremoteplayback',   // hides the browser's Download option
            disablePictureInPicture: true,
            onContextMenu: (e) => e.preventDefault(),      // no right-click "Save video as"
            onLoadedData: done,
            onError: () => fail('This video could not be played. Check your connection and try again.'),
            style: { width: '100%', height: '100%', backgroundColor: '#000' },
          });
        }
        return (
          <Video
            key={v.src}
            source={{ uri: v.src }}
            style={styles.video}
            useNativeControls
            shouldPlay
            resizeMode={ResizeMode.CONTAIN}
            onReadyForDisplay={done}
            onLoad={done}
            onError={() => fail('This video could not be played. Check your connection and try again.')}
          />
        );
      }

      // PDF: the server's own viewer page (pdf.js), which has no download or print button.
      if (Platform.OS === 'web') {
        return React.createElement('iframe', {
          key: v.src,
          src: v.src,
          title: selectedMaterial.title || 'PDF',
          sandbox: 'allow-scripts allow-same-origin',      // no downloads, pop-ups or navigation
          onLoad: done,
          style: { border: 0, width: '100%', height: '100%', flex: 1, backgroundColor: '#525659' },
        });
      }
      return (
        <WebView
          key={v.src}
          source={{ uri: v.src }}
          style={styles.webview}
          originWhitelist={['https://*', 'http://*']}
          javaScriptEnabled
          setSupportMultipleWindows={false}
          allowFileAccess={false}
          allowsLinkPreview={false}
          // Stay on the viewer page: never navigate or open anything else.
          onShouldStartLoadWithRequest={(req) => !!apiOrigin && req.url.startsWith(apiOrigin)}
          onMessage={(e) => {
            try {
              const m = JSON.parse(e.nativeEvent.data);
              if (m.type === 'loaded') done();
              if (m.type === 'error') fail();
            } catch { /* ignore */ }
          }}
          onLoadEnd={done}
          onError={() => fail()}
          onHttpError={() => fail()}
        />
      );
    };

    return (
      // Not a <Modal>: on Android a Modal is a separate window that screenshot blocking does
      // not cover. Drawn as a full-screen layer inside the main window instead.
      <View style={styles.playerLayer}>
        <SafeAreaView style={[styles.playerModal, sysPad]}>
          <View style={styles.playerHeader}>
            <View style={styles.playerHeaderLeft}>
              <Text style={styles.playerTitle} numberOfLines={1}>{selectedMaterial.title}</Text>
              {selectedMaterial.description ? (
                <Text style={styles.playerDesc} numberOfLines={1}>{selectedMaterial.description}</Text>
              ) : null}
            </View>
            <TouchableOpacity onPress={closePlayer} style={styles.playerClose}>
              <Icon name="x" size={22} color="#fff" />
            </TouchableOpacity>
          </View>

          <View style={styles.playerContent}>
            {renderBody()}
            {v.loading && !v.error && (
              <View style={styles.loadingOverlay} pointerEvents="none">
                <ActivityIndicator size="large" color="#8FA8F5" />
                <Text style={styles.loadingText}>Loading…</Text>
              </View>
            )}
          </View>

          <View style={styles.viewOnlyBar}>
            <Icon name="lock" size={12} color="#9CA3AF" />
            <Text style={styles.viewOnlyText}>View only. Course materials can't be downloaded.</Text>
          </View>
        </SafeAreaView>
      </View>
    );
  };

  // ─── Main Screen ─────────────────────────────────────────────────
  return (
    <View style={styles.root}>
    <SafeAreaView style={[styles.container, sysPad]}>
      <View style={styles.courseHeader}>
        <TouchableOpacity onPress={onClose} style={styles.closeBtn}>
          <Icon name="arrow-left" size={22} color={C.text} />
        </TouchableOpacity>
        <View style={styles.courseHeaderText}>
          <Text style={styles.courseTitle} numberOfLines={1}>{course.title}</Text>
          <Text style={styles.courseSubtitle} numberOfLines={1}>
            {course.tutor_name} · {course.category}
          </Text>
        </View>
        {course.progress >= 100 && (
          <View style={styles.doneBadge}>
            <Icon name="award" size={12} color="#14532D" />
            <Text style={styles.doneText}>Done</Text>
          </View>
        )}
      </View>
      <View style={styles.progressBg}>
        <View style={[styles.progressFill, { width: `${course.progress || 0}%` }]} />
      </View>

      <ScrollView contentContainerStyle={styles.scrollContent}>
        {course.description ? (
          <View style={styles.descCard}>
            <View style={styles.descHeader}>
              <Icon name="book-open" size={16} color="#2F5BEA" />
              <Text style={styles.descTitle}>About This Course</Text>
            </View>
            <Text style={styles.descText}>{course.description}</Text>
          </View>
        ) : null}

        <Text style={styles.sectionHeading}>Course Content</Text>

        {loading ? (
          <View style={styles.centered}>
            <ActivityIndicator size="large" color="#2F5BEA" />
            <Text style={styles.loadingLabel}>Loading content…</Text>
          </View>
        ) : sections.length === 0 ? (
          <View style={styles.emptyBox}>
            <Icon name="book-open" size={40} color="#D5DCEA" />
            <Text style={styles.emptyText}>No content uploaded yet</Text>
            <Text style={styles.emptySubtext}>Check back later</Text>
          </View>
        ) : (
          sections.map((section, sectionIndex) => (
            <View key={section.id} style={styles.sectionCard}>
              <TouchableOpacity style={styles.sectionHeader} onPress={() => toggleSection(section.id)}>
                <View style={styles.sectionHeaderLeft}>
                  <Text style={styles.sectionTitle}>
                    Section {sectionIndex + 1}: {section.title}
                  </Text>
                  {section.description ? <Text style={styles.sectionDesc}>{section.description}</Text> : null}
                  <Text style={styles.sectionCount}>
                    {section.materials?.length || 0} material{section.materials?.length !== 1 ? 's' : ''}
                  </Text>
                </View>
                <Icon name={expandedSections[section.id] ? 'chevron-up' : 'chevron-down'} size={16} color="#9CA3AF" />
              </TouchableOpacity>

              {expandedSections[section.id] && (
                section.materials?.length > 0 ? (
                  section.materials.map((material, matIndex) => (
                    <View
                      key={material.id}
                      style={[
                        styles.materialRow,
                        selectedMaterial?.id === material.id && styles.materialRowActive,
                      ]}
                    >
                      <View style={[styles.matIconBox, { backgroundColor: getMaterialColor(kindOf(material)) + '20' }]}>
                        <Icon name={getMaterialIconName(kindOf(material))} size={20} color={getMaterialColor(kindOf(material))} />
                      </View>
                      <View style={styles.matInfo}>
                        <Text style={styles.matTitle}>
                          {sectionIndex + 1}.{matIndex + 1} {material.title}
                        </Text>
                        {material.description ? <Text style={styles.matDesc}>{material.description}</Text> : null}
                        <View style={styles.matMeta}>
                          <View style={styles.metaTag}><Text style={styles.metaText}>{kindOf(material) === 'video' ? 'Video' : kindOf(material) === 'pdf' ? 'PDF' : 'Unavailable'}</Text></View>
                          {material.duration > 0 && (
                            <View style={styles.metaTag}>
                              <Icon name="clock" size={11} color="#9CA3AF" />
                              <Text style={styles.metaText}> {material.duration} min</Text>
                            </View>
                          )}
                          {material.file_size > 0 && (
                            <View style={styles.metaTag}>
                              <Text style={styles.metaText}>{(material.file_size / 1024 / 1024).toFixed(1)} MB</Text>
                            </View>
                          )}
                        </View>
                        <View style={styles.matActions}>
                          {kindOf(material) ? (
                            <TouchableOpacity style={styles.viewBtn} onPress={() => handleViewMaterial(material)}>
                              <Icon name={kindOf(material) === 'video' ? 'play' : 'eye'} size={13} color="#fff" />
                              <Text style={styles.viewBtnText}>{kindOf(material) === 'video' ? 'Watch' : 'Read'}</Text>
                            </TouchableOpacity>
                          ) : (
                            <Text style={styles.metaText}>This file type is no longer supported.</Text>
                          )}
                        </View>
                      </View>
                    </View>
                  ))
                ) : (
                  <View style={styles.emptySection}>
                    <Icon name="file-text" size={28} color="#E6EAF2" />
                    <Text style={styles.emptySectionText}>No materials in this section yet</Text>
                  </View>
                )
              )}
            </View>
          ))
        )}

        <View style={styles.legendCard}>
          <Text style={styles.legendTitle}>Legend</Text>
          <View style={styles.legendGrid}>
            {[
              { type: 'video', label: 'Video', icon: 'video', color: '#EF4444' },
              { type: 'pdf', label: 'PDF', icon: 'file-text', color: '#DC2626' },
            ].map(item => (
              <View key={item.type} style={styles.legendItem}>
                <Icon name={item.icon} size={14} color={item.color} />
                <Text style={styles.legendLabel}>{item.label}</Text>
              </View>
            ))}
          </View>
        </View>
      </ScrollView>

    </SafeAreaView>
    {renderPlayerModal()}
    </View>
  );
};

const styles = StyleSheet.create({
  video: { flex: 1, width: '100%', backgroundColor: '#000' },
  viewOnlyBar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6, paddingVertical: 8, backgroundColor: '#111827' },
  viewOnlyText: { fontSize: 12, color: '#9CA3AF' },
  container: { flex: 1, backgroundColor: C.bg },

  courseHeader: { backgroundColor: '#FFFFFF', flexDirection: 'row', alignItems: 'center', paddingHorizontal: 12, paddingVertical: 12, gap: 10, borderBottomWidth: 1, borderBottomColor: C.border },
  closeBtn: { padding: 4 },
  courseHeaderText: { flex: 1 },
  courseTitle: { color: C.text, fontWeight: '700', fontSize: 15 },
  courseSubtitle: { color: C.textMuted, fontSize: 12, marginTop: 2 },
  doneBadge: { flexDirection: 'row', alignItems: 'center', backgroundColor: '#4ADE80', paddingHorizontal: 8, paddingVertical: 4, borderRadius: 99, gap: 4 },
  doneText: { fontSize: 11, color: '#14532D', fontWeight: '700' },
  progressBg: { height: 4, backgroundColor: C.primaryRing },
  progressFill: { height: 4, backgroundColor: C.primary },

  scrollContent: { width: '100%', maxWidth: 760, alignSelf: 'center', padding: 12, paddingBottom: 32 },

  descCard: { backgroundColor: C.primarySoft, borderRadius: 16, padding: 14, borderWidth: 1, borderColor: C.primaryRing, marginBottom: 14 },
  descHeader: { flexDirection: 'row', alignItems: 'center', gap: 6, marginBottom: 6 },
  descTitle: { fontWeight: '700', fontSize: 13, color: C.text },
  descText: { fontSize: 13, color: '#374151', lineHeight: 19 },

  sectionHeading: { fontSize: 15, fontWeight: '700', color: C.text, marginBottom: 10 },

  centered: { alignItems: 'center', paddingVertical: 40 },
  loadingLabel: { color: C.textMuted, fontSize: 13, marginTop: 10 },
  emptyBox: { alignItems: 'center', paddingVertical: 40, backgroundColor: C.tile, borderRadius: 16 },
  emptyText: { color: C.textMuted, fontSize: 13, marginTop: 8 },
  emptySubtext: { color: C.textSubtle, fontSize: 11, marginTop: 2 },

  sectionCard: { backgroundColor: '#fff', borderRadius: radius.lg, borderWidth: 1, borderColor: C.border, marginBottom: 10, overflow: 'hidden', ...shadow },
  sectionHeader: { backgroundColor: C.tile, paddingHorizontal: 14, paddingVertical: 12, flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between', borderBottomWidth: 1, borderBottomColor: C.primarySoft },
  sectionHeaderLeft: { flex: 1, marginRight: 8 },
  sectionTitle: { fontWeight: '700', fontSize: 13, color: C.text },
  sectionDesc: { fontSize: 11, color: C.textMuted, marginTop: 2 },
  sectionCount: { fontSize: 11, color: C.textSubtle, marginTop: 2 },

  materialRow: { flexDirection: 'row', alignItems: 'flex-start', padding: 12, borderTopWidth: 1, borderTopColor: C.tile, backgroundColor: '#fff' },
  materialRowActive: { backgroundColor: C.tile },
  matIconBox: { width: 36, height: 36, borderRadius: 8, alignItems: 'center', justifyContent: 'center', marginRight: 10, flexShrink: 0 },
  matInfo: { flex: 1 },
  matTitle: { fontWeight: '600', fontSize: 13, color: C.text },
  matDesc: { fontSize: 11, color: C.textMuted, marginTop: 2 },
  matMeta: { flexDirection: 'row', flexWrap: 'wrap', gap: 4, marginTop: 4 },
  metaTag: { flexDirection: 'row', alignItems: 'center', backgroundColor: C.tile, paddingHorizontal: 6, paddingVertical: 2, borderRadius: radius.pill },
  metaText: { fontSize: 10, color: C.textMuted, textTransform: 'capitalize' },
  matActions: { flexDirection: 'row', gap: 6, marginTop: 8 },
  viewBtn: { flexDirection: 'row', alignItems: 'center', gap: 4, backgroundColor: C.primary, paddingHorizontal: 10, paddingVertical: 6, borderRadius: radius.md, flex: 1, justifyContent: 'center' },
  saveBtn: { flexDirection: 'row', alignItems: 'center', gap: 4, backgroundColor: '#3B82F6', paddingHorizontal: 10, paddingVertical: 6, borderRadius: radius.md, justifyContent: 'center' },
  viewBtnText: { color: '#fff', fontSize: 11, fontWeight: '600' },

  emptySection: { alignItems: 'center', paddingVertical: 24 },
  emptySectionText: { fontSize: 11, color: C.textSubtle, marginTop: 4 },

  legendCard: { backgroundColor: '#fff', borderRadius: radius.lg, borderWidth: 1, borderColor: C.border, padding: 14, marginTop: 8, ...shadow },
  legendTitle: { fontWeight: '700', fontSize: 13, color: C.text, marginBottom: 10 },
  legendGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  legendItem: { flexDirection: 'row', alignItems: 'center', gap: 5, width: '45%' },
  legendLabel: { fontSize: 12, color: '#4B5563' },
  offlineBadge: { flexDirection: 'row', alignItems: 'flex-start', gap: 8, backgroundColor: C.primarySoft, borderWidth: 1, borderColor: C.primaryRing, borderRadius: 12, padding: 10, marginTop: 10 },
  offlineText: { flex: 1 },
  offlineTitle: { fontSize: 12, fontWeight: '700', color: '#1E3A5F' },
  offlineSub: { fontSize: 11, color: '#3B82F6', marginTop: 2 },

  root: { flex: 1 },
  playerLayer: { ...StyleSheet.absoluteFillObject, zIndex: 100, elevation: 100, backgroundColor: C.text },
  playerModal: { flex: 1, backgroundColor: C.text },
  playerHeader: { backgroundColor: C.text, flexDirection: 'row', alignItems: 'center', paddingHorizontal: 14, paddingVertical: 12 },
  playerHeaderLeft: { flex: 1, marginRight: 10 },
  playerTitle: { color: '#fff', fontWeight: '600', fontSize: 14 },
  playerDesc: { color: C.textSubtle, fontSize: 11, marginTop: 2 },
  playerClose: { padding: 6 },
  playerContent: { flex: 1, position: 'relative', backgroundColor: '#fff' },
  webview: { flex: 1, backgroundColor: 'transparent' },
  imageWrap: { flex: 1, backgroundColor: '#000', alignItems: 'center', justifyContent: 'center' },
  imagePreview: { width: '100%', height: '100%' },
  loadingOverlay: { ...StyleSheet.absoluteFillObject, alignItems: 'center', justifyContent: 'center', backgroundColor: C.text, zIndex: 10 },
  loadingText: { color: C.textSubtle, fontSize: 12, marginTop: 8 },
  errorContainer: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: 24, backgroundColor: C.text },
  errorTitle: { color: '#fff', fontSize: 14, fontWeight: '600', marginTop: 12 },
  errorSub: { color: C.textSubtle, fontSize: 12, marginTop: 6, textAlign: 'center' },
  errorButtons: { flexDirection: 'row', gap: 10, marginTop: 16 },
  playerActions: { backgroundColor: C.text, flexDirection: 'row', padding: 12, gap: 10 },
  actionBtn: { flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', paddingVertical: 10, borderRadius: radius.md, gap: 6 },
  btnBlue: { backgroundColor: C.primary, flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 16, paddingVertical: 10, borderRadius: radius.md },
  btnGreen: { backgroundColor: C.successText, flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 16, paddingVertical: 10, borderRadius: radius.md },
  btnText: { color: '#fff', fontSize: 13, fontWeight: '600' },
});

export default CourseMaterialsViewer;