#!/usr/bin/env bash
# Screenshots of the iOS app against a real server with the demo team, in English and Chinese.
# Used by .github/workflows/ios.yml on macOS; runs on a Mac with Xcode, XcodeGen and the
# project's Python environment too. Writes ios/build/screenshots/*.png.
#
# It starts the server (port 8765, a throwaway database in ios/build/screenshots-server), links
# the app with QR-code links made by the admin API, as an admin and then as a student, and opens
# each screen with the app's -screen launch argument.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
root="$(dirname "$here")"
out="$here/build/screenshots"
work="$here/build/screenshots-server"
port=8765
server="http://127.0.0.1:$port"
password="screenshots-only-$RANDOM-$RANDOM"
app_id="org.frc8806.workshop"
python="${PYTHON:-python3}"

rm -rf "$out" "$work"
mkdir -p "$out" "$work"

# ------------------------------------------------------------------ server
export FC_DATABASE_URL="sqlite:///$work/db.sqlite"
export FC_ADMIN_USERNAME=admin FC_ADMIN_PASSWORD="$password" FC_SECRET_KEY="screenshots"
export FC_FACE_MODELS="sface:1" FC_LIVENESS_MODELS="off" FC_AUTO_UPDATE=false
export FC_EXPORT_DIR="$work/exports" FC_BACKUP_DIR="$work/backups" FC_UPDATE_DIR="$work/update"
(cd "$root" && "$python" scripts/seed_demo.py --lang en)
(cd "$root" && "$python" -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port "$port" \
  > "$work/server.log" 2>&1) &
server_pid=$!
trap 'kill "$server_pid" 2>/dev/null || true' EXIT
for _ in $(seq 60); do
  curl -sf "$server/api/health" > /dev/null && break
  sleep 1
done
curl -sf "$server/api/health" > /dev/null || { cat "$work/server.log"; exit 1; }

jar="$work/cookies.txt"
curl -sf -c "$jar" -H 'Content-Type: application/json' \
  -d "{\"username\":\"admin\",\"password\":\"$password\"}" "$server/api/auth/login" > /dev/null
api() { curl -sf -b "$jar" -c "$jar" -H 'Content-Type: application/json' "$@"; }
field() { "$python" -c "import json,sys; print(json.load(sys.stdin)$1)"; }

# Something to read in the messages and announcements.
student_id="$(api "$server/api/admin/people?type=user&status=active" | "$python" -c '
import json, sys
people = json.load(sys.stdin)
print(next(p["id"] for p in people if p.get("role") == "student"))')"
api -d '{"body":"Build day on Saturday: bring safety glasses. The CNC is booked from 10:00.","subteams":[]}' \
  "$server/api/admin/announcements" > /dev/null
api -d '{"body":"See you at 7 tonight, the drivetrain parts arrived."}' \
  "$server/api/admin/people/$student_id/messages" > /dev/null

# ------------------------------------------------------------------ simulator
device="$(xcrun simctl list devices available -j | "$python" -c '
import json, sys
devices = json.load(sys.stdin)["devices"]
phones = [d for runtime, items in sorted(devices.items()) if "iOS" in runtime for d in items
          if d["name"].startswith("iPhone") and "Pro" in d["name"] and "Max" not in d["name"]]
print(phones[-1]["udid"])')"
echo "Simulator: $device"
xcrun simctl boot "$device" 2> /dev/null || true
xcrun simctl bootstatus "$device" -b
xcrun simctl status_bar "$device" override --time 9:41 --batteryState charged --batteryLevel 100 \
  --cellularBars 4 --wifiBars 3 || true
xcrun simctl install "$device" "$here/build/simulator/Workshop.app"

shoot() { # shoot NAME LANGUAGE [launch arguments...]
  local name="$1" language="$2"
  shift 2
  local locale="en_US"
  [[ "$language" == "zh-Hant" ]] && locale="zh_TW"
  xcrun simctl terminate "$device" "$app_id" 2> /dev/null || true
  xcrun simctl launch "$device" "$app_id" -AppleLanguages "($language)" -AppleLocale "$locale" \
    -noPrompts YES "$@" > /dev/null
  sleep "${WAIT:-7}"
  xcrun simctl io "$device" screenshot "$out/$language-$name.png" > /dev/null
  echo "  $language-$name"
}

link_code() { # link_code PATH: a fresh one-time QR link from the admin API
  api -X POST "$server$1" | field "['payload']"
}

today="$("$python" -c 'import datetime; print(datetime.date.today().isoformat())')"
admin_screens=(overview presence people "person:$student_id" more messages hours calendar "day:$today" points log
  captures accounts kiosks system announcements)
student_screens=(home calendar hours messages)

for language in en zh-Hant; do
  WAIT=9 shoot setup-linking "$language" -link "$(link_code /api/auth/link-code)"
  for screen in "${admin_screens[@]}"; do
    shoot "${screen//:*/}" "$language" -screen "$screen"
  done
  shoot settings "$language" -screen settings
  WAIT=9 shoot student-linking "$language" -link "$(link_code "/api/admin/people/$student_id/link-code")"
  for screen in "${student_screens[@]}"; do
    shoot "student-$screen" "$language" -screen "$screen"
  done
  # Back to a fresh phone for the next language.
  xcrun simctl uninstall "$device" "$app_id"
  xcrun simctl install "$device" "$here/build/simulator/Workshop.app"
  shoot setup "$language"
done

echo "Screenshots in $out"
