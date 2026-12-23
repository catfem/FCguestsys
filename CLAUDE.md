# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

FCguestsys is FRC Team 8806 (OLPDL, Our Lady of Providence High School, Taipei) workshop sign-in. A
browser kiosk recognises faces and signs people in and out. Mentors run it from a web admin panel and
a native Android app. Most people in it are minors: treat names, faces and embeddings as sensitive.
Mentors have agreed to the system's use, so there are deliberately **no consent records**. It is a
sign-in book and hours counter, not a door lock.

Stack: Python 3.12+ (FastAPI, SQLAlchemy, OpenCV DNN with ONNX models), plain browser JavaScript, Java
for Android, SwiftUI for iOS. Everything user-facing is in English and Traditional Chinese (zh-Hant).

## Commands

```bash
source .venv/bin/activate              # python -m venv .venv && pip install -r requirements-dev.txt
python scripts/download_models.py      # face models into models/ (checksums verified)
python scripts/seed_demo.py --lang en  # fictional demo team into an empty database (or zh-Hant)
uvicorn app.main:create_app --factory --reload
```

What CI runs (`.github/workflows/ci.yml`); run all of it before pushing:

```bash
ruff check . && ruff format --check .
pytest -q                                          # one test: pytest -q tests/test_kiosk.py::test_name
node scripts/check_i18n.mjs                        # en and zh-Hant catalogs match each other and the code
node scripts/check_qr.mjs && node scripts/check_tracks.mjs && node scripts/check_format.mjs
git ls-files 'web/*.js' | xargs -n1 node --check
shellcheck install.sh tunnel.sh android/build.sh android/ci_signing_key.sh android/ci_release.sh android/test/qr_test.sh
android/test/qr_test.sh                            # the app's QR reader reads the admin panel's codes
python3 ios/strings.py --check                     # iOS strings exist in both languages and are generated
```

Android (JDK 17+, SDK platform 35 and build-tools 35, no Gradle):

```bash
ANDROID_HOME=~/Android/Sdk ./android/build.sh      # or set ANDROID_PLATFORM and ANDROID_BUILD_TOOLS directly
```

iOS (macOS only: Xcode 26+, `brew install xcodegen`; there is no Swift toolchain on Linux, so a Linux
session checks Swift only through `.github/workflows/ios.yml`):

```bash
ios/build.sh             # unsigned ios/build/8806-workshop.ipa;  ios/build.sh simulator for the Simulator
ios/build.sh testflight  # the TestFlight copy, unsigned and checked (CI); TEAM_ID=… signs it, UPLOAD=1 uploads
ios/screenshots.sh       # demo server + simulator, every screen in both languages
```

Other tools: `python -m app.backup save|restore FILE|list` (backups), `scripts/accounts.py` (accounts
from a shell), `python scripts/update.py check|apply|rollback|status` (server updates),
`./tunnel.sh` / `tunnel.cmd` (Cloudflare Tunnel), `./install.sh` / `install.cmd` (installers). The `pip-audit` dependency audit last found nothing; it is not in CI.

## What the system does

- **People**: team members (student or mentor, subteam marketing/engineering/programming, class or
  job) and guests (visiting team, sponsor, parent, alumni, other; pass of `FC_GUEST_PASS_HOURS`).
  Status active, pending (`FC_REQUIRE_USER_APPROVAL`) or disabled.
- **Kiosk** (`/`): webcam frames go to `/api/kiosk/detect` (~10/s, face boxes only) and
  `/api/kiosk/scan` (recognise up to `FC_KIOSK_MAX_FACES`=5 faces, sign each in or out). Multi-face
  tracks; walk-by recognition; a person must leave the camera's view (`MIN_AWAY` 5 s) and
  `FC_SCAN_COOLDOWN_SECONDS` (15) must pass before being recorded again. Modes: auto, entry only,
  exit only. Anyone can register at the kiosk, one or several people at a time, as a member or a guest.
- **Several cameras**: one kiosk can run up to 4 webcams ("Cameras" above the preview): each has a
  name and records the kiosk's mode, entry only or exit only. Scans send the name (`camera` form
  field), stored as `AccessEvent.camera` and shown in the access log, CSV export and app. While someone
  stays in view of any camera, a different camera only repeats their last passage, so overlapping
  entry and exit cameras don't flip them in and out.
- **Several kiosks** (one per door, any number, one server): a paired screen reports its webcams
  (`/api/kiosk/cameras/report`) and keeps its cameras on the server (`KioskCamera`), set at the kiosk
  or in the admin panel (System → Kiosk screens → Set up, `PATCH /api/admin/kiosk-devices/{id}`). The
  kiosk polls every 20 s and switches only when nobody is at it. An unpaired kiosk keeps its cameras
  in its browser's `localStorage`. A camera without a name is logged with the paired screen's name.
- **Unknown faces**: every face found ends up recognised, "unsure" (it matched two people within
  `FC_MATCH_GAP`=0.05: named neither, not a stranger either), or saved as an unregistered capture (128-bit
  token, visible to the kiosk for 30 min, deleted after `FC_UNKNOWN_RETENTION_DAYS`=30 unless
  registered). Admins can register one or assign it to an existing person.
- **Learning**: confident kiosk matches (at least `FC_KIOSK_LEARN_SIMILARITY`=0.60, never below the threshold, and 0.15 ahead of the runner-up)
  become extra samples, at most one per person every `FC_KIOSK_LEARN_MINUTES`=5, up to
  `FC_KIOSK_LEARNED_SAMPLES`=100 (then a new one replaces the most similar), and only when the
  person's registered photos agree (`FaceIndex.search(registered_only=True)`). They are listed apart,
  marked "Kiosk", in the admin panel and the apps. `FaceSample`'s embeddings and photo are deferred
  columns, so listing people doesn't load every face (`undefer_group("vectors")` loads them). A learned sample that looks more like another person's
  registered photos is removed (`PeopleService.prune_learned`, at start-up and after photos are added).
- **Look-alikes**: adding photos to a person, or assigning a saved face, refuses a face that matches
  someone else (409 `face_registered`) unless `anyway`; the admin panel and both apps ask and resend.
  Someone the kiosk keeps calling by another name is fixed by adding their own photos that way. Two
  people whose registered photos are within 0.10 of the threshold of each other (`FaceIndex.lookalike`)
  need threshold + 0.05 and a 0.10 lead to be named (`FaceService.clear_enough`), else "unsure".
- **Two scans agree**: someone not in view is recorded only once `FC_KIOSK_CONFIRM_SCANS` (2) scans
  within 3 s name them (`Sightings.agree`); until then the face is `checking`, which the kiosk treats
  like `unsure`. Tests set it to 1 in `conftest.py`.
- **Checking names**: each recorded kiosk event keeps its face (`AccessPhoto`, `FC_ACCESS_PHOTO_DAYS`=30,
  purged nightly and with the person) and the runner-up. The access log shows them, lists close calls
  (`corrections.CLOSE_CALL` 0.10) and counts how often names were marked wrong. "Not them?" (admins,
  `services/corrections.py`) refuses the event (`wrong_person`, `mistaken_id/name`), recounts presence,
  deletes samples learned from it (`FaceSample.access_event_id`) and turns its face into a capture.
- **Hours and nights**: visits are paired from in/out events in `Asia/Taipei`. The workshop never
  closes on anyone: past `FC_CLOSING_TIME` (00:00) it stays open while anyone is in. Mentors still in
  get a phone notification; anyone in after midnight shows red ("late night"). People who never signed
  out are signed out at `FC_AUTO_SIGN_OUT_TIME` (06:00) with the exit recorded at closing time. A
  closing time before 06:00 belongs to the previous evening.
- **Admin panel** (`/admin`): overview, in & out (presence, late nights), people, member cards, hours, calendar,
  points ledger, access log, accounts, messages, system (kiosk screens, data export, backup and
  restore). Account roles: viewer (read only), mentor (changes, but people and their photos are
  read only apart from signing someone in or out), admin (people, photos, saved faces, students'
  phones, accounts, backups, maintenance). The first admin comes from
  `FC_ADMIN_USERNAME`/`FC_ADMIN_PASSWORD`. The panel's session ends with its tab (`forget_on_close`:
  no cookie Max-Age, plus a `sessionStorage` mark; a tab without it signs out). "Sign in with the app"
  shows a QR code (`fcguestsys://signin?c=…`, `services/qr_signin.py`, in memory, 2 min) that a
  mentor's or admin's app approves; only the page holding the request's secret gets the session.
- **Phones**: a QR code (`fcguestsys://link?s=<server>&t=<code>[&p=<cert pin>]`, one-time, 10 min,
  stored hashed) signs the app in as an account, or links a student's phone (student mode, a
  long-lived HTTP-only cookie). A student's own login does the same from the sign-in screen: the apps
  send `device_name` with `/api/auth/login` (and with `/api/auth/password` after a temporary
  password), and the server links that phone (`PhoneLink.created_by` null) instead of starting a
  session. The apps load a person's photos only when "Show photos" is tapped. Students message mentors from the app. A mentor's app checks
  `GET /api/auth/alerts` every 15 minutes (`LateNightJob`) for closing-time notifications.
- **Students' own logins** (`AccountRole.STUDENT`, `Account.person_id`): made by an admin (the
  student's page, or every student at once, `POST /api/admin/accounts/students`) with a temporary
  password, or by the student in student mode (`/api/student/login`; the apps' Home → Your login).
  They work in the apps (student mode) and on the team website, never in the admin panel
  (`AccountDep` refuses them, 403 `student_login`; `SessionAccountDep` lets them choose a password).
  A new password ends the phone sign-ins made with the old one (`AccountService._end_phone_sign_ins`,
  keeping the phone that asked and QR-linked phones); a reset, turning off or deleting ends them all.
- **Team website** (`catfem/8806web`: a Cloudflare Worker with a Durable Object, `worker/hub.js`):
  people sign in there with their account here and see what student mode shows, messages included.
  `services/website_link.py` keeps one outbound WebSocket to `wss://<site>/api/hub/link` (header
  `Authorization: Workshop <ts>.<hex HMAC-SHA256(key, "8806-link:<ts>")>`; the key is in the
  `website_link` table and is the Worker's `WORKSHOP_KEY` secret) and runs the calls in
  `services/website.py` (`METHODS`), each after sign-in naming the account and its `session_version`.
  The website keeps no personal data, only session hashes and opt-in member-card statuses, and never
  proxies to this server, so it has no Cloudflare 530: while the link is down its sign-in page says
  sign-in isn't available. Set up in System → Team website (`/api/admin/website`).
- **Member cards** (`services/member_cards.py`, `MemberCard`, `CardKind`): people make their own card in
  the website's card maker while signed in (calls `card_mine/save/photo/delete/physical`). Live at once,
  no review; admins take one down (`hidden`). The link sends published cards (`{"type": "profiles"}` in
  parts, the last with `all`) and photos when the website asks (`need_photos` → `photo`); the website
  keeps them while the link is down. Photos: JPEG only, header size checked before decoding, cut square
  to 512 px and re-encoded. The card ID (`Person.card_id`) is chosen once; `demo…` and the website's own
  `m/members.js` IDs are refused. Physical cards: a kind with a fee (shown only, payments not
  recorded), states wanted → made → handed over (mentors). Admin page: Member cards (`admin/cards.js`).
  The apps' student Home shows the card's state (`MemberCards.for_app`) and opens the website's
  `account/?next=card`, which goes on to the card maker after signing in.
- **Classes** (`TeamClass`, once or weekly until a date, for some subteams or every team;
  `ClassSkip` cancels one day): set on the admin calendar. Attendance is worked out, never stored:
  a student of the class's teams came if signed in during it (late or left early past
  `FC_CLASS_GRACE_MINUTES`=10), else missed, or excused when they filed an `Absence` ("I can't come",
  today up to 90 days ahead, from the app). Expected = active students created before the class
  ended; other teams' students who came are counted apart. `Announcement`s go to every team or some.
- **Student app** (`/api/student/*`, the `fc_student` cookie): four tabs (home, calendar, hours,
  messages) with only the student's own hours, visits, points, classes and absences, how many are in
  (counts), and announcements. `LateNightJob` on their phone notifies sign-ins and sign-outs (under
  2 h old), announcements and mentors' answers; the first check after linking only takes note.
- **Updates**: the server updates itself from GitHub (System → Updates, or at night when nobody is
  in), backing up first and going back when the new version doesn't start. Downloads (models,
  cloudflared) fall back past certificate errors (`scripts/fetch.py`: OS check, certifi, curl,
  PowerShell/wget), always verifying.
- **Data out**: daily ZIP of CSVs (`FC_AUTO_EXPORT_DAYS`=14 kept) and daily full backups
  (`FC_AUTO_BACKUP_DAYS`=7 kept) in `data/`. A backup holds everything (faces, embeddings, accounts)
  and can be restored on the same or a new server; installers back up before changing an install
  and take `--restore FILE` / `-Restore FILE`.

## Architecture

**Backend (`app/`).** `app/main.py:create_app` is a factory. Its lifespan builds the face engine, loads
every embedding into an in-memory index (`app/core/index.py`), and keeps per-process state on
`app.state` (sightings, liveness and learning memory, login throttle). So the server is a single
process: never multiple workers, and data changed behind its back (a CLI restore) needs a restart.
`_closing_watch` runs every minute: the night update check, late-night notes, auto sign-out, purging
old captures, the daily export and the daily backup. A failure is logged and retried.

- `app/api/*` routers stay thin. Rules live in `app/services/*` and face code in `app/core/*`.
  Permissions come from dependencies in `app/api/deps.py` (`AccountDep`, `require_account` (viewers
  read only, temporary password first), `MentorDep`, `AdminDep`, `kiosk_guard` (returns the paired
  `KioskDevice` or None; `KioskScreenDep`)).
- Errors are `ServiceError`s (`app/services/errors.py`) with a stable `code` and `params`. The pages
  translate the code (`errors.<code>` in both i18n catalogs); so does the app (`ui/Errors.java` plus
  strings in both languages, else it shows the English `detail`). A new code needs all of these.
- Faces: `app/core/service.py:FaceService` wraps YuNet detection, recognition by SFace weighed with
  MobileFaceNet (`FC_FACE_MODELS`, default `sface:0.3,mobilefacenet:0.7`, see `recognizers.py`;
  `FC_MATCH_THRESHOLD`=0.50 on SFace's scale, whose own threshold of 0.40 anchors the weighing) and anti-spoofing with MiniFASNet (`FC_LIVENESS_MODELS`, default
  `minifasnetv2:0.25,minifasnetv1se:0.75`, threshold 0.5 averaged over a person's last 3 scans within
  10 s, `liveness.py`). A refused face is logged as `spoof` and never learned, saved or registered.
  Missing model files are left out with a warning. MobileFaceNet (InsightFace buffalo_sc) is licensed
  for non-commercial research only. MiniFASNet weights are converted to ONNX by
  `scripts/minifasnet.py` (no PyTorch, output pinned by SHA-256).
- `app/services/access.py` turns one kiosk frame into sign-ins and sign-outs. Related services:
  `captures.py` (unknown faces), `learning.py`, `attendance.py` (hours, auto sign-out),
  `presence.py` (late nights), `ledger.py` (points, the calendar), `classes.py` (classes, their
  attendance, absences), `announcements.py`, `student.py` (everything a student's phone reads),
  `phone_links.py`, `qr_signin.py`, `corrections.py`, `messages.py`, `member_cards.py`, `alerts.py` (what the app notifies about), `export.py`,
  `backup.py`, `website.py` (what the team website may ask) and `website_link.py` (its WebSocket).
  `ledger.py` imports `classes.py` inside functions (it imports ledger's `LocalTime`).
- Settings are `FC_*` environment variables or `.env` (`app/config.py`). `get_settings()` is cached
  with `lru_cache`, so scripts and CLIs construct `Settings()` themselves. Defaults worth knowing:
  `FC_ADMIN_PASSWORD` is `admin`, `FC_KIOSK_ACCESS` is `open`, the season starts 1 September unless
  `FC_SEASON_START` is set, and an empty `FC_SECRET_KEY` means a random key per start (every session
  ends on restart; installers write a fixed one).
- Database: models in `app/models.py`, SQLite by default, no migrations. `upgrade_schema` creates new
  tables and adds new nullable columns at start-up, so schema changes must be additive only (never
  rename or drop). Enums are `StrEnum`s.
- Backups (`app/services/backup.py`): a ZIP with `manifest.json` (`format: "fcguestsys-backup"`,
  `format_version` 1, app version, table counts) and `tables/<name>.jsonl`. Enums are encoded by value,
  bytes as base64, datetimes in ISO format. A restore runs in one transaction after saving a
  `before-restore` backup, resets Postgres sequences, and must keep reading older backups.
- Self-update: the installers start `scripts/serve.py` (the launcher), which runs uvicorn with
  `FC_SUPERVISED=1`. `app/services/updates.py` only asks: it writes `data/update/request.json` and
  stops the server (`app.state.stop_server`, SIGINT); the launcher then runs `scripts/update.py apply`
  (backup, `git merge --ff-only` or GitHub's zip, pip only if requirements changed, models, an import
  check) and starts the new version, undoing it (`rollback`) if it exits or doesn't answer
  `/api/health` within 120 s. Only commits on `FC_UPDATE_BRANCH` whose `ci.yml` run passed are
  offered. At night (`FC_UPDATE_TIME`, 2 h window, nobody in, 20 min without events) it asks by
  itself, never retrying a version that failed. State lives in `data/update/` (available, state,
  settings, update.log). `update.py` and `fetch.py` use the standard library only, since they run
  while the packages may be changing. Tests set `auto_update=False`.
- Accounts: scrypt hashes, a dummy hash for unknown usernames, temporary passwords
  (`xxxx-xxxx-xxxx`) that must be changed. Changing a password, role or status bumps
  `session_version`, which ends other sessions. Sessions are a signed `fc_admin` cookie (8 h).

**Internet exposure (keep these rules intact).** The server is often published through a Cloudflare
Tunnel (`scripts/tunnel.py`): a named tunnel with `FC_PUBLIC_URL`, which `tunnel.sh` checks or sets
up (asking for the token and address). Quick tunnels on `*.trycloudflare.com` are for demonstrations
only: the server refuses requests to such a Host or X-Forwarded-Host (`security.py:through_quick_tunnel`,
code `quick_tunnel_off`, a bilingual page for pages) and `tunnel.sh` does not start one unless
`FC_ALLOW_QUICK_TUNNEL=true`. uvicorn runs with `--proxy-headers`, which trusts `X-Forwarded-*` from 127.0.0.1
only (where cloudflared connects from). `app/security.py` decides where a request comes from:
`came_through_proxy` (CF-Connecting-IP, CF-Ray, X-Forwarded-For, X-Real-IP, Forwarded) and
`on_local_network` (an explicit list of private ranges; Python's `is_private` also counts the
documentation ranges, so it is not used).

- Kiosk endpoints (detect, scan, register, capture photo, cameras) need a paired screen (an `fc_kiosk` cookie,
  stored hashed, kept 5 years; the student cookie `fc_student` lasts 2) or the server's own screen.
  With `FC_KIOSK_ACCESS=open` that applies only on the local network, reached directly: through any
  tunnel or proxy, from a public address, or with `FC_PUBLIC_URL` set, pairing is always required
  (`kiosk_devices.py:kiosk_mode`). Every tunnel also writes `FC_KIOSK_ACCESS=paired`. `config`,
  `status` (counts only) and `access` stay public.
- The first admin's placeholder password (`change-me`, `admin`, or anything under 10 characters) only
  signs in from the local network (`app/api/auth.py`, code `placeholder_password_remote`).
- `app/main.py` refuses POST/PUT/PATCH/DELETE that another site made a browser send (`Sec-Fetch-Site`,
  else `Origin` against Host, X-Forwarded-Host and `FC_PUBLIC_URL`, code `cross_site`). A sibling
  subdomain is the "same site" for SameSite cookies, and FastAPI only parses JSON bodies sent as
  `application/json`, so multipart uploads (backup restore) were the gap. The app and scripts send
  neither header.
- `/docs`, `/redoc` and `/openapi.json` are served only on the local network. HSTS is sent only on the
  `FC_PUBLIC_URL` host, never on the LAN, where `--https` uses a self-signed certificate.
- Sign-in is throttled per client address (5 failures per 5 min, shared by `/api/auth/link`).
  Sign-ins from the team website are throttled per visitor address and username (`web:` keys).
  Security headers and CSP (`script-src 'self'`, no inline scripts) are in `SECURITY_HEADERS`.
- The team website link is outbound only: this server dials the website, and nothing here listens for
  it. Turning the link off in the admin panel closes it.
- Known limits: the per-address throttle doesn't stop guessing from many addresses (Cloudflare Access
  on `/admin` and `/api/admin` is the suggested second lock). In Docker with cloudflared in another
  container, all tunnel visitors share one address for the throttle.

**Web pages (`web/`).** Plain HTML, CSS and ES modules: no build step, no framework, no CDN (fonts are
vendored; the kiosk must work without internet). `web/assets/js/lib` is shared (`api.js`, the DOM
builder `h()` in `dom.js` (never `innerHTML`), `i18n.js`, `qr.js` encoder), `kiosk/` is the kiosk
(`feeds.js`: one feed per webcam with its own camera, tracker, scanner, face tracks and overlay;
`cameras.js` chooses the webcams; `main.js` merges every feed's cards, one per person), and `admin/`
has one module per admin page. Every visible string goes through `t('…')` with the same key in
`i18n/en.js` and `i18n/zh-Hant.js`.
Controls that change data carry `dataset: { requires: 'mentor' }` (or `'admin'`): the page only hides
them, the server enforces the rule. Check page changes in both languages, on desktop and at ~390 px
(nothing may scroll sideways). Show and read times only through `lib/format.js`: it uses the workshop's
zone (`setTimeZone`, from `/api/kiosk/config`), not the browser's.

**Android app (`android/`).** Java with no libraries, compiled with `javac --release 11 -Werror`,
`aapt2` and `d8` by `android/build.sh`. Java warnings fail the build. Screens are native views built in
code (`ui/Ui.java`, `screens/*`, `MainActivity` with four tabs; student mode is `StudentActivity`
with its own four tabs in `student/`). They talk to the same JSON API as the
admin panel through `net/Api.java` (`Http`, `Cookies`, `Server` holds the address and certificate
pin), run server calls through `Async`, and show errors with `ui/Errors.java`. `qr/` holds a QR
decoder for linking. `Updater`/`UpdateJob` install updates from the latest GitHub release.
Strings live in `res/values/` and `res/values-b+zh+Hant/` with the same names and arguments. The app
targets SDK 35 (edge to edge): `Ui.padForSystemBars` adds the system-bar insets to a view's own
padding. The kiosk itself stays in a browser. `android/VERSION` holds major.minor; CI adds the run
number. A push to `main` that changes `android/**` publishes a release `v<major.minor.run>` with
`8806-workshop.apk` (`android/ci_release.sh`). `android/keystore.jks*` is the local signing key and is
gitignored. The only in-repo Android test is the QR reader test. Screens have been checked with a
Robolectric screenshot harness kept outside the repo.

**iOS app (`ios/`).** SwiftUI, iOS 17+, Swift 5 language mode, no packages. The Xcode project is
generated by XcodeGen from `ios/project.yml` (not in git). It mirrors the Android app screen for screen
(`Workshop/Screens/*` mentor tabs, `Workshop/Student/*` student mode) over the same API (`Net/API.swift`,
`HTTP.swift` with certificate pinning, cookies in the Keychain). Liquid Glass (`.glassEffect`,
`.buttonStyle(.glass)`) sits behind `#if compiler(>=6.2)` and `#available(iOS 26)` with a material
fallback (`UI/Theme.swift`). Strings: `L("name", args…)` / `P("name", count…)` read
`Localizable.strings` made by `ios/strings.py` from the Android `strings.xml` files plus
`ios/strings/{en,zh-Hant}.xml` (iOS-only names start with `ios_`); never build a key from pieces
(`L("class_" + x)`), the `--check` can't see it. Toasts and confirmations go through `AppState`
(an overlay window, so they show above sheets); inside a sheet show errors inline. Notifications
(`Background/Alerts.swift`) port `LateNightJob`: a check when the app opens and a best-effort
`BGAppRefreshTask`, no push. App updates (`Background/AppUpdates.swift`) find the newest `ios-v*`
release; iOS can't install it itself, so the app links to AltStore/SideStore and the release page.
The TestFlight configuration (scheme *Workshop TestFlight*, `APP_DISTRIBUTION=testflight`, no
`UPDATE_REPO`) drops all of that, since App Review forbids naming other app stores (2.3.10); see
`ios/TESTFLIGHT.md` (App Store Connect setup, a demo server for reviewers, review-notes drafts).
Every build fails without `Workshop/PrivacyInfo.xcprivacy` (App Store Connect refuses uploads that
use `UserDefaults` without a declared reason) or with `LSApplicationQueriesSchemes`. Both apps link
to `PRIVACY.md` (English and zh-Hant), which must stay true to what the server stores.
`ios.yml` builds the unsigned IPA, checks the TestFlight copy, and takes screenshots (`-screen <name>`, `-link <url>` and
`-noPrompts YES` launch arguments); a push to `main` changing `ios/**` publishes `ios-v<VERSION>.<run>`,
never marked latest (the Android updater reads releases/latest). The IPA is signed by whoever
installs it (AltStore, SideStore, Sideloadly or a developer account).

**Installers and deployment.** `install.sh` (Linux/macOS, systemd service) and `install.ps1` (Windows,
scheduled task, launched by `install.cmd`) share `scripts/install_helper.py`. They create the venv,
download models, write `.env` (mode 600, a generated `FC_SECRET_KEY`), optionally set up HTTPS with a
self-signed certificate (`--https`), `--public-url` (sets `FC_PUBLIC_URL` and paired kiosks), and
`--restore`. Both start the server through `scripts/serve.py` (Windows: `data/run-server.cmd`, written
by `install_helper.py`; `install.ps1 -Start` still runs uvicorn directly). `install.ps1` is Authenticode-signed with `install-signing.cer`, and CI checks the
signature on Windows. Any edit breaks it until a maintainer signs it again (osslsigncode or
`Set-AuthenticodeSignature`, see CONTRIBUTING.md). Keep it ASCII with CRLF (`.gitattributes`). Docker:
`Dockerfile` and `compose.yaml`.

## Tests

`tests/conftest.py` has a `FakeEngine` (each vertical stripe of one colour is a "face"; black is
background), `make_image`/`make_stripes` to build frames, and the helpers `register()` and `scan()`.
Use `LanClient` rather than a bare `TestClient`: it gives the client a workshop-network address, which
open kiosks require (`client=("127.0.0.1", …)` plus tunnel headers simulates cloudflared).
`tests/test_internet.py` covers the internet-exposure rules. `test_engine_integration.py` and some
model tests use the real models when they are downloaded. With osslsigncode installed, `pytest` also
checks the `install.ps1` signature.

## Conventions

- Never commit real people's photos, names, databases (`data/`), exports, `.env`, `*.pfx`/`*.pass`
  or the Android keystore. Demo people are fictional; test images are generated in code.
- Writing style (docs, messages, UI text): plain, concrete and short; say what happens and why.
  Translate every new UI string, error code and app string into zh-Hant as well.
- Commits: a short summary line (under ~70 characters), then what changed and why; one topic per
  pull request. Pull request bodies have been written as "What changes" (per commit) and "How it was
  checked" (tests, browser, live server, CI).
- Work lands on `main` through pull requests merged with a merge commit after CI passes. The
  maintainer usually asks for the whole sequence: open the PR, merge it, watch CI on `main` and the
  app release. Don't open or merge a PR unless asked. GitHub access here is `gh api` (REST) only.
  CI can be started on a branch with
  `gh api -X POST repos/catfem/FCguestsys/actions/workflows/ci.yml/dispatches -f ref=<branch>`
  (likewise `android.yml`); a PR is merged with
  `gh api -X PUT repos/catfem/FCguestsys/pulls/<n>/merge -f merge_method=merge`.

## Plans

`docs/plans/` holds ideas written down but not built.

- `shared-hub.md` (first part built): accounts stay on this server; the website's hub only relays
  over the outbound WebSocket (see *Team website* above). Still a plan: people and member cards owned
  by the hub, numbered outboxes so changes made while the workshop is off are not lost, and students
  signing up with a join code. No Supabase or other hosted services.
- `rooms-and-map.md` (on hold): floor plans, rooms and room cameras that record who goes into a
  specific room (`RoomVisit`, apart from `AccessEvent`). Classes are not part of it any more. Already
  done from it: several named cameras per kiosk, a kiosk at each door, paired screens' cameras on the
  server.

## History (for context)

Recent pull requests to `main` (catfem/FCguestsys): #21 and earlier, the kiosk, admin panel, Android
app, phone linking, messages and updater. #22, kiosk recognition fixes (every face named or saved,
smooth face box), learning from the kiosk, the two-model recognition, anti-spoofing, backup and
restore. #23, the Android "Can't reach the server" page lost its margins (insets replaced padding).
#24, kiosks forced to pairing through tunnels, plus the placeholder-password, cross-site and API-docs
fixes from a security review. #25, this file. #26, several webcams per kiosk (named, each with its own
direction, `AccessEvent.camera`) and the rooms plan. #27, any number of kiosks on one server, one per
door, each paired screen keeping its cameras on the server (`KioskCamera`). #28, the shared-hub plan;
classes on the calendar with attendance worked out from sign-ins, "I can't come" and announcements;
the student app's four tabs and its sign-in and announcement notifications; classes on the mentor
app's day screen. The latest app release was v2.3.48. Then (one branch): model downloads past
certificate errors, the Cloudflare 1003 diagnosis in `tunnel.py` (quick tunnels over HTTP/2, a
watch on the address, a quick-address message in the apps), the server's self-update, and the
iOS app (#29). #30, iOS ready for TestFlight and the privacy policy in both apps. #31, iOS
screenshots wait for each screen's data. #32, quick tunnels only when `.env` allows them. #33 to #35,
recognition and tunnel fixes (learning from matches of 0.60 up, finding the tunnel token). #36,
people and photos admin-only, QR sign-in for the admin panel, tab sessions, photos on demand. #37,
fewer wrong names (two scans agree, look-alikes, the access log's photo and "Not them?"). #38,
students' own logins, the link to the team website (with catfem/8806web#30, its sign-in page and
hub), and the apps signing students in to student mode. The latest app releases were v2.3.63
(Android) and ios-v1.0.31. #39, updates found the newest passed CI run without GitHub's lagging
filter. #40, self-service member cards (made on the website, physical cards and fees in the admin
panel); releases v2.3.68 and ios-v1.0.38. Then a polish round: pages show the workshop's time from any
browser, the student app's member-card section, `member_cards.csv` in the export, a truthful privacy
line on the kiosk.
