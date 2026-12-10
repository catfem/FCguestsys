# 8806 Workshop — iPhone and iPad app

The iOS version of the [Android app](../android/README.md): it runs the workshop from a phone or
iPad, talking to the FCguestsys server's API, answers students' messages, and notifies the mentors
still in the workshop past closing time. Students link their own iPhone the same way (student
mode). Every screen is native SwiftUI; on iOS 26 it uses Liquid Glass (glass cards and buttons, a
tab bar that shrinks while you scroll). The kiosk is not in the app: it runs in a browser on the
workshop's tablet or computer.

| | |
| --- | --- |
| File | `8806-workshop.ipa` from the newest [`ios-v*` release](https://github.com/catfem/FCguestsys/releases) (not signed: see below) |
| Bundle | `org.frc8806.workshop`, version 1.0.*n* (`VERSION`, then the build number) |
| iOS | 17 or newer, iPhone and iPad; Liquid Glass on iOS 26 |
| Languages | 繁體中文 and English, following the phone (or **Settings → 8806 Workshop → Language**) |
| Permissions | Camera (QR codes, face photos), local network (the workshop server), notifications, photos (only the ones you pick) |

## Install: the IPA has to be signed

iOS installs only apps signed for the device, and the team has no App Store listing. CI builds an
**unsigned** IPA; you sign it with your own Apple ID or developer account when you install it.
Any of these works:

- **AltStore** ([altstore.io](https://altstore.io)) or **SideStore** ([sidestore.io](https://sidestore.io)),
  with a free Apple ID. Open the IPA with it (**My Apps → +**). A free Apple ID signs an app for 7
  days and at most 3 apps at a time: AltStore renews it over Wi-Fi while AltServer runs on a
  computer, SideStore renews it on the phone. When the app offers an update, **Install with
  AltStore** or **Install with SideStore** hands the new IPA straight to it.
- **Sideloadly** ([sideloadly.io](https://sideloadly.io), Windows or macOS): connect the phone by
  USB, drop the IPA in, sign in with an Apple ID. Also 7 days with a free Apple ID; install it again
  to renew.
- **An Apple Developer account** (paid, a year at a time): sign the IPA for the team's devices
  (ad hoc), or put it on TestFlight ([TESTFLIGHT.md](TESTFLIGHT.md): a public link anyone can
  install from, after Apple's review); or build it from Xcode straight onto a phone (see
  [Build it yourself](#build-it-yourself)).

On iOS 16 and newer, a sideloaded app also needs **Settings → Privacy & Security → Developer Mode**
turned on once (the phone restarts). If iOS says the developer is not trusted, open **Settings →
General → VPN & Device Management** and trust your Apple ID.

Then open **8806 Workshop**, tap **Scan QR code** and scan the code from **Link my phone** in the
admin panel (or a student's **Phones → Link a phone**). A student with their own login can sign in
with it instead. Linking, certificates and student mode work exactly as in the Android app: see
[Linking with a QR code](../android/README.md#linking-with-a-qr-code).

## What it does

Everything the Android app does, with the same rules: the server checks every request, so the app
can do only what the account's role allows.

- **Overview**, **In & out**, **People** (a person's page, editing, face photos from the camera or
  the photo library, a student's phones and messages) and **More**: messages, announcements, hours,
  the calendar (classes, team days, who can't come, attendance for a class), points, the scan log,
  unregistered faces (**Who is it?**), accounts, kiosk screens and System (workshop rules, exports,
  backups, server updates, maintenance).
- **Student mode**, four tabs: Home, Calendar (with **I can't come**), Hours (weeks, points,
  visits) and Messages (announcements and **Ask the mentors**). **Your login** (make one, change
  the username or password) and **Unlink this phone** are at the bottom of Home.
- **iPhone and iPad extras**: Liquid Glass on iOS 26; the export ZIP and backups go to the share
  sheet (Files, AirDrop, another app); swipe a row for its actions (remove points, cancel a class
  for one day, delete an announcement); pull down to refresh any page; VoiceOver reads every
  calendar day and chart.

## Notifications, and what iOS allows

The same notifications as the Android app: for mentors and admins, someone still in past closing
time and a new message from a student; on a student's phone, their sign-ins and sign-outs, a new
announcement and a mentor's answer. Tapping one opens the right page.

The server has no push service (it would need Apple's servers and a paid developer account), so the
app asks the server itself:

- every time the app opens, at once;
- in the background when iOS allows it. The app asks for every 15 minutes, but iOS decides: often
  less, more for apps used every day, never after the app was swiped away in the app switcher, and
  not in Low Power Mode. **Settings → General → Background App Refresh** must be on.

So a notification can come late, or only when the app is opened. The Android app is more reliable
for closing-time alerts.

## App updates

The app looks at the team's GitHub releases every 6 hours (and on **Check for updates** in
Settings) for the newest `ios-v*` release. iOS does not let an app install itself, so when a newer
version is out it says so once, and Settings (and a student's Home) offers **Install with AltStore**,
**Install with SideStore** (it says so when that app is not on the phone) and **Release page**. A
developer account installs the new IPA the way it installed the first one. A copy from TestFlight
does none of this: TestFlight brings its updates.

## Build it yourself

On a Mac with Xcode 26 or newer and [XcodeGen](https://github.com/yonaskolb/XcodeGen)
(`brew install xcodegen`):

```bash
ios/build.sh                # ios/build/8806-workshop.ipa, unsigned
ios/build.sh simulator      # ios/build/simulator/Workshop.app for the iOS Simulator
ios/build.sh testflight     # the TestFlight copy, checked; with TEAM_ID signed (TESTFLIGHT.md)
```

To run it on your own phone from Xcode: `cd ios && python3 strings.py && xcodegen`, open
`Workshop.xcodeproj`, choose your team under **Signing & Capabilities**, and run. The Xcode
project is made from `project.yml` and is not kept in git.

- `VERSION` holds major.minor; `VERSION_NAME` and `VERSION_CODE` override the version.
- `UPDATE_REPO` (owner/name, default `catfem/FCguestsys`) is where the app looks for updates;
  `UPDATE_REPO=` builds an app that does not look.
- The **TestFlight** configuration (scheme *Workshop TestFlight*) sets `APP_DISTRIBUTION=testflight`
  and no `UPDATE_REPO`: no GitHub updates, and no other app store named (App Review guideline
  2.3.10). Every build fails if the app lacks its privacy manifest (`Workshop/PrivacyInfo.xcprivacy`)
  or asks iOS about other apps.
- **Strings** come from the Android app (`android/res/values*/strings.xml`) plus what only iOS says
  (`ios/strings/en.xml`, `ios/strings/zh-Hant.xml`). `python3 ios/strings.py` writes the
  `Localizable.strings` files; `python3 ios/strings.py --check` fails when a name the code uses is
  missing in either language, or the files are out of date.
- **Screenshots**: `ios/screenshots.sh` starts a demo server, links the simulator as an admin and as
  a student, and photographs every screen in both languages (`ios/build/screenshots/`).

### CI and releases

[`.github/workflows/ios.yml`](../.github/workflows/ios.yml) runs on macOS for every change to
`ios/` or the Android strings: it builds the IPA (kept as a workflow artifact), checks an unsigned
TestFlight copy, and takes the screenshots. A push to `main` that changes the app publishes a release `ios-v<VERSION>.<run>` with
`8806-workshop.ipa`; **Run workflow** on main with **release** ticked publishes one whatever
changed. iOS releases are never marked *latest*, because the Android app takes its updates from
the latest release.

## Privacy

The [privacy policy](../PRIVACY.md) (English and 中文) says what the app and the server keep and
how to have it deleted; **Privacy policy** in Settings and on a student's Home opens it. The app
declares what it sends to the server in `Workshop/PrivacyInfo.xcprivacy` (no tracking).

The sign-in and the student link are kept in the Keychain, for this device only: they do not move
to another phone with a backup. Face photos taken in the app go to the server; the faces the app
shows are kept in memory only (no disk cache), and so are the server's answers. Exports and backups
are written to a protected temporary file for the share sheet and deleted when it closes.
