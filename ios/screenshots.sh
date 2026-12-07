#!/usr/bin/env bash
# Screenshots of the iOS app against a real server with the demo team, in English and Chinese.
# Used by .github/workflows/ios.yml on macOS; runs on a Mac with Xcode, XcodeGen and the
# project's Python environment too. Writes ios/build/screenshots/*.png.
#
# It starts the server (port 8765, a throwaway database in ios/build/screenshots-server), links
# the app with QR-code links made by the admin API, as an admin and then as a student, and opens
# each screen with the app's -screen launch argument.
#
# It also checks what it can without looking at the pictures, and fails when one goes wrong: the
# app still runs after each screen (no crash; crash reports are copied next to the pictures), both
# QR links were used, every screen's data reached the server, and the server never answered 5xx.
# Each picture is taken once the server has answered what its screen loads (at most 60 s).
# Problems are printed as GitHub annotations. When a screen does not load, it says what the server
# answered during that launch and saves the app's own log (NAME.log next to the pictures); after any
# problem, it prints the server's log split by launch, so the job log shows what each screen asked.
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
touch "$work/started" # crash reports older than this are from earlier runs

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

problems=()
problem() {
  problems+=("$1")
  echo "::error::$1"
}

log="$work/server.log"
lines() { wc -l < "$log" | tr -d ' '; }
since() { # since LINE: what the server answered after line LINE, one "GET /path 200" a line
  tail -n "+$(($1 + 1))" "$log" | sed -nE 's/.*"([A-Z]+ [^ ]+) HTTP\/[0-9.]+" ([0-9]{3}).*/\1 \2/p'
}
answered() { # answered FROM REQUEST: the server answered GET REQUEST (a regex) with 200 after line FROM
  tail -n "+$(($1 + 1))" "$log" | grep -qE "\"GET $2 HTTP/[0-9.]+\" 200"
}
quiet() { # wait until the server has answered nothing new for 2 s (photos, the rest of a page), at most 15 s
  local last now same=0
  last="$(lines)"
  for _ in $(seq 30); do
    sleep 0.5
    now="$(lines)"
    if [[ "$now" != "$last" ]]; then
      last="$now" same=0
    elif ((++same >= 4)); then
      return 0
    fi
  done
  return 0
}

launch_names=() launch_starts=() launch_ends=() # each launch and its lines of the server's log

app_log() { # app_log NAME SINCE: the app's own log since SINCE (the Mac's clock) into $out/NAME.log
  xcrun simctl spawn "$device" log show --start "$2" --style compact \
    --predicate 'process == "Workshop"' > "$out/$1.log" 2>&1 || true
  echo "::group::The app's log on $1 (last 40 lines; all of it in $1.log with the pictures)"
  tail -n 40 "$out/$1.log"
  echo "::endgroup::"
}

# A fixed wait is not enough: on a busy CI Mac the app sometimes takes far longer to start, and a
# picture taken (and the app stopped) before its data came shows a half-loaded screen.
shoot() { # shoot NAME LANGUAGE [launch arguments...]; with LOADS=<request regex>, waits for its answer
  local name="$1" language="$2" pid start started_at seen waited=0
  shift 2
  local locale="en_US"
  [[ "$language" == "zh-Hant" ]] && locale="zh_TW"
  xcrun simctl terminate "$device" "$app_id" 2> /dev/null || true
  start="$(lines)"
  started_at="$(date '+%Y-%m-%d %H:%M:%S')"
  launch_names+=("$language-$name")
  launch_starts+=("$start")
  # "org.frc8806.workshop: 12345": a simulator app is a process on the Mac itself.
  pid="$(xcrun simctl launch "$device" "$app_id" -AppleLanguages "($language)" -AppleLocale "$locale" \
    -noPrompts YES "$@" | awk '{print $NF}')"
  if [[ -n "${LOADS:-}" ]]; then
    until answered "$start" "$LOADS"; do
      if ((waited >= 120)); then
        # What the app did ask for: nothing at all, 401s (signed out), or other screens' requests.
        seen="$(since "$start" | awk 'NR <= 8 { printf "%s%s", (NR > 1 ? ", " : ""), $0 } END { if (NR > 8) printf ", and %d more", NR - 8 }')"
        problem "iOS screenshots: $language-$name did not load (no answer to GET $LOADS within 60 s; the server answered: ${seen:-nothing})"
        app_log "$language-$name" "$started_at"
        break
      fi
      sleep 0.5
      waited=$((waited + 1))
    done
    quiet
    sleep 1 # time to draw it
  else
    sleep 7 # screens that load nothing from the server
  fi
  xcrun simctl io "$device" screenshot "$out/$language-$name.png" > /dev/null
  launch_ends+=("$(lines)")
  if kill -0 "$pid" 2> /dev/null; then
    echo "  $language-$name"
  else
    problem "iOS screenshots: the app was not running on $language-$name (it crashed or quit)"
  fi
}

link_id="" link=""
link_code() { # link_code PATH: a fresh one-time QR link from the admin API in link, its id in link_id
  local answer
  answer="$(api -X POST "$server$1")"
  link_id="$(field "['id']" <<< "$answer")"
  # The server puts this Mac's network address in the code (a phone cannot reach 127.0.0.1), but
  # it listens on 127.0.0.1 only; the simulator shares the Mac's network, so point it there.
  link="$(field "['payload']" <<< "$answer" | SERVER="$server" "$python" -c '
import os, sys
from urllib.parse import parse_qsl, urlencode, urlsplit
link = urlsplit(sys.stdin.read().strip())
query = [(k, os.environ["SERVER"] if k == "s" else v) for k, v in parse_qsl(link.query)]
print(link._replace(query=urlencode(query)).geturl())')"
}

phones() { # how many phones are linked to the student
  api "$server/api/admin/people/$student_id/phones" | "$python" -c 'import json, sys; print(len(json.load(sys.stdin)))'
}

today="$("$python" -c 'import datetime; print(datetime.date.today().isoformat())')"
# Each screen (-screen argument) and the request only it makes: the picture is taken once the server
# has answered it. A launch of the mentor tabs can load the overview first (stats, people?inside=,
# events?limit=8, system), so the others name a request the overview does not make.
admin_screens=(
  "overview /api/admin/stats" "presence /api/admin/presence" "people /api/admin/people"
  "person:$student_id /api/admin/people/$student_id" "more" "messages /api/admin/messages"
  "hours /api/admin/hours" "calendar /api/admin/calendar(\?month=[^ ]*)?"
  "day:$today /api/admin/calendar/$today" "points /api/admin/points\?period=[^ ]*"
  "log /api/admin/events\?limit=50&[^ ]*" "captures /api/admin/captures" "accounts /api/admin/accounts"
  "kiosks /api/admin/kiosk-devices" "system /api/admin/exports" "announcements /api/admin/announcements"
)
student_screens=(
  "home /api/student/home" "calendar /api/student/calendar(\?month=[^ ]*)?" "hours /api/student/hours"
  "messages /api/student/messages"
)

for language in en zh-Hant; do
  link_code /api/auth/link-code
  LOADS=/api/admin/stats shoot setup-linking "$language" -link "$link" # signed in: the overview
  if [[ "$(api "$server/api/auth/link-code/$link_id" | field "['used']")" != "True" ]]; then
    problem "iOS screenshots ($language): the app did not use the admin's QR link"
  fi
  for entry in "${admin_screens[@]}"; do
    screen="${entry%% *}" request=""
    [[ "$entry" == *" "* ]] && request="${entry#* }"
    LOADS="$request" shoot "${screen//:*/}" "$language" -screen "$screen"
  done
  shoot settings "$language" -screen settings
  before="$(phones)"
  link_code "/api/admin/people/$student_id/link-code"
  # The link ends the admin's sign-in, so the overview still loading behind it may get 401s.
  LOADS=/api/student/home shoot student-linking "$language" -link "$link"
  if [[ "$(phones)" -le "$before" ]]; then
    problem "iOS screenshots ($language): the student's QR link did not link the phone"
  fi
  for entry in "${student_screens[@]}"; do
    screen="${entry%% *}"
    LOADS="${entry#* }" shoot "student-$screen" "$language" -screen "$screen"
  done
  # Back to a fresh phone for the next language.
  xcrun simctl uninstall "$device" "$app_id"
  xcrun simctl install "$device" "$here/build/simulator/Workshop.app"
  shoot setup "$language"
done

echo "Screenshots in $out"

# ------------------------------------------------------------------ checks
# What each screen loads, answered 200 at least once per language.
for path in /api/admin/stats /api/admin/presence /api/admin/people /api/admin/people/ /api/admin/messages \
  /api/admin/hours /api/admin/calendar /api/admin/calendar/ /api/admin/points /api/admin/events \
  /api/admin/captures /api/admin/accounts /api/admin/kiosk-devices /api/admin/system /api/admin/announcements \
  /api/student/home /api/student/calendar /api/student/classes /api/student/hours /api/student/points \
  /api/student/visits /api/student/messages /api/student/announcements /api/student/me; do
  # "/api/admin/people" alone; "/api/admin/people/" with something after it; either with a query.
  if [[ "$path" == */ ]]; then pattern="${path}[^ ?\"]+"; else pattern="$path"; fi
  count="$(grep -cE "\"GET ${pattern}(\?[^ \"]*)? HTTP/[0-9.]+\" 200" "$log" || true)"
  if (( count < 2 )); then
    problem "iOS screenshots: GET $path answered 200 only $count times (expected once per language)"
  fi
done
while IFS= read -r line; do
  problem "iOS screenshots: the server answered ${line#*\" }: ${line#*\"}"
done < <(grep -E 'HTTP/[0-9.]+" 5[0-9][0-9]' "$log" | head -20 || true)
grep -E 'HTTP/[0-9.]+" 4[0-9][0-9]' "$log" | sed 's/^/::warning::iOS screenshots: /' | head -20 || true

# Crash reports of the app, next to the pictures.
for report in "$HOME"/Library/Logs/DiagnosticReports/Workshop*; do
  [[ "$report" -nt "$work/started" ]] || continue
  cp "$report" "$out/"
  "$python" - "$report" <<'PY' || true
import json, sys
text = open(sys.argv[1]).read()
body = json.loads(text[text.index("\n") + 1:]) if text.lstrip().startswith("{") else {}
exception = body.get("exception", {})
thread = next((t for t in body.get("threads", []) if t.get("triggered")), {})
frames = [f.get("symbol", "?") for f in thread.get("frames", [])[:8]]
print(f"::error::iOS crash: {exception.get('type', '?')} {exception.get('signal', '')}: {' < '.join(frames)}")
PY
done

if (( ${#problems[@]} )); then
  # Which requests came during each launch, and which after its picture (the app until the next
  # launch stopped it, and this script's own: QR links, linked phones).
  echo "::group::The server's log, by launch"
  for i in "${!launch_names[@]}"; do
    next="${launch_starts[$((i + 1))]:-$(lines)}"
    echo "--- ${launch_names[$i]}"
    if ((launch_ends[i] > launch_starts[i])); then
      sed -n "$((launch_starts[i] + 1)),${launch_ends[i]}p" "$log"
    else
      echo "(nothing)"
    fi
    if ((next > launch_ends[i])); then
      echo "--- after the picture of ${launch_names[$i]}"
      sed -n "$((launch_ends[i] + 1)),${next}p" "$log"
    fi
  done
  echo "::endgroup::"
  printf '%s\n' "${problems[@]}" >&2
  exit 1
fi
