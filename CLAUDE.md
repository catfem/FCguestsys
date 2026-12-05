# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

FCguestsys is Team 8806's workshop sign-in: a kiosk recognises faces and signs people in and out,
mentors run it from an admin panel and an Android app. Python 3.12+ (FastAPI, SQLAlchemy, OpenCV),
plain browser JavaScript, and Java for the app.

## Commands

```bash
source .venv/bin/activate              # python -m venv .venv && pip install -r requirements-dev.txt
python scripts/download_models.py      # face models into models/ (checksums verified)
python scripts/seed_demo.py --lang en  # fictional demo team into an empty database (or zh-Hant)
uvicorn app.main:create_app --factory --reload
```

What CI runs (run all of it before pushing):

```bash
ruff check . && ruff format --check .
pytest -q                                          # one test: pytest -q tests/test_kiosk.py::test_name
node scripts/check_i18n.mjs                        # en and zh-Hant catalogs match each other and the code
node scripts/check_qr.mjs && node scripts/check_tracks.mjs
git ls-files 'web/*.js' | xargs -n1 node --check
shellcheck install.sh tunnel.sh android/build.sh android/ci_signing_key.sh android/ci_release.sh android/test/qr_test.sh
android/test/qr_test.sh                            # the app's QR reader reads the admin panel's codes
```

Android (JDK 17+, SDK platform 35 and build-tools 35, no Gradle):

```bash
ANDROID_HOME=~/Android/Sdk ./android/build.sh      # or set ANDROID_PLATFORM / ANDROID_BUILD_TOOLS directly
```

Backups from a shell: `python -m app.backup save | restore FILE | list`.

## Architecture

**Backend (`app/`).** `app/main.py:create_app` is a factory; its lifespan builds the face engine,
loads every face embedding into an in-memory index (`app/core/index.py`), and keeps per-process
state on `app.state` (sightings, liveness and learning memory, login throttle). So the server is one
process: no multiple workers, and data changed behind its back (a CLI restore) needs a restart. A
background task (`_closing_watch`) runs every minute: late-night alerts, auto sign-out, purging old
unregistered faces, the daily export and the daily backup.

- `app/api/*` routers stay thin; rules live in `app/services/*`; face code in `app/core/*`.
  Permissions come from dependencies in `app/api/deps.py` (any account, viewers read-only, mentor,
  admin, `kiosk_guard`).
- Errors are `ServiceError`s (`app/services/errors.py`) with a stable `code` and `params`. The web
  pages translate the code (`errors.<code>` in both i18n catalogs) and so does the app
  (`android/.../ui/Errors.java` plus strings in both languages). A new code needs all of these.
- `app/core/service.py:FaceService` wraps detection (YuNet), recognition (SFace weighed with
  MobileFaceNet, `FC_FACE_MODELS`, see `recognizers.py`) and anti-spoofing (MiniFASNet,
  `liveness.py`). `app/services/access.py` turns one kiosk frame into sign-ins and sign-outs
  (cooldowns, still-in-view rule, unknown-face captures, learning extra samples).
- Settings are `FC_*` environment variables or `.env` (`app/config.py`). `get_settings()` is
  cached; scripts and CLIs construct `Settings()` themselves.
- Database: models in `app/models.py`, no migrations. `upgrade_schema` creates new tables and adds
  new nullable columns at start-up, so schema changes must be additive only (never rename or drop).
  Backups (`app/services/backup.py`) dump every table to JSONL in a ZIP and must keep restoring
  older backups.

**Internet exposure.** The server is often published through a Cloudflare Tunnel
(`scripts/tunnel.py`). `app/security.py` decides where a request comes from (`came_through_proxy`,
`on_local_network`). Kiosk endpoints require a paired screen through any tunnel or proxy, from
outside the local network, or with `FC_PUBLIC_URL` set, whatever `FC_KIOSK_ACCESS` says
(`app/services/kiosk_devices.py:kiosk_mode`). `app/main.py` also refuses cross-site changes
(`Sec-Fetch-Site`/`Origin`), serves the API docs only on the local network, and the placeholder
admin password only signs in locally (`app/api/auth.py`). Keep these rules intact.

**Web pages (`web/`).** Plain HTML, CSS and ES modules: no build step, no framework, no CDN (the
kiosk must work without internet). `web/assets/js/lib` is shared (API client, DOM builder `h()`,
i18n), `kiosk/` is the kiosk (camera, scanner, face tracks), `admin/` is one module per admin page.
Every visible string goes through `t('…')` with the same key in `i18n/en.js` and `i18n/zh-Hant.js`.
Controls that change data carry `dataset: { requires: 'mentor' }` (or `'admin'`); the page only
hides them, the server enforces it. Check page changes in both languages and at ~390 px width.

**Android app (`android/`).** Java with no libraries, built with `aapt2`/`javac`/`d8` by
`android/build.sh`; Java warnings fail the build (`-Werror`). Screens are native views built in code
(`ui/Ui.java`), talk to the same JSON API as the admin panel through `net/Api.java`, and run server
calls through `Async`. Strings live in `res/values/` and `res/values-b+zh+Hant/` with the same names.
A push to `main` that changes `android/**` publishes a GitHub release (`android/ci_release.sh`); the
app updates itself from the latest one.

**Installers.** `install.sh` (Linux/macOS) and `install.ps1` (Windows) share
`scripts/install_helper.py`. `install.ps1` is Authenticode-signed: any edit breaks the signature and
the Windows CI job until a maintainer signs it again (see CONTRIBUTING.md). Keep it ASCII with CRLF.

## Tests

`tests/conftest.py` provides a `FakeEngine` (each vertical stripe of one colour is a "face"), so API
tests need no models; `make_image`/`make_stripes` build frames. Use `LanClient`, not a bare
`TestClient`: it gives the client a workshop-network address, which open kiosks require.
`tests/test_engine_integration.py` and some liveness/model tests use the real models when present.

## Rules from CONTRIBUTING.md

- Never commit real people's photos, names, databases (`data/`), exports, `.env`, `*.pfx` or the
  Android keystore (`android/keystore.jks*`). Demo people are fictional; test images are generated.
- Commit messages: a short summary line, then what changed and why.
