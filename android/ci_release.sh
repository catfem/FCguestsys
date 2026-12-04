#!/usr/bin/env bash
# Used by .github/workflows/android.yml to publish the app as GitHub releases.
#
#   ci_release.sh plan      decide the version, and whether this run publishes a release
#   ci_release.sh publish   create the release for this version and attach the APK
#
# A push to main publishes a release when the app (src/, res/, the manifest, build.sh or VERSION)
# changed since the last release. "Run workflow" with "release" ticked publishes from main
# whatever changed. Publishing a release by hand on GitHub gets the APK attached to it.
#
# Versions: android/VERSION holds major.minor ("2.0"); the patch is the workflow's run number, so
# every build has its own version and a larger version code than the one before.
#
# In (environment), as GitHub Actions sets it:
#   GITHUB_EVENT_NAME, GITHUB_REF, GITHUB_REF_NAME, GITHUB_RUN_NUMBER, GITHUB_SHA,
#   GITHUB_REPOSITORY, GITHUB_OUTPUT, GH_TOKEN
#   RELEASE_INPUT   "true" when "Run workflow" was started with "release" ticked
#   VERSION_NAME    (publish) the version the plan chose
#   KEY_SHA256      (publish) the signing certificate's fingerprint, from ci_signing_key.sh
#   APK             (publish) the file to attach, default android/build/8806-workshop.apk
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# What goes into the APK. A change to anything else (docs, CI scripts) is not a new app version.
APP_FILES='^android/(src/|res/|AndroidManifest\.xml$|build\.sh$|VERSION$)'

output() { echo "$1=$2" >> "${GITHUB_OUTPUT:?}"; echo "$1=$2"; }

# The tag of the latest release this workflow made (v1.2.3), or nothing.
last_release() {
  gh api "repos/$GITHUB_REPOSITORY/releases?per_page=100" \
    --jq '[.[] | select(.draft | not) | select(.tag_name | test("^v[0-9]+\\.[0-9]+\\.[0-9]+$"))][0].tag_name // empty'
}

# Prints "yes" when the app changed between the last release and this commit.
app_changed() {
  local last files
  if ! last="$(last_release)"; then
    echo "::warning title=Release::Could not list the releases; publishing to be safe." >&2
    echo yes
    return
  fi
  if [[ -z "$last" ]]; then
    echo "No earlier release." >&2
    echo yes
    return
  fi
  if ! files="$(gh api "repos/$GITHUB_REPOSITORY/compare/$last...$GITHUB_SHA" --jq '(.files // [])[].filename')"; then
    echo "::warning title=Release::Could not compare $last with this commit; publishing to be safe." >&2
    echo yes
    return
  fi
  if grep -Eq "$APP_FILES" <<< "$files"; then
    echo "The app changed since $last." >&2
    echo yes
  else
    echo "The app has not changed since $last." >&2
    echo no
  fi
}

plan() {
  local base run version release=none
  base="$(tr -d ' \t\r\n' < "$HERE/VERSION")"
  [[ "$base" =~ ^[0-9]+\.[0-9]+$ ]] || { echo "::error::android/VERSION must be major.minor, like 2.0 (it is \"$base\")"; exit 1; }
  run="${GITHUB_RUN_NUMBER:?}"
  version="$base.$run"

  case "${GITHUB_EVENT_NAME:?}" in
    release)
      # A release someone published by hand: its tag is the version when it looks like one.
      release=attach
      if [[ "$GITHUB_REF_NAME" =~ ^v?[0-9]+\.[0-9]+(\.[0-9]+)?$ ]]; then version="${GITHUB_REF_NAME#v}"; fi
      ;;
    push)
      if [[ "$GITHUB_REF" == refs/heads/main && "$(app_changed)" == yes ]]; then release=create; fi
      ;;
    workflow_dispatch)
      if [[ "${RELEASE_INPUT:-false}" == true ]]; then
        [[ "$GITHUB_REF" == refs/heads/main ]] || { echo "::error title=Release::Releases are published from main only, not $GITHUB_REF_NAME."; exit 1; }
        release=create
      fi
      ;;
  esac

  output version "$version"
  output code "$((100 + run))"
  output release "$release"
}

publish() {
  local version="${VERSION_NAME:?}" apk="${APK:-android/build/8806-workshop.apk}" tag notes last
  local -a since=()
  [[ -f "$apk" ]] || { echo "::error::No APK at $apk"; exit 1; }
  if [[ "${RELEASE:-create}" == attach ]]; then
    # A release someone published by hand.
    gh release upload "${GITHUB_REF_NAME:?}" "$apk" --clobber
    echo "Attached the APK to release $GITHUB_REF_NAME"
    return
  fi
  tag="v$version"
  if gh release view "$tag" > /dev/null 2>&1; then
    # A re-run of the same workflow run: replace the file.
    gh release upload "$tag" "$apk" --clobber
    echo "Updated the APK on release $tag"
    return
  fi
  last="$(last_release || true)"
  if [[ -n "$last" ]]; then since=(--notes-start-tag "$last"); fi
  notes="Android app for mentors and admins (Android 8.0 or newer). On the phone, download \`8806-workshop.apk\` below and open it; it installs over an earlier release. Version 2.3 and later update themselves from these releases.

Signing certificate SHA-256: \`${KEY_SHA256:-unknown}\`"
  gh release create "$tag" "$apk" --target "${GITHUB_SHA:?}" --title "8806 Workshop $version" \
    --notes "$notes" --generate-notes "${since[@]}" --latest
  echo "Published release $tag"
}

case "${1:-}" in
  plan) plan ;;
  publish) publish ;;
  *) echo "usage: $0 plan|publish" >&2; exit 2 ;;
esac
