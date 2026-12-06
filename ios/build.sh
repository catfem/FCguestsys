#!/usr/bin/env bash
# Builds the iOS app (macOS, Xcode 26 or newer, XcodeGen: brew install xcodegen).
#
#   ios/build.sh             an unsigned IPA: ios/build/8806-workshop.ipa (sign it to install it,
#                            see ios/README.md)
#   ios/build.sh simulator   the app for the iOS Simulator: ios/build/simulator/Workshop.app
#
# VERSION_NAME (default ios/VERSION) and VERSION_CODE (default 1) set the version CI publishes.
# The app offers the ios-v* releases of UPDATE_REPO (owner/name, default catfem/FCguestsys; CI sets
# this repository) as updates. UPDATE_REPO= (empty) builds an app that does not look for them.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
target="${1:-device}"
version="${VERSION_NAME:-$(cat VERSION)}"
code="${VERSION_CODE:-1}"
repo="${UPDATE_REPO-catfem/FCguestsys}"
if [[ -n "$repo" && ! "$repo" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]; then
  echo "UPDATE_REPO must be owner/name, like catfem/FCguestsys" >&2
  exit 1
fi

python3 strings.py
xcodegen generate --quiet --spec project.yml

common=(
  -project Workshop.xcodeproj -scheme Workshop -derivedDataPath build/derived
  MARKETING_VERSION="$version" CURRENT_PROJECT_VERSION="$code" UPDATE_REPO="$repo"
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY=""
)

if [[ "$target" == "simulator" ]]; then
  xcodebuild "${common[@]}" -configuration Debug -destination 'generic/platform=iOS Simulator' build -quiet
  rm -rf build/simulator && mkdir -p build/simulator
  cp -R build/derived/Build/Products/Debug-iphonesimulator/Workshop.app build/simulator/
  echo "Built $here/build/simulator/Workshop.app"
  exit 0
fi

xcodebuild "${common[@]}" -configuration Release -destination 'generic/platform=iOS' build -quiet
rm -rf build/Payload build/8806-workshop.ipa
mkdir -p build/Payload
cp -R build/derived/Build/Products/Release-iphoneos/Workshop.app build/Payload/
(cd build && zip -qry 8806-workshop.ipa Payload)
echo "Built $here/build/8806-workshop.ipa ($(du -h build/8806-workshop.ipa | cut -f1), version $version ($code), unsigned)"
