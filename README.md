# FCguestsys

Face-recognition based access control for a physical space. People check **in** and **out** by looking at a
regular webcam. Registered users and guests are greeted by name with their ID, job position and description,
and unknown visitors can register themselves on the spot as a **guest** or a **new user**.

The system has three parts:

| Part | What it does | Where |
| --- | --- | --- |
| **User interface (kiosk)** | Live camera, automatic recognition, greeting, check-in/out, self-registration | `/` → `web/index.html` |
| **Admin panel** | Overview, people & face photos, approvals, access log with CSV export, maintenance | `/admin` → `web/admin.html` |
| **Core** | Open-source face detection + recognition, embedding index, access rules | `app/core`, `app/services` |

## Features

- **Hands-free recognition** — the kiosk scans continuously and greets recognized people with their name, ID
  number, job position, department and description.
- **Entry / Exit / Auto modes** — run one kiosk that toggles automatically, or one kiosk per door pinned
  with `/?mode=in` and `/?mode=out`.
  A cooldown stops someone standing in front of the camera from being toggled in and out.
- **Self-registration** — unknown faces are offered *"I'm a guest"* or *"New user"*. The kiosk takes 5 photos
  automatically. Guests get a temporary pass (24 h by default). New users can be made to need admin approval.
- **Duplicate protection** — a face that is already enrolled cannot be registered again under another name.
- **Admin panel** — live dashboard (who is inside, recent activity), searchable people directory, edit every
  field, enable/disable/approve, add face samples from the camera or by upload, delete samples or people,
  paginated access log, purge expired guests, rebuild the index.
- **Access rules** — disabled people, pending users and expired guest passes are recognized but **denied**, and
  the reason is shown and logged.
- **Editorial interface** — see [Interface](#interface) below. Responsive down to phone width, no build step,
  no external CDNs (fonts are self-hosted).

## Interface

The web pages follow a Swiss/editorial print layout rather than an app dashboard:

- **Palette:** warm paper `#FAF9F6`, charcoal ink `#18181B` and one accent, moss `#2F5D46`. The accent
  means *live* or *admitted*. Brick `#9E3A24` appears only for refusals and destructive buttons.
- **Type:** Instrument Serif for headlines, names and figures; IBM Plex Sans for text; IBM Plex Mono for IDs,
  times and labels. All three are OFL-licensed and served from `web/assets/fonts/`.
- **Structure:** square corners, 1px rules instead of cards and shadows, asymmetric 7/5 grids, a ruler
  divider under the kiosk masthead, print crop marks around the 4:3 camera frame, and a perforated
  guest pass after registration.

What the kiosk does to stay up unattended:

| Situation | Behaviour |
| --- | --- |
| Server unreachable | Scans back off 1 s → 2 s → … → 15 s; the footer shows the state and recovers on its own |
| Slow response | Each scan times out after 10 s; a late answer is dropped if the screen has moved on |
| Camera unplugged or busy | Shown on the camera frame; retried every 5 s and whenever a device is plugged in |
| Camera permission denied / page not on HTTPS | Explained in plain words with a retry button |
| Screen dimming | Requests a screen wake lock, again each time the tab becomes visible |
| Someone walks away mid-form | Unknown screen resets after 30 s, registration after 2 min of no typing |
| Reception approves or disables someone | Takes effect on the very next scan, even within the repeat-scan cooldown |

And in the admin panel:

- Every page gets an `AbortController`; leaving a page cancels its requests, so a slow answer never paints
  over a newer page.
- Filters and search live in the URL (`#/people?view=guests&q=jensen`), so reload and back keep them.
- An expired session sends you to sign-in with a notice instead of failing silently.
- The person editor asks before discarding unsaved edits or photos (Cancel, ×, Escape or backdrop), and
  saves only the fields that changed.
- Photos for an existing person upload one by one, so a single blurry photo doesn't fail the batch.
- The CSV export of the access log neutralises spreadsheet formulas in names.

## Languages

The kiosk and the admin panel are available in **English** and **Traditional Chinese (繁體中文)**,
switched with the EN | 繁中 control (kiosk masthead, admin sidebar and sign-in page).

| Which language a screen uses | First match wins |
| --- | --- |
| 1. URL | `/?lang=zh-Hant` (also `zh-TW`, `zh-HK`) pins a kiosk; not remembered |
| 2. The visitor's choice | Picking EN or 繁中 is remembered in that browser |
| 3. Server default | `FC_DEFAULT_LANGUAGE=zh-Hant` or `en` (or `install.sh --language zh-Hant`) |
| 4. Browser | `zh-TW`, `zh-HK`, `zh-Hant` → 繁體中文; anything else → English |

What is translated, and how:

- **All interface text** lives in `web/assets/js/i18n/en.js` and `zh-Hant.js` (Taiwan wording:
  簽到/簽退, 訪客證, 核准). `node scripts/check_i18n.mjs` (also run by `pytest`) fails if the two drift
  apart, a placeholder differs, or the HTML/JS uses a key that does not exist.
- **Server errors** carry a stable code next to the English text — `{"detail": …, "code":
  "face_registered", "params": {"name": "林怡君"}}` — and the browser shows the translated message.
  A test checks every code the API can return has a translation.
- **Refusal reasons** in the access log are stored with a code (`disabled`, `pending`, `expired`),
  so old and new log entries read correctly in either language. Older databases get the new
  column automatically at start-up.
- **Dates, times and sorting** follow the language: 上午09:41, 12月1日星期二, and the People list in
  stroke-count order (王 吳 李 林 張 …) for Chinese.
- **Fonts:** Noto Serif TC (思源宋體) for headlines and Noto Sans TC (思源黑體) for text are self-hosted
  in `web/assets/fonts/cjk/` (7.6 MB, OFL), split into ~100 slices by character range, so a browser
  downloads only the slices for characters on screen — usually a few hundred KB. Kiosks need no
  Chinese fonts installed and no internet.
- **CSV export** includes a UTF-8 byte-order mark, so Excel opens Chinese names correctly.
- **Demo data:** `python scripts/seed_demo.py --lang zh-Hant` adds the same story with Taiwanese names
  and job titles (the default follows `FC_DEFAULT_LANGUAGE`).

Adding a language means a new catalog file next to the two above plus one line in
`web/assets/js/lib/i18n.js`; the check script tells you which keys are missing.

## How recognition works

```
 browser webcam ──JPEG frame──▶ POST /api/kiosk/scan
                                   │
                                   ▼
                        ┌──────────────────────┐
                        │ YuNet face detector  │  → bounding box + 5 landmarks
                        └──────────┬───────────┘
                                   ▼
                        ┌──────────────────────┐
                        │ align & crop 112×112 │
                        └──────────┬───────────┘
                                   ▼
                        ┌──────────────────────┐
                        │ SFace embedding      │  → 128-d L2-normalised vector
                        └──────────┬───────────┘
                                   ▼
                        ┌──────────────────────┐
                        │ FaceIndex (cosine)   │  → best person ≥ threshold?
                        └──────────┬───────────┘
                                   ▼
                        AccessService: rules → direction → AccessEvent
```

Both models are open source and come from the [OpenCV Model Zoo](https://github.com/opencv/opencv_zoo)
(YuNet: MIT, SFace: Apache-2.0). They run on the CPU through OpenCV's DNN module, so you need no GPU and
no dlib build. Each enrolled photo is stored as an embedding (`float32[128]`) plus a small aligned face
thumbnail for the admin panel. Matching compares a frame against every stored sample at once
(a single matrix-vector product), which handles tens of thousands of samples easily.

The engine sits behind a small `FaceEngine` protocol (`app/core/engine.py`). You can swap in another
library, such as InsightFace or `face_recognition`, by implementing `analyze(image) -> list[DetectedFace]`.

## Quick start

### One script

`install.sh` does everything below in one go: checks for Python 3.12+, creates `.venv`, installs the
packages, downloads and checksums the models, writes `.env` with a random `FC_SECRET_KEY` and an admin
password (asked for, or generated and shown once), then starts the real server on a spare port to prove it
works. Running it again is safe: it keeps your `.env`, certificate and database.

```bash
./install.sh
```

Useful options (all of them: `./install.sh --help`):

| Option | What it does |
| --- | --- |
| `--https` | Creates a self-signed certificate in `data/tls/` so tablets and other PCs can use their camera |
| `--location "Harbour Street office · Main entrance"` | Sets the name on the kiosk masthead |
| `--language zh-Hant` | Interface language when a browser has not chosen one: `auto`, `en` or `zh-Hant` |
| `--demo` | Adds the demo people and scans (only into an empty database) |
| `--service` | Installs a systemd service that starts on boot (Linux; asks for sudo only for this step) |
| `--start` | Starts the server when the install finishes |
| `--yes` | Never asks; generates the admin password and prints it once |

On a machine without the code, the script clones it first:

```bash
curl -fsSL https://raw.githubusercontent.com/catfem/FCguestsys/main/install.sh | bash -s -- --dir ~/fcguestsys --https
```

It clones the `main` branch; add `--branch NAME` to install another branch, or `--repo URL` for a fork.
Windows: use WSL or the Dockerfile.

### By hand

Requires **Python 3.12+**.

```bash
python -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

```bash
python scripts/download_models.py
```

```bash
cp .env.example .env   # then set FC_ADMIN_PASSWORD and FC_SECRET_KEY
```

Optional, to see the admin panel with realistic data (nine people and a morning of scans, without face
photos — the script refuses to run on a database that already has people):

```bash
python scripts/seed_demo.py
```

```bash
uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000
```

Open <http://localhost:8000> for the kiosk and <http://localhost:8000/admin> for the admin panel.
Interactive API docs are at <http://localhost:8000/docs>.

### Docker

```bash
docker build -t fcguestsys .
```

```bash
docker run -p 8000:8000 -v fcdata:/app/data -e FC_ADMIN_PASSWORD=change-me -e FC_SECRET_KEY=$(openssl rand -hex 32) fcguestsys
```

### Using the camera from another device (HTTPS)

Browsers only allow camera access on `localhost` or over **HTTPS**. To use a tablet or another PC as the
kiosk, put the app behind a TLS reverse proxy (Caddy, nginx) or run uvicorn with a certificate:

```bash
uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8443 --ssl-keyfile key.pem --ssl-certfile cert.pem
```

## Configuration

All settings are environment variables with the `FC_` prefix (a `.env` file is read automatically).

| Variable | Default | Description |
| --- | --- | --- |
| `FC_LOCATION_NAME` | `Main entrance` | Shown on the kiosk masthead and admin sidebar, e.g. `Harbour Street office · Main entrance` |
| `FC_DEFAULT_LANGUAGE` | `auto` | `auto` follows each browser; `en` or `zh-Hant` sets the default (see [Languages](#languages)) |
| `FC_ADMIN_USERNAME` | `admin` | Admin login name |
| `FC_ADMIN_PASSWORD` | `admin` | Admin password. **Change it**; the dashboard warns while it is the default |
| `FC_SECRET_KEY` | random | Signs the admin session cookie. If unset, sessions reset on every restart |
| `FC_DATABASE_URL` | `sqlite:///./data/fcguestsys.db` | Any SQLAlchemy URL (SQLite, PostgreSQL, …) |
| `FC_MODELS_DIR` | `./models` | Where the ONNX models live |
| `FC_MATCH_THRESHOLD` | `0.40` | Minimum cosine similarity to accept a match. Higher means stricter |
| `FC_DETECTION_SCORE_THRESHOLD` | `0.85` | Minimum detector confidence |
| `FC_MIN_FACE_SIZE` | `60` | Ignore faces narrower than this many pixels (too far away) |
| `FC_SCAN_COOLDOWN_SECONDS` | `15` | Repeated scans of the same person within this window repeat the last decision |
| `FC_GUEST_PASS_HOURS` | `24` | Default guest pass length |
| `FC_REQUIRE_USER_APPROVAL` | `false` | Users who self-register at the kiosk start as *pending* until an admin approves them |
| `FC_REGISTRATION_SAMPLES` | `5` | Photos taken at kiosk registration |

**Tuning tip:** SFace's reference threshold is 0.363. The default of 0.40 is a little stricter. Raise it
(for example to 0.5) if strangers are ever matched, or lower it if enrolled people are often reported as
unknown. Enrolling several samples per person, in the lighting at the door, matters more than the threshold.

## API

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/kiosk/config` | – | Kiosk settings |
| `POST` | `/api/kiosk/scan` | – | `image` (file) + `mode` (`auto`/`in`/`out`) → recognition result and access decision |
| `POST` | `/api/kiosk/register` | – | Profile fields + `images[]` → new guest or user |
| `POST` | `/api/auth/login` · `/logout` | – | Admin session |
| `GET` | `/api/admin/stats` · `/system` | admin | Dashboard numbers, engine and policy info |
| `GET/POST` | `/api/admin/people` | admin | List (filters: `q`, `type`, `status`, `inside`) / create with images |
| `GET/PATCH/DELETE` | `/api/admin/people/{id}` | admin | Read / update any field / delete |
| `POST` | `/api/admin/people/{id}/samples` | admin | Add face samples |
| `GET/DELETE` | `/api/admin/samples/{id}[/image]` | admin | Sample thumbnail / delete sample |
| `GET/DELETE` | `/api/admin/events` | admin | Paginated access log / clear |
| `POST` | `/api/admin/maintenance/purge-expired-guests` | admin | Delete expired guests |
| `POST` | `/api/admin/maintenance/reload-index` | admin | Rebuild the in-memory index |

## Project structure

```
app/
  main.py              App factory: wiring, middleware, static pages
  config.py            Settings (FC_* environment variables)
  database.py          SQLAlchemy engine / sessions
  models.py            Person, FaceSample, AccessEvent
  schemas.py           Pydantic request/response models
  security.py          Credential check, login throttling
  core/                ── Face recognition core (no web or DB code)
    engine.py          FaceEngine protocol + OpenCV YuNet/SFace engine
    index.py           In-memory cosine-similarity index
    service.py         Detect → embed → match helpers
    imaging.py         Image decode/encode, embedding (de)serialisation
  services/            ── Business rules
    people.py          Enrolment, duplicate checks, CRUD, purge, stats
    access.py          Access rules, direction, cooldown, access log
  api/                 ── HTTP routers
    kiosk.py  auth.py  admin.py  deps.py
web/
  index.html           Kiosk markup and view templates
  admin.html           Admin shell
  assets/css/          fonts.css, base.css (design system), kiosk.css, admin.css
  assets/fonts/        Instrument Serif, IBM Plex Sans/Mono; cjk/ Noto Sans/Serif TC slices (woff2, OFL)
  assets/img/          ruler and perforation SVG tiles
  assets/js/i18n/      en.js, zh-Hant.js — every interface string
  assets/js/lib/       api (timeouts, cancellation), camera, dom, format, i18n, ui, wakelock
  assets/js/kiosk/     main (state machine), scanner, overlay, views
  assets/js/admin/     main (router, session), overview, people, person-editor, log, system
scripts/download_models.py   Fetch the ONNX models
scripts/seed_demo.py         Demo people and access history (--lang en|zh-Hant)
scripts/check_i18n.mjs       Checks the two language catalogs against each other and the code
tests/                 API tests run against a fake engine; integration tests use the real models
```

## Development

```bash
pip install -r requirements-dev.txt
```

```bash
pytest
```

```bash
ruff check . && ruff format --check .
```

The API tests swap in a deterministic fake engine, so they run without the models. The integration tests in
`tests/test_engine_integration.py` use the real models with OpenCV sample photos, and are skipped when the
models are not downloaded.

## Security & privacy notes

- Faces are stored as numeric embeddings plus a small face thumbnail. Both are kept only in your database.
  Thumbnails are visible only to logged-in admins.
- Admin sessions are signed, `SameSite=Strict`, HTTP-only cookies. Failed logins are throttled per client.
- Responses include a strict Content-Security-Policy and other hardening headers.
- **No liveness detection:** a good printed photo or a phone screen may fool a standard 2D camera. For
  high-security doors, add an anti-spoofing / liveness model or an IR or depth camera. Treat this system as
  a convenience and visitor-management layer, not as the only lock.
- The kiosk endpoints are public by design (anyone at the kiosk can register). Use
  `FC_REQUIRE_USER_APPROVAL=true` if new users must be vetted, and keep the server on a trusted network.
- Check local regulations (such as GDPR or BIPA) about biometric data, consent notices and retention.
  *Purge expired guests* helps with retention.

## License

MIT. See [LICENSE](LICENSE).
