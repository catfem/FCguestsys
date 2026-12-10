# 8806 Workshop — Android app

A phone app for mentors and admins: it runs the workshop from a phone, talking to the FCguestsys
server's API, answers students' messages, and notifies the mentors still in the workshop past
closing time. Students can link their own phone too (student mode: their hours, visits, points,
classes and attendance, "I can't come", announcements, and writing to the mentors). It keeps itself up to date from the GitHub releases. Every screen is
native Android (no web view). The kiosk is not in the app: it runs in a browser on the workshop's
tablet or computer.

| | |
| --- | --- |
| File | [`8806-workshop.apk`](https://github.com/catfem/FCguestsys/releases/latest/download/8806-workshop.apk) from the [latest release](https://github.com/catfem/FCguestsys/releases/latest) (460 KB) |
| Package | `org.frc8806.workshop`, version 2.3.*n* (`VERSION`, then the build number) |
| Android | 8.0 or newer (API 26+), built for Android 15 (API 35) |
| Languages | 繁體中文 (Taiwan, Hong Kong) and English, following the phone |
| Permissions | Internet; camera, asked the first time you scan a QR code or take a face photo; notifications (Android 13+ asks once); installing its own updates |

## Install on a phone

1. On the phone, download [`8806-workshop.apk`](https://github.com/catfem/FCguestsys/releases/latest/download/8806-workshop.apk) from the latest release (or download
   it on a computer and send it to yourself).
2. Open it. Android asks to allow installing apps from that source (Files, Chrome, LINE…):
   allow it once, then **Install**. Play Protect may warn about an app that is not from the Play
   Store; choose **Install anyway**. From then on the app updates itself (see
   [App updates](#app-updates)); a phone with version 2.2 or older installs 2.3 by hand once.
3. Open **8806 工作室 / 8806 Workshop** and tap **Scan QR code**. On a computer, sign in to the
   admin panel and choose **Link my phone** under your name, then point the phone at the QR code.
   The app connects to the server, trusts its certificate and signs in as you: nothing to type.
   See [Linking with a QR code](#linking-with-a-qr-code).
4. Or type it: enter the server address the installer printed, e.g. `https://192.168.1.20:8000` on
   the workshop network, or the public address if the server is published through a Cloudflare
   Tunnel (e.g. `https://8806.example.org`, which works anywhere). With HTTPS (`install.sh --https`,
   `install.ps1 -Https`) the app shows the server's certificate fingerprint. Check it matches the
   one the installer printed, then **Trust**. The app accepts only that certificate from then on;
   if the server is reinstalled, connect again in Settings (or scan a new QR code). A public
   address has a normal certificate, so there is nothing to check. Then sign in with your own
   account (the same one as the admin panel).
5. A temporary password has to be changed first, in the app.

## Linking with a QR code

The admin panel shows a QR code; the app scans it with the back camera (**Scan QR code** on the
first screen, the sign-in screen and Settings). The code holds the server's address, the SHA-256 of
its HTTPS certificate when it has its own (`--https`), and a one-time code that works for 10
minutes. The panel counts down, says when the code was used and on which phone, and makes a new one
on request.

- **Your own phone.** Admin panel → **Link my phone** (under your name). The app signs in as you,
  whatever your role. Show this code only to your own phone: whoever scans it is signed in as you.
- **A student's phone.** A mentor opens the student's page (admin panel or app) → **Phones** →
  **Link a phone**, and the student scans that code with the app on their phone. The app opens in
  **student mode** (below), which never opens the admin screens. The student must be *Active*; a
  student can have more than one phone.
- **A student's own login.** A student with a login (made by an admin on their page, or by
  themselves in student mode: Home → **Your login**) can instead type it on the app's sign-in
  screen. The server links that phone the same way and the app opens in student mode, with no
  account session. A temporary password from an admin is changed first, on the same screen.
- **Unlinking.** The student's page lists their phones (when linked, by whom, last used), each with
  **Unlink**. The student can also unlink in the app. An unlinked phone, or one whose student was
  turned off, says so the next time the app opens and offers **Sign in** and **Scan QR code**. A
  new password signs out the other phones that signed in with the old one; phones linked with a
  QR code stay linked.

Phone camera apps can open these QR codes too (`fcguestsys://link?...`); the app then shows the
server and asks before linking. It also asks before switching a phone from one server to another.
The camera picture is read on the phone and never stored or sent.

The QR code carries the address the panel was opened at (the workshop PC's network address instead
of `localhost`), or `FC_PUBLIC_URL` when the server is published. Open the panel at an address the
phone can reach.

### Student mode

A student's phone shows only their own records, in four tabs:

- **Home**: in or out, and their last sign-in or sign-out (which door; red when the workshop signed
  them out at closing time); how many students, mentors and guests are in now; their hours today,
  this week and this season, and their points; their next classes; the days they can't come; the
  newest announcements. At the bottom: **Your login** (make a username and password, or change
  either; the same login works on the team website), the app updates and **Unlink this phone**.
- **Calendar**: the month with their team's classes as small squares (blue: came, red: missed,
  white: coming up, grey: can't come or cancelled), a bar on the days they were in, and team days in
  a lighter shade. Tap a day for its classes (late, left early, the mentors' note) and **I can't
  come** (today up to 90 days ahead, with a reason if they like; **I can come after all** takes it
  back). Below: their classes this season, came, missed, can't come and late, and the latest ones.
- **Hours**: today, this week, the season and days in; the last 10 weeks as bars; their points (by
  day, from the mentors, the rules); and their visits, newest first (**Show older visits**).
- **Messages**: announcements for their team, and **Ask the mentors**: they write to the mentors
  and read the answers.

Every 15 minutes the phone checks the server and notifies them: signed in or out at the kiosk (only
when it happened in the last 2 hours), signed out at closing time because they forgot, a new
announcement for their team, and a mentor's answer. The first check after linking only takes note of
what is already there.

## What it does

The app shows what the account's role allows, like the admin panel: viewers see everything but
change nothing, mentors run the workshop, admins also get accounts, kiosk screens and maintenance.
The server checks every request, so the app cannot do more than the account may.

- **Overview**: how many are in, team hours this week, members and guests, the latest scans, and
  the admin panel's notices (late night, unregistered faces today, the default admin
  password). New members waiting for approval can be approved from here; **Sign out everyone**.
- **In & out**: who is in now and since when, with **Sign out** for each; members who are not in;
  today's unregistered faces; late nights. Refreshes every 15 seconds while open.
- **People**: search and filter; a person's page with hours, details, face
  photos and recent scans; approve, sign in or out, edit, delete. **Add** a member or guest, with
  face photos from the camera or the gallery.
- **More**: hours, the attendance calendar (mark team days; a day shows its classes, how many of
  their teams came, and who can't come), points (give or take points, the
  leaderboard), the scan log, unregistered faces (**Who is it?**: someone already registered
  whom the kiosk missed, with the closest match first, so their photos teach the kiosk that angle; or
  register them from the saved photo), accounts
  (add, role, reset password, turn off), paired kiosk screens, and System (workshop rules, the
  data export ZIP and the daily copies, maintenance).
- **Downloads**: the data export ZIP and the daily copies are saved to the phone's Downloads folder.
- **A student's phones**: on a student's page, the phones linked to them, with **Unlink**, and
  **Link a phone**, which shows a QR code for the student to scan (see above).
- **Messages** (More → Messages, or **Messages** on a student's page): students' conversations
  with the mentors, unread ones counted. Open one to read it (that marks it *Seen* on the student's
  phone) and answer; **+** writes to a student first. Any mentor or admin can answer; view-only
  accounts do not see messages. A new message from a student notifies every mentor and admin
  within 15 minutes; tapping it opens the conversation.
- **Closing-time alerts**: the workshop does not close at `FC_CLOSING_TIME` (midnight by default);
  it stays open until the last person leaves. Every 15 minutes (the shortest Android allows) the
  app asks the server (`GET /api/auth/alerts`) whether to tell you anything. Past closing time, if
  your account is linked to its kiosk profile (**Accounts → At the kiosk**) and you are still
  signed in at the kiosk, it notifies *"Past closing time (00:00) · Still in with you: Amy Lin."*,
  or *"You are the last one in"*. When none of the linked mentors is in but someone is, every
  mentor and admin is told who. Once a night, and again only when someone new comes in; tapping
  opens In & out. It uses the sign-in in the app, which lasts `FC_SESSION_MAX_AGE_SECONDS` (8 hours
  by default): set it to e.g. `86400` in the server's `.env` for alerts through the night.
  Settings turns them off. With an older server (no alerts) it notifies after midnight, as before.
- **Accounts → At the kiosk**: who an account is at the kiosk (admins set it for any account).

## App updates

The app keeps itself up to date from this repository's GitHub releases (every change to the app on
main is published as one, see [Releases on GitHub](#releases-on-github)).

- Every 6 hours, and soon after the app is opened when it has not looked for a while, it asks
  GitHub for the latest release. When that is newer, it downloads `8806-workshop.apk` and checks it
  before Android sees it: the SHA-256 GitHub lists for the file, that it is this app, that it is
  newer, and that it is signed with the same key.
- **Android 12 and later** install it without asking, while nobody is using the app: when the app
  is open, it waits until a minute after it is left. The app closes while it updates, and a
  notification, *"Updated to 2.3.41"*, opens it again.
- **Android 8 to 11** (and a phone where *Install unknown apps* is turned off for this app) ask
  first: a notification says *"Version … is ready to install"*, the app offers it when opened, and
  you tap **Update** on Android's screen. The first time, Android may ask to allow installing apps
  from 8806 Workshop.
- **Settings → App updates** shows the version, when the app last looked, **Check for updates** and
  **Install**. Its switch turns automatic updates off; Settings still checks and installs when you
  tap. A student's phone shows the same on its screen.
- GitHub answers 60 checks an hour per internet address, which is plenty for a team's phones on one
  school network checking every 6 hours. A busy or unreachable GitHub just means the next check.
- An APK signed with another key (one you build yourself) cannot install over a release, nor a
  release over it: Settings says so and links the release page. Uninstall first.
- Android 12+ updates without asking only for apps built for a recent Android version (this one
  targets Android 15, `--target-sdk-version` in `build.sh`). When Google raises that bar, raise it,
  or phones go back to asking.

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

The app updates itself from the releases of `UPDATE_REPO` (owner/name, default
`catfem/FCguestsys`; the release workflow sets the repository it runs in, so a fork's app updates
from the fork). `UPDATE_REPO= ./android/build.sh` builds an app that does not update itself.

The QR code reader and encoder are plain Java. `./android/test/qr_test.sh` (a JDK and Node.js, no
SDK) checks them against the admin panel's encoder: hundreds of generated photos of its codes,
turned, tilted, blurred, dim, damaged and mirrored, and the same modules for the same text.

The first build makes a signing key, `android/keystore.jks` (password in `keystore.jks.pass`);
both are kept out of git. Keep them safe: Android installs an update over the app only when it is
signed with the same key, so an APK you build yourself does not install over a release (uninstall
first), unless you build with the key the releases use.

### Releases on GitHub

`.github/workflows/android.yml` builds the APK on every change to `android/` and publishes the app
as a [GitHub release](https://github.com/catfem/FCguestsys/releases) by itself:

- **A push to main** publishes a release, `v`*VERSION*`.`*run number* (e.g. `v2.3.41`), when the app (`src/`, `res/`, the
  manifest, `build.sh` or `VERSION`) changed since the last release. A change to only the docs or the
  CI scripts builds the APK but publishes nothing. Release notes list the pull requests since the
  last release, and the new release becomes *Latest*, so the download link above always gives it.
- **Actions → Android app → Run workflow** on `main` with **release** ticked publishes a release
  whatever changed, for example after fixing the signing secrets.
- **A release you publish by hand** gets the APK attached.

`VERSION` holds major.minor (`2.3`); raise it for a big change. The patch is the workflow's run
number, which also gives every build a larger Android version code than the one before.
`android/ci_release.sh` makes these decisions.

The phones install each new release by themselves (see [App updates](#app-updates)), so every
release must be signed with the same key, or phones refuse to update. Give the workflow the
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
| `src/.../screens/` | One class per page: Overview, Presence, People, Person, PersonEdit, Hours, Calendar, Day, Points, Log, Captures, Messages, Thread, Accounts, KioskScreens, System, More |
| `src/.../net/` | `Api` (every server call), `Http` (certificate pinning), `Cookies`, `Multipart`, `Json`, `Server` (saved settings) |
| `src/.../ui/` | Views built in code (`Ui`, `Rows`, `TopBar`, `Chat` for message bubbles and the reply box), dates and durations (`Format`), API errors in the phone's language (`Errors`), photos |
| `src/.../SetupActivity.java`, `LoginActivity.java`, `PasswordForm.java` | Server address and certificate trust, sign-in, changing a temporary password |
| `src/.../ScanActivity.java`, `LinkActivity.java` | The QR scanner (Camera2), linking with a scanned or opened QR code |
| `src/.../StudentActivity.java`, `student/` | Student mode: its four tabs (`HomeTab`, `CalendarTab`, `HoursTab`, `MessagesTab`) and what they share (`Views`) |
| `src/.../qr/` | QR codes without libraries: `QrReader` (finds a code in a camera frame), `QrDecoder` (modules to text, Reed–Solomon), `QrEncoder` (the code a mentor shows, `screens/PhoneQr`) |
| `test/` | `qr_test.sh`: the QR code tests, on a desktop JVM |
| `src/.../Updater.java`, `UpdateJob.java`, `UpdateReceiver.java`, `UpdatePanel.java` | App updates: checking GitHub, downloading and checking the APK, Android's installer and its answers, the 6-hour job, the Settings panel |
| `src/.../LateNightJob.java` | The 15-minute check and the notifications: past closing time, new messages (a student's phone: a sign-in or sign-out, an announcement, a mentor's answer) |
| `res/` | Strings (`values/` English, `values-b+zh+Hant/` 繁體中文), colours, icons |
| `VERSION`, `ci_release.sh`, `ci_signing_key.sh` | Version (major.minor); CI: when to publish a release, and checking the signing secrets |
