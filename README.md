# EduConnect

Expo SDK 54 (React Native 0.81) app in `src/`, Flask backend in `backend/`.

> SDK 54 is deliberate: the app uses `expo-av` (ringtone and call audio), which later Expo SDKs no longer ship.

## First-time setup

### 1. Things you must put back (not in this zip)

| File | Where to get it | Put it in |
|---|---|---|
| `google-services.json` | Firebase console → Project settings → Your apps → Android app → download | project root (next to `app.json`) |
| `backend/.env` | your own copy (see `backend/.env.example`) | `backend/` |
| EAS project id | `npx eas-cli init` (creates/links the Expo project and writes `extra.eas.projectId` into `app.json`) | `app.json` |

**Android package name:** `app.json` uses `com.educonnect.app`. It **must match** the package name of the Android
app registered in Firebase (it's shown in `google-services.json` as `package_name`). If yours was different, change
`android.package` (and `ios.bundleIdentifier`) in `app.json` to the old value. Otherwise push notifications won't work
and phones with the old app installed will treat this as a different app.

### 2. Install

```bash
npm install
```

### 3. Run

The app uses native modules (Agora, notifications, secure store), so it needs a **development build**, not Expo Go.

```bash
npx expo prebuild --platform android      # generates android/ (needs google-services.json)
npx expo run:android                      # builds and installs a debug build on a phone/emulator
# later, day to day:
npx expo start --dev-client
```

Web (for quick testing): `npx expo start --web`

Release APK built locally: after `prebuild`, open `android/` in Android Studio, or run
`cd android && ./gradlew assembleRelease`.

### 4. Backend

```bash
cd backend
python -m venv venv && venv\Scripts\activate      # Windows   (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt
python app.py                                      # serves on port 10000
```

`src/utils/config.js` points the app at `http://172.16.0.116:10000` (your PC on the local network).
Change it to your deployed URL before building a release. `usesCleartextTraffic` is enabled in `app.json`
only so the app can reach that plain-HTTP address; turn it off for production.

## Notes
- `node_modules/`, `android/` and `ios/` are generated and git-ignored. `npm install` and `expo prebuild` recreate them.
- Check versions after an upgrade with `npx expo install --check`.
