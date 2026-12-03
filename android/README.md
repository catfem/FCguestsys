# 8806 Workshop — Android app

A phone app for the FCguestsys server in the workshop: the admin panel (Overview, In & out, and
everything else), the kiosk, and a notification when someone is still signed in after midnight.

| | |
| --- | --- |
| File | [`dist/8806-workshop.apk`](dist/8806-workshop.apk) (240 KB) |
| Package | `org.frc8806.workshop`, version 1.0.0 |
| Android | 8.0 or newer (API 26+), built for Android 15 (API 35) |
| Languages | 繁體中文 (Taiwan, Hong Kong) and English, following the phone |
| Permissions | Internet; camera (only when the kiosk tab asks); notifications (Android 13+ asks once) |

## Install on a phone

1. Copy `8806-workshop.apk` to the phone (download it from GitHub on the phone, or send it to
   yourself).
2. Open it. Android asks to allow installing apps from that source (Files, Chrome, LINE…):
   allow it once, then **Install**. Play Protect may warn about an app that is not from the Play
   Store; choose **Install anyway**.
3. Open **8806 工作室 / 8806 Workshop** and enter the server address the installer printed, e.g.
   `https://192.168.1.20:8000` on the workshop network, or the public address if the server is
   published through a Cloudflare Tunnel (e.g. `https://8806.example.org`, which works anywhere).
4. With HTTPS (`install.sh --https`, `install.ps1 -Https`) the app shows the server's certificate
   fingerprint. Check it matches the one the installer printed, then **Trust**. The app accepts
   only that certificate from then on; if the server is reinstalled, connect again in Settings.
   A public address has a normal certificate, so there is nothing to check.
5. Sign in with your own account. Late-night alerts use that sign-in.
6. To use the phone as a kiosk on a server with `FC_KIOSK_ACCESS=paired`, an admin pairs it once:
   in the app, **System → Kiosk screens → Pair this browser**.

## What it does

- **Overview / In & out / Kiosk** tabs: the server's own pages, so the app always matches the
  server's version. Settings changes the server or turns alerts off.
- **Kiosk on a phone or tablet**: the camera works when the server uses HTTPS (browsers and
  Android only allow cameras on secure pages). The screen stays on while the Kiosk tab is open.
- **Photos**: the admin panel's "upload photos" opens the phone's photo picker.
- **Downloads**: CSV exports and the data export (System → Export data) are saved to the phone's
  Downloads folder.
- **Late-night alerts**: every 15 minutes (the shortest Android allows) the app asks the server
  who is in. Between 00:00 and 06:00 workshop time, if anyone is still signed in, it notifies
  *"After midnight: 2 people still signed in"* with their names; tapping opens In & out. It uses
  the admin sign-in in the app, which lasts `FC_SESSION_MAX_AGE_SECONDS` (8 hours by default):
  set it to e.g. `86400` in the server's `.env` for alerts through the night.

## Build it yourself

No Gradle and no libraries: the script calls the Android SDK tools directly.

```bash
ANDROID_HOME=~/Android/Sdk ./android/build.sh
```

It needs JDK 17+ and two SDK packages, `platforms;android-35` and `build-tools;35.0.0` (Android
Studio's SDK Manager, or `sdkmanager "platforms;android-35" "build-tools;35.0.0"`). The APK is
written to `android/build/8806-workshop.apk`.

The first build makes a signing key, `android/keystore.jks` (password in `keystore.jks.pass`);
both are kept out of git. Keep them safe: Android installs an update over the app only when it is
signed with the same key. `dist/8806-workshop.apk` was built with a key that is not in the
repository, so the first APK you build yourself has to replace it (uninstall, then install).

### Signed builds on GitHub

`.github/workflows/android.yml` builds the APK on every change to `android/` and attaches it to
each published release. For those APKs to install over the team's app, give the workflow the team's
key as repository secrets (*Settings → Secrets and variables → Actions → New repository secret*):

| Secret | Value |
| --- | --- |
| `ANDROID_KEYSTORE_BASE64` | The base64 of the keystore **file**, on one line (commands below) |
| `ANDROID_KEYSTORE_PASSWORD` | The contents of `android/keystore.jks.pass` |
| `ANDROID_KEY_ALIAS` | Optional: the key's name, when it is not `workshop` |

Encode the file, not its name or path. Each command copies the result to the clipboard:

```bash
base64 -w0 android/keystore.jks | xclip -selection clipboard
```

```bash
base64 -i android/keystore.jks | pbcopy
```

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("android\keystore.jks")) | Set-Clipboard
```

(Linux, macOS and Windows PowerShell. On Linux without `xclip`, drop `| xclip …` and copy the
printed text.) The result is a few thousand characters long; if yours is shorter than about 700,
it is not the file.

`android/ci_signing_key.sh` checks the secrets before the build and says what is wrong: not base64,
too small to be a keystore, a password that does not open it, or no key with that name. Without
working secrets a build of a push or pull request is signed with a throwaway key and the run shows
a warning; a release stops instead, so a wrongly signed APK is never published. The run's log
prints the key's certificate SHA-256, which `apksigner verify --print-certs` shows for any APK.

The launcher icons come from the team crest: `.venv/bin/python android/make_icons.py`.

| File | |
| --- | --- |
| `src/.../MainActivity.java` | Web view with tabs, camera and photo picker, certificate check, downloads |
| `src/.../SetupActivity.java` | Server address, connection check, certificate trust, alert switch |
| `src/.../LateNightJob.java` | The 15-minute check and the notification |
| `src/.../Http.java`, `Server.java`, `Ui.java` | HTTP with certificate pinning, saved settings, styling |
| `res/` | Strings (English, 繁體中文), colours, icons |
