// In-app ringtone, used only while the in-app incoming-call screen is visible.
// (When the app is in the background the notification channel rings instead.)
import { Audio } from 'expo-av';

let sound = null;
let generation = 0;

export async function playRingtone() {
    const mine = ++generation;
    if (sound) return;
    try {
        await Audio.setAudioModeAsync({ playsInSilentModeIOS: true, shouldDuckAndroid: false, staysActiveInBackground: false });
    } catch (e) {
        console.warn('[RINGTONE] audio mode not set (playing anyway):', e?.message);
    }
    try {
        const { sound: s } = await Audio.Sound.createAsync(require('../assets/ringtone.wav'), { isLooping: true, volume: 1.0 });
        if (mine !== generation) { await s.unloadAsync(); return; }     // stopped while loading
        sound = s;
        await s.playAsync();
    } catch (e) {
        console.warn('[RINGTONE] play failed:', e?.message);
    }
}

export async function stopRingtone() {
    generation++;
    const s = sound;
    sound = null;
    if (!s) return;
    try {
        await s.stopAsync();
        await s.unloadAsync();
    } catch (e) {
        console.warn('[RINGTONE] stop failed:', e?.message);
    }
}
