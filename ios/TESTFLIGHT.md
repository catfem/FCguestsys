# TestFlight: a public test link for the iPhone app

TestFlight installs the app on any iPhone or iPad through a link, with no signing on the phone and
no 7-day limit. People install Apple's TestFlight app, open the link, and get every new build
there. Before the first build reaches anyone outside the team's App Store Connect account, Apple
reviews it against the [App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/)
(Beta App Review), as for the App Store.

The TestFlight copy differs from the GitHub copy (the unsigned IPA of the `ios-v*` releases) in
one way: it does not look for updates on GitHub and names no other app store; TestFlight brings
its updates. Both copies have the privacy manifest (`Workshop/PrivacyInfo.xcprivacy`, which App
Store Connect requires) and link to the [privacy policy](../PRIVACY.md) from Settings and from a
student's Home.

## What you need

- A paid [Apple Developer Program](https://developer.apple.com/programs/) membership (a year at a
  time). The account holder, an Admin or an App Manager does the steps below.
- A Mac with Xcode 26 or newer (App Store Connect takes only builds made with the iOS 26 SDK) and
  XcodeGen (`brew install xcodegen`), signed in to the developer account in **Xcode → Settings →
  Accounts**.
- For App Review: a server with the demo team, reachable from the internet at a fixed address for
  as long as the review takes (see [A server for App Review](#a-server-for-app-review)).

## Once: the app in App Store Connect

1. In [App Store Connect](https://appstoreconnect.apple.com), **Apps → + → New App**: platform iOS,
   name *8806 Workshop* (it must be free on the App Store; add a word if it is taken), primary
   language, bundle ID `org.frc8806.workshop` (register it under **Certificates, Identifiers &
   Profiles → Identifiers** if it is not listed; or archive once with Xcode, which registers it),
   and any SKU, such as `fcguestsys-ios`.
2. **App Information**: privacy policy URL
   `https://github.com/catfem/FCguestsys/blob/main/PRIVACY.md`, and the age rating questions.
   The app has messages between students and mentors (answer the questions about user
   communication truthfully); no ads, no purchases, no web browsing.
3. **TestFlight → Test Information** (the drafts are below): beta app description, feedback email,
   privacy policy URL, and **Beta App Review Information** with the contact, the sign-in and the
   notes.
4. **TestFlight → Internal Testing**: make a group (Apple requires one before an external group)
   and add yourself.

Export compliance is already answered: `ITSAppUsesNonExemptEncryption` is NO in `Info.plist`,
because the app uses only the encryption built into iOS (HTTPS).

## Each version: build and upload

From the repository on the Mac. `ios/VERSION` is the version people see (1.0); each upload also
needs a new, larger build number, which the script makes from the date and time.

```bash
TEAM_ID=ABCDE12345 UPLOAD=1 ios/build.sh testflight
```

`TEAM_ID` is the 10-character team ID under **developer.apple.com → Account → Membership details**.
Without `UPLOAD=1` it stops at `ios/build/testflight/Workshop.ipa`, which you can upload with
Apple's Transporter app. Without `TEAM_ID` it only builds an unsigned copy and checks it (CI does
this on every change).

The same in Xcode: run `xcodegen` in `ios/`, open `Workshop.xcodeproj`, choose the **Workshop
TestFlight** scheme, set your team under **Signing & Capabilities**, then **Product → Archive** and
**Distribute App → App Store Connect → Upload**.

The build appears under **TestFlight** after Apple has processed it (minutes to an hour).

## A server for App Review

Apple's reviewers need to sign in (guideline 2.1: "include demo account info (and turn on your
back-end service!)"). Give them a separate server with the fictional demo team, never the
workshop's own: the people on it are real, and most of them are minors.

On a computer that stays on during the review (the workshop PC is fine), in a folder of its own:

```bash
git clone https://github.com/catfem/FCguestsys review-server
```

```bash
cd review-server && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python scripts/download_models.py
```

```bash
.venv/bin/python scripts/seed_demo.py --lang en
```

```bash
.venv/bin/python scripts/accounts.py create reviewer --name "App Review" --role mentor
```

On Windows use `.venv\Scripts\python.exe` and `.venv\Scripts\uvicorn.exe`. Put a `.env` in the
folder with at least `FC_ADMIN_PASSWORD` (a long one), `FC_SECRET_KEY` (any long random text),
`FC_AUTO_UPDATE=false` and `FC_PUBLIC_URL=https://review.example.org`, then start it on its own
port:

```bash
.venv/bin/uvicorn app.main:create_app --factory --port 8001 --proxy-headers
```

Publish it at a fixed address: in the Cloudflare dashboard, add a second public hostname to the
team's tunnel, such as `review.example.org` → `http://localhost:8001`. A quick tunnel
(`trycloudflare.com`) is no good here: its address changes whenever it restarts. Check it from
outside with `./tunnel.sh --check https://review.example.org`.

`accounts.py create` prints a temporary password that must be changed at the first sign-in. Sign
in once yourself at `https://review.example.org/admin` and set the password you give Apple, so it
keeps working for every reviewer. Keep the server running until the build is approved, and again
whenever a new version goes to review.

## Drafts for Test Information

**Beta app description**

> The phone app of FCguestsys, the workshop sign-in system of FRC robotics team 8806 in Taipei. A
> camera at the workshop door recognises team members and records when they come and go. With
> the app, mentors see who is in, people's hours, the calendar, classes and points, answer
> students' messages and get a notice when someone is still in past closing time. Students link
> their own phone to see their hours, visits, points and classes, say when they can't come, and
> message the mentors. The app connects to the team's own server; nothing goes anywhere else.

**What to test** (each build)

> Sign in, look through every tab, and tell us what breaks or reads badly, in English or Chinese.

**Feedback email**: a team address the mentors read. **Marketing URL**: optional;
`https://github.com/catfem/FCguestsys` works.

**Beta App Review Information → Sign-in required**: user name `reviewer`, the password you set.

**Review notes**

> This app is the client of FCguestsys, an open-source sign-in system
> (https://github.com/catfem/FCguestsys) that a robotics team runs on its own computer. Each team
> connects the app to its own server; there is no central service.
>
> To review it, use our demo server, which holds a fictional team:
> 1. Open the app and enter the server address https://review.example.org, then Connect.
> 2. Sign in with the user name and password above (a mentor account).
> 3. Every tab works: Overview, In & out, People (a person's page, editing, face photos), and More
>    (messages, announcements, hours, calendar, points, sign-in log, accounts, system).
>
> Student mode: in a browser, open https://review.example.org/admin with the same account, open
> People, choose a student, then Phones → Link a phone, and scan the QR code with the app (Scan QR
> code on its first screen, or Settings → Change server). The app then shows that student's own
> pages.
>
> Notes:
> - The camera reads QR codes and takes face photos for the door camera's recognition, which runs
>   on the team's server. The photos are never used for anything else.
> - Accounts are created by the team's admins, not by users; admins delete them in More →
>   Accounts, and remove a person from their page in People. Students unlink their phone on their Home page.
> - NSAllowsArbitraryLoads: the team's server is often on the school network, reached over plain
>   http or https with a self-signed certificate, whose fingerprint the app pins after the user
>   accepts it. Servers on the internet use normal certificates.
> - Notifications are made on the phone by asking the server; there is no push service.
> - The privacy policy is linked in Settings and on a student's Home page.

Replace `review.example.org` with the real address before you submit.

## The public link

In **TestFlight → External Testing**, make a group, add the build, and submit it for review. Once it
is approved, open the group's **Public Link**, turn it on, and share it. You can set a tester
limit (up to 10,000) and require an iOS version or device; turn the link off at any time. Anyone
who has the link can join, but the app is no use without an account or a QR code from your server.

Good to know:

- Testers must be 13 or older (Apple's TestFlight terms); those under 18 should read the terms
  with a parent.
- A build can be tested for 90 days; upload a new one before it runs out. Later builds of the same
  version may go out without a full review; a new version (ios/VERSION) is reviewed again.
- Testers must not be paid or rewarded for testing (guideline 2.2).
- People who join by the public link appear as anonymous testers in App Store Connect.
- The Android app is not affected: it keeps updating itself from GitHub releases.
