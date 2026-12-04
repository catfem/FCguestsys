#!/usr/bin/env bash
# Tests the app's QR code reader and encoder (android/src/.../qr) on a desktop JVM, against the
# admin panel's encoder: the reader reads its codes in made-up photos, and the app draws the same
# codes it draws. Needs a JDK 17+ and Node.js 18+.
#
#   ./android/test/qr_test.sh
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT

javac --release 11 -encoding UTF-8 -Xlint:all -Werror -d "$OUT" \
  "$HERE"/../src/org/frc8806/workshop/qr/*.java "$HERE/QrReaderTest.java"
node "$HERE/qr_fixtures.mjs" | java -cp "$OUT" org.frc8806.workshop.qr.QrReaderTest
