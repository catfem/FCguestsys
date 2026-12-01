# FCguestsys

Face-recognition based access control for a physical space. People check **in** and **out** by looking at a
regular webcam. Registered users and guests are greeted by name with their ID, job position and description,
and unknown visitors can register themselves on the spot as a **guest** or a **new user**.

The system has three parts:

| Part | What it does | Where |
| --- | --- | --- |
| **User interface (kiosk)** | Live camera, automatic recognition, greeting, check-in/out, self-registration | `/` → `web/index.html` |
| **Admin panel** | Dashboard, manage people & face samples, approve/disable, access log, maintenance | `/admin` → `web/admin.html` |
| **Core** | Open-source face detection + recognition, embedding index, access rules | `app/core`, `app/services` |

## Features

- **Hands-free recognition** — the kiosk scans continuously and greets recognized people with their name, ID
  number, job position, department and description.
- **Entry / Exit / Auto modes** — run one kiosk that toggles automatically, or two kiosks (one per door).
  A cooldown stops someone standing in front of the camera from being toggled in and out.
- **Self-registration** — unknown faces are offered *"I'm a guest"* or *"New user"*. The kiosk takes 5 photos
  automatically. Guests get a temporary pass (24 h by default). New users can be made to need admin approval.
- **Duplicate protection** — a face that is already enrolled cannot be registered again under another name.
- **Admin panel** — live dashboard (who is inside, recent activity), searchable people directory, edit every
  field, enable/disable/approve, add face samples from the camera or by upload, delete samples or people,
  paginated access log, purge expired guests, rebuild the index.
- **Access rules** — disabled people, pending users and expired guest passes are recognized but **denied**, and
  the reason is shown and logged.
- **Modern, clean UI** — responsive layout, automatic light/dark mode, no build step and no external CDNs.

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
  index.html           Kiosk
  admin.html           Admin panel
  assets/css/          base.css (design system), kiosk.css, admin.css
  assets/js/           api, camera, ui, icons, kiosk; admin/* views
scripts/download_models.py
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
