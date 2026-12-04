#!/usr/bin/env bash
# Builds the Team 8806 workshop app (APK) with the Android SDK command-line tools: no Gradle,
# no libraries. Needs JDK 17+ and the SDK packages "platforms;android-35" and
# "build-tools;35.0.0" (Android Studio's SDK Manager, or sdkmanager).
#
#   ANDROID_HOME=~/Android/Sdk ./android/build.sh
#
# Output: android/build/8806-workshop.apk, signed with android/keystore.jks. The key is made on
# the first run; keep it, because an update installs over the app only when it is signed with
# the same key.
#
# The app updates itself from the GitHub releases of UPDATE_REPO (owner/name, default
# catfem/FCguestsys; CI sets this repository). UPDATE_REPO= (empty) builds an app that does not.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}}"
PLATFORM="${ANDROID_PLATFORM:-$SDK/platforms/android-35}"
TOOLS="${ANDROID_BUILD_TOOLS:-$SDK/build-tools/35.0.0}"
# android/VERSION is major.minor; CI adds its run number as the patch (see ci_release.sh).
VERSION_NAME="${VERSION_NAME:-$(tr -d ' \t\r\n' < "$HERE/VERSION").0}"
VERSION_CODE="${VERSION_CODE:-2}"
UPDATE_REPO="${UPDATE_REPO-catfem/FCguestsys}"
KEYSTORE="${KEYSTORE:-$HERE/keystore.jks}"
PASS_FILE="${KEYSTORE_PASS_FILE:-$KEYSTORE.pass}"
OUT="$HERE/build"

die() { echo "build.sh: $*" >&2; exit 1; }
[[ -f "$PLATFORM/android.jar" ]] || die "no android.jar in $PLATFORM (install platforms;android-35, or set ANDROID_PLATFORM)"
[[ -x "$TOOLS/aapt2" && -x "$TOOLS/d8" ]] || die "no build tools in $TOOLS (install build-tools;35.0.0, or set ANDROID_BUILD_TOOLS)"
command -v javac >/dev/null || die "javac not found (install a JDK 17 or newer)"
[[ -z "$UPDATE_REPO" || "$UPDATE_REPO" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || die "UPDATE_REPO must be owner/name, like catfem/FCguestsys"

rm -rf "$OUT"
mkdir -p "$OUT/gen" "$OUT/classes" "$OUT/dex"

echo "1/5 resources"
"$TOOLS/aapt2" compile --dir "$HERE/res" -o "$OUT/res.zip"
"$TOOLS/aapt2" link -o "$OUT/base.apk" -I "$PLATFORM/android.jar" \
  --manifest "$HERE/AndroidManifest.xml" --java "$OUT/gen" \
  --min-sdk-version 26 --target-sdk-version 35 \
  --version-code "$VERSION_CODE" --version-name "$VERSION_NAME" \
  "$OUT/res.zip"

echo "2/5 compile"
cat > "$OUT/gen/org/frc8806/workshop/BuildConfig.java" <<JAVA
package org.frc8806.workshop;

/** Written by build.sh. */
public final class BuildConfig {
    /** The GitHub repository whose releases update the app (owner/name); empty: no updates. */
    public static final String UPDATE_REPO = "$UPDATE_REPO";

    private BuildConfig() {}
}
JAVA
mapfile -t sources < <(find "$HERE/src" "$OUT/gen" -name '*.java' | sort)
javac --release 11 -encoding UTF-8 -Xlint:all,-options,-deprecation -Werror \
  -classpath "$PLATFORM/android.jar" -d "$OUT/classes" "${sources[@]}"

echo "3/5 dex"
mapfile -t classes < <(find "$OUT/classes" -name '*.class' | sort)
"$TOOLS/d8" --release --min-api 26 --lib "$PLATFORM/android.jar" --output "$OUT/dex" "${classes[@]}"

echo "4/5 package"
cp "$OUT/base.apk" "$OUT/unsigned.apk"
(cd "$OUT/dex" && zip -q -X "$OUT/unsigned.apk" classes.dex)
"$TOOLS/zipalign" -f -p 4 "$OUT/unsigned.apk" "$OUT/aligned.apk"

echo "5/5 sign"
if [[ ! -f "$KEYSTORE" ]]; then
  echo "    making a signing key: $KEYSTORE (keep it, and $PASS_FILE, out of git)"
  pass="$(head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 24)"
  keytool -genkeypair -keystore "$KEYSTORE" -storepass "$pass" -keypass "$pass" \
    -alias workshop -keyalg RSA -keysize 3072 -validity 10000 \
    -dname "CN=Team 8806 Workshop, O=FRC Team 8806, C=TW" >/dev/null 2>&1
  printf '%s\n' "$pass" > "$PASS_FILE"
  chmod 600 "$KEYSTORE" "$PASS_FILE"
fi
"$TOOLS/apksigner" sign --ks "$KEYSTORE" --ks-pass "file:$PASS_FILE" --ks-key-alias "${KEY_ALIAS:-workshop}" \
  --out "$OUT/8806-workshop.apk" "$OUT/aligned.apk"
"$TOOLS/apksigner" verify "$OUT/8806-workshop.apk"
echo "Built $OUT/8806-workshop.apk ($(du -k "$OUT/8806-workshop.apk" | cut -f1) KB)"
