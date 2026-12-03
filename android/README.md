# 8806 Workshop — Android app

A phone app for mentors and admins: it runs the workshop from a phone, talking to the FCguestsys
server's API, and sends a notification when someone is still signed in after midnight. Every screen
is native Android (no web view). The kiosk is not in the app: it runs in a browser on the workshop's
tablet or computer.

| | |
| --- | --- |
| File | [`8806-workshop.apk`](https://github.com/catfem/FCguestsys/releases/latest/download/8806-workshop.apk) from the [latest release](https://github.com/catfem/FCguestsys/releases/latest) (380 KB) |
| Package | `org.frc8806.workshop`, version 2.0.*n* (`VERSION`, then the build number) |
| Android | 8.0 or newer (API 26+), built for Android 15 (API 35) |
| Languages | 繁體中文 (Taiwan, Hong Kong) and English, following the phone |
| Permissions | Internet; notifications (Android 13+ asks once). Photos are taken with the phone's camera app, so the app needs no camera permission |

## Install on a phone

1. On the phone, download [`8806-workshop.apk`](https://github.com/catfem/FCguestsys/releases/latest/download/8806-workshop.apk) from the latest release (or download
   it on a computer and send it to yourself).
2. Open it. Android asks to allow installing apps from that source (Files, Chrome, LINE…):
   allow it once, then **Install**. Play Protect may warn about an app that is not from the Play
   Store; choose **Install anyway**. A newer release installs over the app the same way; Settings
   in the app shows the version you have.
3. Open **8806 工作室 / 8806 Workshop** and enter the server address the installer printed, e.g.
   `https://192.168.1.20:8000` on the workshop network, or the public address if the server is
   published through a Cloudflare Tunnel (e.g. `https://8806.example.org`, which works anywhere).
4. With HTTPS (`install.sh --https`, `install.ps1 -Https`) the app shows the server's certificate
   fingerprint. Check it matches the one the installer printed, then **Trust**. The app accepts
   only that certificate from then on; if the server is reinstalled, connect again in Settings.
   A public address has a normal certificate, so there is nothing to check.
5. Sign in with your own account (the same one as the admin panel). A temporary password has to be
   changed first, in the app.

## What it does

The app shows what the account's role allows, like the admin panel: viewers see everything but
change nothing, mentors run the workshop, admins also get accounts, kiosk screens and maintenance.
The server checks every request, so the app cannot do more than the account may.

- **Overview**: how many are in, team hours this week, members and guests, the latest scans, and
  the admin panel's notices (late night, no mentor in, unregistered faces today, the default admin
  password). New members waiting for approval can be approved from here; **Sign out everyone**.
- **In & out**: who is in now and since when, with **Sign out** for each; members who are not in;
  today's unregistered faces; late nights. Refreshes every 15 seconds while open.
- **People**: search and filter; a person's page with hours, details, machine clearances, face
  photos and recent scans; approve, sign in or out, edit, delete. **Add** a member or guest, with
  face photos from the camera or the gallery.
- **More**: hours, the attendance calendar (mark team days), points (give or take points, the
  leaderboard), the scan log, unregistered faces (register one from its saved photo), accounts
  (add, role, reset password, turn off), paired kiosk screens, and System (workshop rules, the
  data export ZIP and the daily copies, maintenance).
- **Downloads**: the data export ZIP and the daily copies are saved to the phone's Downloads folder.
- **Late-night alerts**: every 15 minutes (the shortest Android allows) the app asks the server
  who is in. Between 00:00 and 06:00 workshop time, if anyone is still signed in, it notifies
  *"After midnight: 2 people still signed in"* with their names; tapping opens In & out. It uses
  the sign-in in the app, which lasts `FC_SESSION_MAX_AGE_SECONDS` (8 hours by default): set it to
  e.g. `86400` in the server's `.env` for alerts through the night. Settings turns them off.

A kiosk screen is paired from its own browser (admin panel → System → Kiosk screens → **Pair this
browser**); the app lists paired screens and removes them.

## Build it yourself

No Gradle and no libraries: the script calls the Android SDK tools directly.

```bash
ANDROID_HOME=~/Android/Sdk ./android/build.sh
```

It needs JDK 17+ and two SDK packages, `platforms;android-35` and `build-tools;35.0.0` (Android
Studio's SDK Manager, or `sdkmanager "platforms;android-35" "build-tools;35.0.0"`). The APK is
written to `android/build/8806-workshop.apk`. Java warnings fail the build.

The first build makes a signing key, `android/keystore.jks` (password in `keystore.jks.pass`);
both are kept out of git. Keep them safe: Android installs an update over the app only when it is
signed with the same key, so an APK you build yourself does not install over a release (uninstall
first), unless you build with the key the releases use.

### Releases on GitHub

`.github/workflows/android.yml` builds the APK on every change to `android/` and publishes the app
as a [GitHub release](https://github.com/catfem/FCguestsys/releases) by itself:

- **A push to main** publishes a release, `v2.0.`*run number*, when the app (`src/`, `res/`, the
  manifest, `build.sh` or `VERSION`) changed since the last release. A change to only the docs or the
  CI scripts builds the APK but publishes nothing. Release notes list the pull requests since the
  last release, and the new release becomes *Latest*, so the download link above always gives it.
- **Actions → Android app → Run workflow** on `main` with **release** ticked publishes a release
  whatever changed, for example after fixing the signing secrets.
- **A release you publish by hand** gets the APK attached.

`VERSION` holds major.minor (`2.0`); raise it for a big change. The patch is the workflow's run
number, which also gives every build a larger Android version code than the one before.
`android/ci_release.sh` makes these decisions.

Every release must be signed with the same key, or phones refuse to update. Give the workflow the
team's key as repository secrets (*Settings → Secrets and variables → Actions → New repository
secret*):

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
working secrets a build that publishes nothing is signed with a throwaway key and the run shows a
warning; a build that would publish a release stops instead, so a wrongly signed APK is never
released. The run's log and each release's notes give the key's certificate SHA-256, which
`apksigner verify --print-certs` shows for any APK.

The launcher icons come from the team crest: `.venv/bin/python android/make_icons.py`.

| File | |
| --- | --- |
| `src/.../MainActivity.java` | The four tabs; `ScreenActivity` opens every other page |
| `src/.../Screen.java`, `BaseActivity.java`, `Async.java` | Loading, refresh, errors and background work shared by every page |
| `src/.../screens/` | One class per page: Overview, Presence, People, Person, PersonEdit, Hours, Calendar, Day, Points, Log, Captures, Accounts, KioskScreens, System, More |
| `src/.../net/` | `Api` (every server call), `Http` (certificate pinning), `Cookies`, `Multipart`, `Json`, `Server` (saved settings) |
| `src/.../ui/` | Views built in code (`Ui`, `Rows`, `TopBar`), dates and durations (`Format`), API errors in the phone's language (`Errors`), photos |
| `src/.../SetupActivity.java`, `LoginActivity.java`, `PasswordForm.java` | Server address and certificate trust, sign-in, changing a temporary password |
| `src/.../LateNightJob.java` | The 15-minute check and the notification |
| `res/` | Strings (`values/` English, `values-b+zh+Hant/` 繁體中文), colours, icons |
| `VERSION`, `ci_release.sh`, `ci_signing_key.sh` | Version (major.minor); CI: when to publish a release, and checking the signing secrets |
