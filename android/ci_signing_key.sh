#!/usr/bin/env bash
# Used by .github/workflows/android.yml. Turns the signing secrets into the files build.sh reads,
# after checking that they really are a keystore, its password and a key in it, so a wrong
# secret fails here with an explanation instead of deep inside apksigner.
#
# In (environment):
#   KEYSTORE_BASE64    secret ANDROID_KEYSTORE_BASE64: base64 of the keystore file
#   KEYSTORE_PASSWORD  secret ANDROID_KEYSTORE_PASSWORD: the keystore's password
#   KEY_ALIAS          secret ANDROID_KEY_ALIAS, optional (default: workshop)
#   RELEASE            1 for a release build: a problem stops the build. Otherwise the APK is
#                      signed with a throwaway key and the problem is shown as a warning.
#   OUT_DIR            where to write the keystore (the runner's temp directory)
#   GITHUB_ENV         file the variables for the next steps are appended to
set -euo pipefail

out="${OUT_DIR:?}"
alias_name="${KEY_ALIAS:-workshop}"
keystore="$out/keystore.jks"
pass_file="$out/keystore.jks.pass"

HOW='ANDROID_KEYSTORE_BASE64 must be the base64 of the keystore file itself: Linux "base64 -w0 android/keystore.jks", macOS "base64 -i android/keystore.jks", Windows PowerShell "[Convert]::ToBase64String([IO.File]::ReadAllBytes(\"android\keystore.jks\"))". ANDROID_KEYSTORE_PASSWORD is the contents of android/keystore.jks.pass. See android/README.md.'

problem() {
  rm -f "$keystore" "$pass_file"
  if [[ "${RELEASE:-0}" == 1 ]]; then
    echo "::error title=Android signing key::$1 $HOW"
    exit 1
  fi
  echo "::warning title=Android signing key::$1 This build is signed with a throwaway key; a release would stop here. $HOW"
  exit 0
}

if [[ -z "${KEYSTORE_BASE64:-}" || -z "${KEYSTORE_PASSWORD:-}" ]]; then
  problem "The ANDROID_KEYSTORE_BASE64 and ANDROID_KEYSTORE_PASSWORD secrets are not both set."
fi

mkdir -p "$out"
# Line breaks and Windows line endings pasted into the secret are fine.
if ! printf '%s' "$KEYSTORE_BASE64" | tr -d ' \t\r\n' | base64 -d > "$keystore" 2> /dev/null; then
  problem "ANDROID_KEYSTORE_BASE64 is not valid base64."
fi
password="${KEYSTORE_PASSWORD//$'\r'/}"
password="${password%%$'\n'*}"
printf '%s\n' "$password" > "$pass_file"
chmod 600 "$keystore" "$pass_file"

size="$(wc -c < "$keystore")"
if ((size < 512)); then
  # A keystore holding one key is a few kilobytes. Something this small is usually the base64
  # of the file's name, its path or the password rather than of the file.
  problem "ANDROID_KEYSTORE_BASE64 decodes to only $size bytes, which is not a keystore."
fi
if ! keytool -list -keystore "$keystore" -storepass:file "$pass_file" > /dev/null 2>&1; then
  problem "The keystore from ANDROID_KEYSTORE_BASE64 does not open with ANDROID_KEYSTORE_PASSWORD (wrong password, or not a keystore file)."
fi
if ! keytool -list -keystore "$keystore" -storepass:file "$pass_file" -alias "$alias_name" > /dev/null 2>&1; then
  found="$(keytool -list -keystore "$keystore" -storepass:file "$pass_file" 2> /dev/null |
    awk -F, '/PrivateKeyEntry/ {printf "%s%s", sep, $1; sep = ", "}')"
  problem "The keystore has no key named \"$alias_name\" (it has: ${found:-none}). Set the ANDROID_KEY_ALIAS secret to the right one."
fi

fingerprint="$(keytool -list -v -keystore "$keystore" -storepass:file "$pass_file" -alias "$alias_name" 2> /dev/null |
  awk '/SHA256:/ {print $2; exit}')"
echo "Signing with key \"$alias_name\", certificate SHA-256 $fingerprint"
{
  echo "KEYSTORE=$keystore"
  echo "KEYSTORE_PASS_FILE=$pass_file"
  echo "KEY_ALIAS=$alias_name"
  echo "KEY_SHA256=$fingerprint"
} >> "${GITHUB_ENV:?}"
