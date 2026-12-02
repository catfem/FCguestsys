#!/usr/bin/env bash
# FCguestsys installer for the Team 8806 workshop sign-in kiosk — one file, safe to run again.
#
# From a checkout:        ./install.sh
# On a fresh machine:     curl -fsSL <raw url of this file> | bash -s -- --dir ~/fcguestsys
#
# Steps: check Python 3.12+ → (clone) → virtualenv + packages → face models → .env with a
# secret key and admin password → optional HTTPS certificate, demo data, systemd service.
# Linux and macOS. On Windows use WSL, or the Dockerfile.

set -euo pipefail

# ------------------------------------------------------------------ defaults
REPO_URL="https://github.com/catfem/FCguestsys.git"
BRANCH="main"
INSTALL_DIR=""
HOST="0.0.0.0"
PORT="8000"
LOCATION=""
LOCATION_ZH=""
CLOSING_TIME=""
LANGUAGE_CHOICE=""
ADMIN_USER=""
ADMIN_PASSWORD=""
PYTHON=""
WANT_HTTPS=0
WANT_DEMO=0
WANT_SERVICE=0
WANT_START=0
ASSUME_YES=0
SERVICE_NAME="fcguestsys"
MIN_PY_MINOR=12

# -------------------------------------------------------------------- output
if [[ -t 1 ]]; then
  BOLD=$'\033[1m'; DIM=$'\033[2m'; RED=$'\033[31m'; GREEN=$'\033[32m'; YELLOW=$'\033[33m'; RESET=$'\033[0m'
else
  BOLD=""; DIM=""; RED=""; GREEN=""; YELLOW=""; RESET=""
fi
STEP=0
step() { STEP=$((STEP + 1)); printf '\n%s%02d  %s%s\n' "$BOLD" "$STEP" "$1" "$RESET"; }
info() { printf '    %s\n' "$*"; }
ok()   { printf '    %s✓%s %s\n' "$GREEN" "$RESET" "$*"; }
warn() { printf '    %s!%s %s\n' "$YELLOW" "$RESET" "$*" >&2; }
die()  { printf '\n%sInstall stopped:%s %s\n' "$RED" "$RESET" "$*" >&2; exit 1; }

usage() {
  cat <<EOF
Usage: install.sh [options]

Where to install
  --dir DIR              Clone into DIR when not run from a checkout (default: ./FCguestsys)
  --repo URL             Git repository to clone (default: $REPO_URL)
  --branch NAME          Branch to clone (default: $BRANCH)
  --python PATH          Python 3.12+ interpreter to use (default: first one found)

Settings written to .env (existing values are kept unless you pass the option)
  --location TEXT        Name on the kiosk masthead in English,
                         e.g. "Our Lady of Providence High School · Robotics workshop"
  --location-zh TEXT     The same in Chinese, e.g. "崇光高中 · 機器人工作室"
  --closing-time HH:MM   When the workshop closes; anyone still signed in 15 minutes later
                         is signed out automatically (default: 21:00)
  --language CODE        Interface language: auto (follow each browser), en, or zh-Hant
                         (Traditional Chinese; zh-TW and zh-HK are accepted too)
  --admin-user NAME      Admin username (default: admin)
  --admin-password PW    Admin password (default: ask, or generate one with --yes)
  --host ADDR            Address the server listens on (default: $HOST)
  --port N               Port (default: $PORT)

Extras
  --https                Create a self-signed certificate, so tablets and other PCs on the
                         network can use their camera (browsers require HTTPS for that)
  --demo                 Add a demo team (13 people, three weeks of workshop visits; only into
                         an empty database)
  --service              Install a systemd service that starts on boot (Linux, uses sudo)
  --start                Start the server in the foreground when the install finishes
  -y, --yes              Never ask questions; generate anything that is missing
  -h, --help             Show this help
EOF
}

# --------------------------------------------------------------------- flags
need_value() { [[ $# -ge 2 && -n "$2" ]] || die "$1 needs a value. See --help."; }
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dir) need_value "$@"; INSTALL_DIR="$2"; shift 2 ;;
    --repo) need_value "$@"; REPO_URL="$2"; shift 2 ;;
    --branch) need_value "$@"; BRANCH="$2"; shift 2 ;;
    --python) need_value "$@"; PYTHON="$2"; shift 2 ;;
    --location) need_value "$@"; LOCATION="$2"; shift 2 ;;
    --location-zh) need_value "$@"; LOCATION_ZH="$2"; shift 2 ;;
    --closing-time) need_value "$@"; CLOSING_TIME="$2"; shift 2 ;;
    --language) need_value "$@"; LANGUAGE_CHOICE="$2"; shift 2 ;;
    --admin-user) need_value "$@"; ADMIN_USER="$2"; shift 2 ;;
    --admin-password) need_value "$@"; ADMIN_PASSWORD="$2"; shift 2 ;;
    --host) need_value "$@"; HOST="$2"; shift 2 ;;
    --port) need_value "$@"; PORT="$2"; shift 2 ;;
    --https) WANT_HTTPS=1; shift ;;
    --demo) WANT_DEMO=1; shift ;;
    --service) WANT_SERVICE=1; shift ;;
    --start) WANT_START=1; shift ;;
    -y|--yes) ASSUME_YES=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unknown option '$1'. See --help." ;;
  esac
done

if ! [[ "$PORT" =~ ^[0-9]+$ ]] || (( PORT < 1 || PORT > 65535 )); then die "--port must be a number from 1 to 65535."; fi
normalize_language() {
  case "$1" in
    auto) echo auto ;;
    en|en-*|EN) echo en ;;
    zh-Hant|zh-hant|zh-TW|zh-tw|zh-HK|zh-hk|zh-MO|zh-mo|zh_TW|zh_HK) echo zh-Hant ;;
    *) return 1 ;;
  esac
}
if [[ -n "$LANGUAGE_CHOICE" ]]; then
  LANGUAGE_CHOICE="$(normalize_language "$LANGUAGE_CHOICE")" || die "--language must be auto, en or zh-Hant."
fi
if [[ -n "$CLOSING_TIME" ]]; then
  [[ "$CLOSING_TIME" =~ ^([01]?[0-9]|2[0-3]):[0-5][0-9]$ ]] || die "--closing-time must look like 21:00 (24-hour clock)."
fi
(( WANT_SERVICE && WANT_START )) && die "Use either --service (runs in the background) or --start, not both."

# Can we ask questions? (Not when piped from curl without a terminal, or with --yes.)
INTERACTIVE=0
if (( ! ASSUME_YES )) && [[ -r /dev/tty ]] && { : < /dev/tty; } 2>/dev/null; then INTERACTIVE=1; fi
ask() { # ask "Question" default → echoes the answer
  local answer=""
  if (( INTERACTIVE )); then read -r -p "    $1 [$2]: " answer < /dev/tty || true; fi
  printf '%s' "${answer:-$2}"
}

OS="$(uname -s)"

# ------------------------------------------------------------------- python
step "Checking Python"
py_ok() { "$1" -c "import sys; sys.exit(0 if sys.version_info >= (3, $MIN_PY_MINOR) else 1)" 2>/dev/null; }
if [[ -n "$PYTHON" ]]; then
  command -v "$PYTHON" >/dev/null 2>&1 || die "--python '$PYTHON' was not found."
  py_ok "$PYTHON" || die "$PYTHON is older than 3.$MIN_PY_MINOR."
else
  for candidate in python3.14 python3.13 python3.12 python3; do
    if command -v "$candidate" >/dev/null 2>&1 && py_ok "$candidate"; then PYTHON="$candidate"; break; fi
  done
fi
if [[ -z "$PYTHON" ]]; then
  case "$OS" in
    Darwin) hint="brew install python@3.12" ;;
    Linux) hint="sudo apt install python3.12 python3.12-venv   (Debian/Ubuntu), or sudo dnf install python3.12" ;;
    *) hint="install Python 3.12 or newer from python.org" ;;
  esac
  die "Python 3.$MIN_PY_MINOR or newer is required. Try: $hint"
fi
PYTHON="$(command -v "$PYTHON")"
ok "$("$PYTHON" -c 'import sys; print("Python", sys.version.split()[0])') at $PYTHON"

# ------------------------------------------------------------------ project
step "Locating the project"
SCRIPT_DIR=""
if [[ -n "${BASH_SOURCE[0]:-}" && -f "${BASH_SOURCE[0]}" ]]; then
  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi
is_project() { [[ -f "$1/requirements.txt" && -f "$1/app/main.py" ]]; }

if [[ -z "$INSTALL_DIR" && -n "$SCRIPT_DIR" ]] && is_project "$SCRIPT_DIR"; then
  ROOT="$SCRIPT_DIR"
  ok "Using this checkout: $ROOT"
else
  ROOT="${INSTALL_DIR:-$PWD/FCguestsys}"
  if is_project "$ROOT"; then
    ok "Using the existing copy in $ROOT"
  else
    command -v git >/dev/null 2>&1 || die "git is needed to download the project. Install git and run again."
    [[ -e "$ROOT" && -n "$(ls -A "$ROOT" 2>/dev/null)" ]] && die "$ROOT exists and is not an FCguestsys checkout. Choose another --dir."
    info "Cloning $REPO_URL ($BRANCH) into $ROOT"
    git clone --depth 1 --branch "$BRANCH" "$REPO_URL" "$ROOT" \
      || die "git clone failed. For a private repository, sign in first (gh auth login, or an SSH --repo URL)."
    is_project "$ROOT" || die "Branch '$BRANCH' does not contain the app. Pass the branch that does with --branch."
    ok "Cloned into $ROOT"
  fi
fi
cd "$ROOT"
mkdir -p data
VENV="$ROOT/.venv"
VPY="$VENV/bin/python"

# -------------------------------------------------------------- virtualenv
step "Installing Python packages"
if [[ -x "$VPY" ]] && ! py_ok "$VPY"; then
  warn "The existing .venv uses an older Python; recreating it."
  rm -rf -- "$VENV"
fi
if [[ ! -x "$VPY" ]]; then
  "$PYTHON" -m venv "$VENV" 2>/dev/null || {
    rm -rf -- "$VENV"
    [[ "$OS" == Linux ]] && die "Could not create a virtualenv. On Debian/Ubuntu: sudo apt install python3-venv (or python3.12-venv)."
    die "Could not create a virtualenv with $PYTHON."
  }
  ok "Created .venv"
fi
"$VPY" -m pip install --quiet --disable-pip-version-check --upgrade pip
"$VPY" -m pip install --quiet --disable-pip-version-check -r requirements.txt || die "pip could not install requirements.txt (see the error above)."
if ! "$VPY" -c "import cv2" 2>/dev/null; then
  [[ "$OS" == Linux ]] && die "OpenCV is installed but will not load. On Debian/Ubuntu: sudo apt install libglib2.0-0, then run again."
  die "OpenCV is installed but will not load: $("$VPY" -c 'import cv2' 2>&1 | tail -1)"
fi
ok "$("$VPY" -c 'import cv2, fastapi; print(f"OpenCV {cv2.__version__}, FastAPI {fastapi.__version__}")')"

# ------------------------------------------------------------------ models
step "Downloading face models"
"$VPY" scripts/download_models.py | sed 's/^/    /'

# --------------------------------------------------------------------- .env
step "Writing settings to .env"
[[ -f .env ]] || { cp .env.example .env; info "Created .env from .env.example"; }
chmod 600 .env

env_get() { # env_get KEY → value or empty (via the same parser the app uses)
  "$VPY" - "$1" <<'PY'
import sys
from dotenv import dotenv_values
print(dotenv_values(".env").get(sys.argv[1]) or "", end="")
PY
}
env_set() { # env_set KEY VALUE — replaces or appends, written single-quoted so $ " # stay literal
  "$VPY" - "$1" "$2" <<'PY'
import re, sys
from pathlib import Path
key, value = sys.argv[1], sys.argv[2]
quoted = "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"
path = Path(".env")
lines = path.read_text().splitlines()
pattern = re.compile(rf"^\s*(export\s+)?{re.escape(key)}\s*=")
for i, line in enumerate(lines):
    if pattern.match(line):
        lines[i] = f"{key}={quoted}"
        break
else:
    lines.append(f"{key}={quoted}")
path.write_text("\n".join(lines) + "\n")
PY
}
random_token() { "$VPY" -c "import secrets, sys; print(secrets.token_urlsafe(int(sys.argv[1])), end='')" "$1"; }

if [[ -z "$(env_get FC_SECRET_KEY)" ]]; then
  env_set FC_SECRET_KEY "$(random_token 32)"
  ok "Generated FC_SECRET_KEY (keeps admins signed in across restarts)"
fi

[[ -n "$ADMIN_USER" ]] && env_set FC_ADMIN_USERNAME "$ADMIN_USER"
[[ -n "$(env_get FC_ADMIN_USERNAME)" ]] || env_set FC_ADMIN_USERNAME "admin"

GENERATED_PASSWORD=""
current_password="$(env_get FC_ADMIN_PASSWORD)"
if [[ -n "$ADMIN_PASSWORD" ]]; then
  env_set FC_ADMIN_PASSWORD "$ADMIN_PASSWORD"
  ok "Admin password set from --admin-password"
elif [[ -z "$current_password" || "$current_password" == "admin" || "$current_password" == "change-me" ]]; then
  if (( INTERACTIVE )); then
    while :; do
      read -r -s -p "    Admin password (empty = generate one): " pw1 < /dev/tty; echo
      if [[ -z "$pw1" ]]; then break; fi
      if (( ${#pw1} < 10 )); then warn "Use at least 10 characters."; continue; fi
      read -r -s -p "    Repeat the password: " pw2 < /dev/tty; echo
      [[ "$pw1" == "$pw2" ]] && break
      warn "The passwords did not match."
    done
    ADMIN_PASSWORD="${pw1:-}"
  fi
  if [[ -z "$ADMIN_PASSWORD" ]]; then
    ADMIN_PASSWORD="$(random_token 15)"
    GENERATED_PASSWORD="$ADMIN_PASSWORD"
  fi
  env_set FC_ADMIN_PASSWORD "$ADMIN_PASSWORD"
  if [[ -n "$GENERATED_PASSWORD" ]]; then ok "Generated an admin password (shown at the end)"; else ok "Admin password saved"; fi
else
  ok "Keeping the existing admin password"
fi
unset pw1 pw2 current_password

if [[ -n "$LOCATION" ]]; then
  env_set FC_LOCATION_NAME "$LOCATION"
elif (( INTERACTIVE )); then
  existing="$(env_get FC_LOCATION_NAME)"
  env_set FC_LOCATION_NAME "$(ask "Workshop name on the kiosk (English)" "${existing:-Robotics workshop}")"
fi
if [[ -n "$LOCATION_ZH" ]]; then
  env_set FC_LOCATION_NAME_ZH "$LOCATION_ZH"
elif (( INTERACTIVE )); then
  existing="$(env_get FC_LOCATION_NAME_ZH)"
  env_set FC_LOCATION_NAME_ZH "$(ask "Workshop name on the kiosk (中文)" "${existing:-機器人工作室}")"
fi
ok "Kiosk location: $(env_get FC_LOCATION_NAME) / $(env_get FC_LOCATION_NAME_ZH)"

[[ -n "$CLOSING_TIME" ]] && env_set FC_CLOSING_TIME "$CLOSING_TIME"
closing="$(env_get FC_CLOSING_TIME)"
if [[ "$(env_get FC_AUTO_SIGN_OUT)" == false ]]; then
  ok "Workshop closes at ${closing:-21:00}; automatic sign-out is off"
else
  ok "Workshop closes at ${closing:-21:00}; anyone still signed in is signed out 15 minutes later"
fi

if [[ -n "$LANGUAGE_CHOICE" ]]; then
  env_set FC_DEFAULT_LANGUAGE "$LANGUAGE_CHOICE"
elif (( INTERACTIVE )) && [[ -z "$(env_get FC_DEFAULT_LANGUAGE)" || "$(env_get FC_DEFAULT_LANGUAGE)" == auto ]]; then
  while :; do
    answer="$(ask "Interface language: auto, en or zh-Hant (繁體中文)" "auto")"
    if chosen="$(normalize_language "$answer")"; then env_set FC_DEFAULT_LANGUAGE "$chosen"; break; fi
    warn "Type auto, en or zh-Hant."
  done
fi
case "$(env_get FC_DEFAULT_LANGUAGE)" in
  en) ok "Interface language: English" ;;
  zh-Hant) ok "Interface language: 繁體中文 (Traditional Chinese)" ;;
  *) ok "Interface language: follows each browser (English or 繁體中文)" ;;
esac

# --------------------------------------------------------------- self-check
step "Checking that the server can start"
# Start the real server on a spare local port, ask for /api/health and the kiosk page, stop it.
"$VPY" - <<'PY' || die "The server did not start (its output is above)."
import json, socket, subprocess, sys, time, urllib.request

sock = socket.socket()
sock.bind(("127.0.0.1", 0))
port = sock.getsockname()[1]
sock.close()

started = time.monotonic()
proc = subprocess.Popen(
    [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory",
     "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
)
direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never via a proxy
base = f"http://127.0.0.1:{port}"
try:
    while True:
        if proc.poll() is not None:
            print(proc.stdout.read())
            sys.exit(1)
        try:
            with direct.open(f"{base}/api/health", timeout=2) as response:
                health = json.load(response)
            break
        except OSError:
            if time.monotonic() - started > 60:
                print("    No answer within 60 seconds.")
                sys.exit(1)
            time.sleep(0.5)
    with direct.open(f"{base}/", timeout=5) as response:
        assert response.status == 200, f"kiosk page returned {response.status}"
    with direct.open(f"{base}/api/kiosk/config", timeout=5) as response:
        json.load(response)["location_name"]
    with direct.open(f"{base}/api/kiosk/status", timeout=5) as response:
        json.load(response)["mentor_needed"]  # exercises the time zone and closing time
    elapsed = time.monotonic() - started
    print(f"    ✓ Version {health['version']} answered in {elapsed:.1f} s; kiosk page, config and status OK")
finally:
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()
PY

# ------------------------------------------------------------------- extras
lan_ip() {
  "$VPY" - <<'PY' 2>/dev/null || true
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    s.connect(("192.0.2.1", 9))  # no packet is sent; this only picks the outgoing interface
    print(s.getsockname()[0], end="")
finally:
    s.close()
PY
}
LAN_IP="$(lan_ip)"
TLS_DIR="$ROOT/data/tls"
SCHEME="http"
TLS_ARGS=()

if (( WANT_HTTPS )); then
  step "Creating a self-signed HTTPS certificate"
  command -v openssl >/dev/null 2>&1 || die "openssl is needed for --https."
  mkdir -p "$TLS_DIR"
  if [[ -f "$TLS_DIR/cert.pem" && -f "$TLS_DIR/key.pem" ]]; then
    ok "Keeping the certificate in data/tls/"
  else
    san="DNS:localhost,DNS:$(hostname),IP:127.0.0.1${LAN_IP:+,IP:$LAN_IP}"
    openssl req -x509 -newkey rsa:2048 -nodes -days 825 -sha256 \
      -keyout "$TLS_DIR/key.pem" -out "$TLS_DIR/cert.pem" \
      -subj "/CN=FCguestsys" -addext "subjectAltName=$san" >/dev/null 2>&1 \
      || die "openssl could not create the certificate (OpenSSL 1.1.1 or newer is needed)."
    chmod 600 "$TLS_DIR/key.pem"
    ok "Certificate for $san (valid 825 days)"
    info "Browsers will warn once per device. Accept the warning, or install data/tls/cert.pem as trusted."
  fi
fi
if [[ -f "$TLS_DIR/cert.pem" && -f "$TLS_DIR/key.pem" ]]; then
  SCHEME="https"
  TLS_ARGS=(--ssl-keyfile data/tls/key.pem --ssl-certfile data/tls/cert.pem)
fi

if (( WANT_DEMO )); then
  step "Adding demo data"
  "$VPY" scripts/seed_demo.py | sed 's/^/    /' || warn "Demo data was not added (the database already has people)."
fi

# Relative paths: the server always runs from the project folder (.env uses relative paths too).
RUN_CMD=(.venv/bin/uvicorn app.main:create_app --factory --host "$HOST" --port "$PORT" --proxy-headers ${TLS_ARGS[@]+"${TLS_ARGS[@]}"})

if (( WANT_SERVICE )); then
  step "Installing the systemd service"
  if [[ "$OS" != Linux ]] || ! command -v systemctl >/dev/null 2>&1; then die "--service needs Linux with systemd."; fi
  SUDO=""
  (( EUID == 0 )) || { command -v sudo >/dev/null 2>&1 || die "--service needs root or sudo."; SUDO="sudo"; }
  RUN_AS="$(id -un)"
  [[ "$RUN_AS" == root ]] && warn "The service will run as root. Run install.sh as a normal user to avoid that; it asks for sudo only here."
  unit="/etc/systemd/system/$SERVICE_NAME.service"
  # systemd quoting: every argument in double quotes, with \ " and % escaped.
  exec_line=""
  for arg in "$VENV/bin/uvicorn" "${RUN_CMD[@]:1}"; do  # systemd needs an absolute program path
    arg="${arg//\\/\\\\}"
    arg="${arg//\"/\\\"}"
    arg="${arg//%/%%}"
    exec_line+="\"$arg\" "
  done
  $SUDO tee "$unit" >/dev/null <<EOF
[Unit]
Description=FCguestsys — Team 8806 workshop sign-in kiosk
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_AS
WorkingDirectory=$ROOT
Environment=PYTHONUNBUFFERED=1
ExecStart=${exec_line% }
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
  $SUDO systemctl daemon-reload
  $SUDO systemctl enable --now "$SERVICE_NAME" >/dev/null 2>&1 || die "systemd could not start the service. See: sudo journalctl -u $SERVICE_NAME"
  ok "Running as $RUN_AS; starts on boot. Logs: sudo journalctl -u $SERVICE_NAME -f"
fi

# ------------------------------------------------------------------ summary
display_host="localhost"
step "Done"
info "Kiosk:  $SCHEME://$display_host:$PORT/"
info "Admin:  $SCHEME://$display_host:$PORT/admin   (user: $(env_get FC_ADMIN_USERNAME))"
if [[ -n "$LAN_IP" && "$HOST" == "0.0.0.0" ]]; then
  info "On other devices: $SCHEME://$LAN_IP:$PORT/"
  [[ "$SCHEME" == "http" ]] && info "${DIM}Their camera only works over HTTPS — run again with --https.${RESET}"
fi
if [[ -n "$GENERATED_PASSWORD" ]]; then
  printf '\n    %sAdmin password: %s%s\n' "$BOLD" "$GENERATED_PASSWORD" "$RESET"
  info "Shown once. It is stored in $ROOT/.env (readable only by you)."
fi
if (( ! WANT_SERVICE && ! WANT_START )); then
  printf '\n    Start the server with:\n      cd %q && %s\n' "$ROOT" "$(printf '%q ' "${RUN_CMD[@]}")"
fi

if (( WANT_START )); then
  printf '\n    Starting the server. Stop it with Ctrl+C.\n\n'
  exec "${RUN_CMD[@]}"
fi
