// Chat attachments: pick a file, upload it, then the caller sends the returned
// file_url over the socket (backend/app.py: POST /api/messages/upload, then
// the 'send_message' socket event accepts file_url / file_type / file_name).
import * as DocumentPicker from 'expo-document-picker';
import { Platform } from 'react-native';

import { getFreshAccessToken } from './auth';
import { API_URL } from './config';

export const MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024; // same limit as the server

const PICK_TYPES = [
    'image/*',
    'application/pdf',
    'application/msword',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'text/plain',
];

/**
 * Opens the file picker. Resolves to { uri, name, type, size } or null if cancelled.
 * Throws an Error with a user-facing message if the file is too large.
 */
export async function pickAttachment() {
    const result = await DocumentPicker.getDocumentAsync({ type: PICK_TYPES, copyToCacheDirectory: true });
    if (result.canceled || !result.assets?.[0]) return null;
    const a = result.assets[0];
    if (a.size && a.size > MAX_ATTACHMENT_BYTES) throw new Error('Files can be at most 10 MB.');
    return { uri: a.uri, name: a.name || 'attachment', type: a.mimeType || guessType(a.name), size: a.size };
}

function guessType(name = '') {
    const ext = name.split('.').pop().toLowerCase();
    return ({
        jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', gif: 'image/gif', webp: 'image/webp',
        heic: 'image/heic', pdf: 'application/pdf', txt: 'text/plain', m4a: 'audio/m4a',
        doc: 'application/msword',
        docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    })[ext] || 'application/octet-stream';
}

/**
 * Uploads a picked file. Resolves to { file_url, file_name, file_size, file_type }.
 * Throws an Error with a user-facing message on failure (chat closed, too large, server error).
 */
export async function uploadChatAttachment(file, conversationId) {
    const token = await getFreshAccessToken(30);
    if (!token) throw new Error('Please sign in again.');

    const form = new FormData();
    const type = file.type || guessType(file.name);
    if (Platform.OS === 'web') {
        // On web the picker gives a blob: URL; FormData needs the real Blob.
        const blob = await (await fetch(file.uri)).blob();
        form.append('file', blob, file.name || 'attachment');
    } else {
        form.append('file', { uri: file.uri, name: file.name || 'attachment', type });
    }
    if (conversationId != null && /^\d+$/.test(String(conversationId))) {
        form.append('conversation_id', String(conversationId));
    }

    let res;
    try {
        // Do NOT set Content-Type: fetch adds the multipart boundary itself.
        res = await fetch(`${API_URL}/api/messages/upload`, {
            method: 'POST',
            headers: { Authorization: `Bearer ${token}` },
            body: form,
        });
    } catch {
        throw new Error('Could not reach the server. Check your connection and try again.');
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.file_url) {
        if (res.status === 403) throw new Error(data.message || 'You can only send files while the chat is open.');
        if (res.status === 413) throw new Error('Files can be at most 10 MB.');
        throw new Error(data.message || data.error || `Upload failed (${res.status}).`);
    }
    return data;
}
