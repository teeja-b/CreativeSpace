import AsyncStorage from '@react-native-async-storage/async-storage';
import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';

const isWeb = Platform.OS === 'web';

// Authentication secrets live in the OS keystore (Keychain / Android Keystore) on
// iOS and Android. Everything else stays in AsyncStorage. On the web there is no
// keystore, so they fall back to localStorage (the web build is for development).
export const SECURE_KEYS = new Set(['token', 'refreshToken']);
const secureKey = (key) => `ec_${key}`;   // SecureStore keys must be [A-Za-z0-9._-]

async function secureGet(key) {
  const v = await SecureStore.getItemAsync(secureKey(key));
  if (v != null) return v;
  // One-time migration from older builds that kept the token in AsyncStorage
  const legacy = await AsyncStorage.getItem(key);
  if (legacy != null) {
    await SecureStore.setItemAsync(secureKey(key), legacy);
    await AsyncStorage.removeItem(key);
  }
  return legacy;
}

export const storage = {
  async getItem(key) {
    try {
      if (isWeb) return localStorage.getItem(key);
      if (SECURE_KEYS.has(key)) return await secureGet(key);
      return await AsyncStorage.getItem(key);
    } catch (e) {
      console.error('[storage] getItem error:', e);
      return null;
    }
  },

  async setItem(key, value) {
    try {
      if (value === undefined || value === null) { await this.removeItem(key); return; }
      if (isWeb) { localStorage.setItem(key, String(value)); return; }
      if (SECURE_KEYS.has(key)) {
        await SecureStore.setItemAsync(secureKey(key), String(value));
        await AsyncStorage.removeItem(key);
        return;
      }
      await AsyncStorage.setItem(key, String(value));
    } catch (e) {
      console.error('[storage] setItem error:', e);
    }
  },

  async removeItem(key) {
    try {
      if (isWeb) { localStorage.removeItem(key); return; }
      if (SECURE_KEYS.has(key)) await SecureStore.deleteItemAsync(secureKey(key));
      await AsyncStorage.removeItem(key);
    } catch (e) {
      console.error('[storage] removeItem error:', e);
    }
  },

  async clear() {
    try {
      if (isWeb) { localStorage.clear(); return; }
      for (const k of SECURE_KEYS) await SecureStore.deleteItemAsync(secureKey(k));
      await AsyncStorage.clear();
    } catch (e) {
      console.error('[storage] clear error:', e);
    }
  },

  async getJSON(key) {
    const val = await this.getItem(key);
    if (!val) return null;
    try {
      return JSON.parse(val);
    } catch {
      return null;
    }
  },

  async setJSON(key, value) {
    await this.setItem(key, JSON.stringify(value));
  },
};
