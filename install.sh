#!/usr/bin/env bash
# FCguestsys installer for the Team 8806 workshop sign-in kiosk — one file, safe to run again.
#
# From a checkout:        ./install.sh
# On a fresh machine:     curl -fsSL <raw url of this file> | bash -s -- --dir ~/fcguestsys
#
# Steps: check Python 3.12+ → (clone) → virtualenv + packages → face models → a backup of the
# data already there → .env with a secret key and admin password → optional restore of a backup,
# HTTPS certificate, demo data, systemd service.
# Linux and macOS. On Windows, use install.ps1 (PowerShell) instead.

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
PUBLIC_URL=""
PYTHON=""
WANT_HTTPS=0
WANT_DEMO=0
WANT_SERVICE=0
WANT_START=0
ASSUME_YES=0
RESTORE_FILE=""
SERVICE_NAME="fcguestsys"
MIN_PY_MINOR=12

# -------------------------------------------------------------------- output
if [[ -t 1 ]]; then
  BOLD=$'\033[1m'; RED=$'\033[31m'; GREEN=$'\033[32m'; YELLOW=$'\033[33m'; RESET=$'\033[0m'
else
  BOLD=""; RED=""; GREEN=""; YELLOW=""; RESET=""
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
  --closing-time HH:MM   Closing time (default: 00:00, midnight). The workshop stays open, but
                         the mentors still in get a notification, and hours of people who never
                         sign out stop there
  --language CODE        Interface language: auto (follow each browser), en, or zh-Hant
                         (Traditional Chinese; zh-TW and zh-HK are accepted too)
  --admin-user NAME      Username of the first admin account (default: admin)
  --admin-password PW    Its password (default: ask, or generate one with --yes). Only used to
                         create the first account; later, change passwords in the admin panel
  --public-url URL       The https:// address of your Cloudflare Tunnel (see README). Also makes
                         kiosks need pairing (FC_KIOSK_ACCESS=paired). "off" clears it
  --host ADDR            Address the server listens on (default: $HOST)
  --port N               Port (default: $PORT)

Extras
  --https                Create a self-signed certificate, so tablets and other PCs on the
                         network can use their camera (browsers require HTTPS for that)
  --demo                 Add a demo team (13 people, three weeks of workshop visits; only into
                         an empty database)
  --restore FILE         Restore a backup (System → Backup and restore → Download backup, or
                         data/backups): everyone, their face photos, the log, points, accounts.
                         Replaces what the database holds; that is saved as a backup first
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
    --public-url) need_value "$@"; PUBLIC_URL="$2"; shift 2 ;;
    --host) need_value "$@"; HOST="$2"; shift 2 ;;
    --port) need_value "$@"; PORT="$2"; shift 2 ;;
    --https) WANT_HTTPS=1; shift ;;
    --demo) WANT_DEMO=1; shift ;;
    --restore) need_value "$@"; RESTORE_FILE="$2"; shift 2 ;;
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
if [[ -n "$RESTORE_FILE" ]]; then
  (( WANT_DEMO )) && die "Use either --restore or --demo, not both."
  [[ -f "$RESTORE_FILE" && -r "$RESTORE_FILE" ]] || die "--restore: cannot read $RESTORE_FILE."
  # Absolute: the install changes to the project folder.
  RESTORE_FILE="$(cd "$(dirname "$RESTORE_FILE")" && pwd)/$(basename "$RESTORE_FILE")"
fi

# Can we ask questions? (Not when piped from curl without a terminal, or with --yes.)
INTERACTIVE=0
if (( ! ASSUME_YES )) && [[ -r /dev/tty ]] && { : < /dev/tty; } 2>/dev/null; then INTERACTIVE=1; fi
ask() { # ask "Question" default → echoes the answer
  local answer=""
  if (( INTERACTIVE )); then read -r -p "    $1 [$2]: " answer < /dev/tty || true; fi
  printf '%s' "${answer:-$2}"
}

OS="$(uname -s)"
case "$OS" in
  MINGW*|MSYS*|CYGWIN*) die "This installer is for Linux and macOS. On Windows, run in PowerShell: powershell -ExecutionPolicy Bypass -File .\install.ps1" ;;
esac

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

# ------------------------------------------------------------------ backup
# Running the installer again (to update) never loses data: what the database holds is saved
# first, faces included. Restore it with --restore, or on the System page.
if [[ -f .env ]]; then
  step "Backing up the existing data"
  "$VPY" -m app.backup save --label before-install --if-data | sed 's/^/    /' \
    || die "The existing data could not be backed up (see above), so nothing was changed."
fi

# ------------------------------------------------------------- shared steps
# Settings, the self-check, the certificate and the summary are in scripts/install_helper.py,
# which install.ps1 runs on Windows too. Values go in through the environment, unquoted.
configure_args=()
(( INTERACTIVE )) || configure_args+=(--no-input)
STEP=$((STEP + 1))
FC_INSTALL_LOCATION="$LOCATION" FC_INSTALL_LOCATION_ZH="$LOCATION_ZH" \
FC_INSTALL_CLOSING_TIME="$CLOSING_TIME" FC_INSTALL_LANGUAGE="$LANGUAGE_CHOICE" \
FC_INSTALL_ADMIN_USER="$ADMIN_USER" FC_INSTALL_ADMIN_PASSWORD="$ADMIN_PASSWORD" \
FC_INSTALL_PUBLIC_URL="$PUBLIC_URL" \
  "$VPY" scripts/install_helper.py configure --step "$STEP" ${configure_args[@]+"${configure_args[@]}"} || exit 1
unset ADMIN_PASSWORD

if [[ -n "$RESTORE_FILE" ]]; then
  step "Restoring the backup"
  "$VPY" -m app.backup restore --yes "$RESTORE_FILE" | sed 's/^/    /' \
    || die "The backup was not restored (see above). Nothing in the database was changed."
  if (( ! WANT_SERVICE )) && command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet "$SERVICE_NAME" 2>/dev/null; then
    warn "The $SERVICE_NAME service is running. Restart it to load the restored data: sudo systemctl restart $SERVICE_NAME"
  fi
fi

# After a restore, this also checks that the server starts with the restored data.
STEP=$((STEP + 1))
"$VPY" scripts/install_helper.py self-check --step "$STEP" || exit 1

if (( WANT_HTTPS )); then
  STEP=$((STEP + 1))
  "$VPY" scripts/install_helper.py cert --step "$STEP" || exit 1
fi
TLS_ARGS=()
if [[ -f data/tls/cert.pem && -f data/tls/key.pem ]]; then
  TLS_ARGS=(--ssl-keyfile data/tls/key.pem --ssl-certfile data/tls/cert.pem)
fi

if (( WANT_DEMO )); then
  step "Adding demo data"
  "$VPY" scripts/seed_demo.py | sed 's/^/    /' || warn "Demo data was not added (the database already has people)."
fi

# Relative paths: the server always runs from the project folder (.env uses relative paths too).
# scripts/serve.py runs uvicorn and installs updates between runs (scripts/update.py).
RUN_CMD=(.venv/bin/python scripts/serve.py app.main:create_app --factory --host "$HOST" --port "$PORT" --proxy-headers ${TLS_ARGS[@]+"${TLS_ARGS[@]}"})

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
  for arg in "$VENV/bin/python" "${RUN_CMD[@]:1}"; do  # systemd needs an absolute program path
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
  # restart, not just start: a service already running loads the new code and data.
  { $SUDO systemctl enable "$SERVICE_NAME" && $SUDO systemctl restart "$SERVICE_NAME"; } >/dev/null 2>&1 \
    || die "systemd could not start the service. See: sudo journalctl -u $SERVICE_NAME"
  ok "Running as $RUN_AS; starts on boot. Logs: sudo journalctl -u $SERVICE_NAME -f"
  "$VPY" scripts/install_helper.py wait --host "$HOST" --port "$PORT" --seconds 30 \
    || warn "The service started but does not answer yet. See: sudo journalctl -u $SERVICE_NAME"
fi

# ------------------------------------------------------------------ summary
summary_args=(--host "$HOST" --port "$PORT")
(( WANT_SERVICE )) && summary_args+=(--service)
(( WANT_START )) && summary_args+=(--start)
[[ -n "$RESTORE_FILE" ]] && summary_args+=(--restored)
STEP=$((STEP + 1))
"$VPY" scripts/install_helper.py summary --step "$STEP" "${summary_args[@]}"

if (( WANT_START )); then
  printf '\n    Starting the server. Stop it with Ctrl+C.\n\n'
  exec "${RUN_CMD[@]}"
fi
