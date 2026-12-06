#!/usr/bin/env bash
# Builds the iOS app (macOS, Xcode 26 or newer, XcodeGen: brew install xcodegen).
#
#   ios/build.sh             an unsigned IPA: ios/build/8806-workshop.ipa (sign it to install it,
#                            see ios/README.md)
#   ios/build.sh simulator   the app for the iOS Simulator: ios/build/simulator/Workshop.app
#   ios/build.sh testflight  the TestFlight copy (no GitHub updates, no other app stores named;
#                            see ios/TESTFLIGHT.md). Without TEAM_ID it is built unsigned and only
#                            checked, as CI does. With TEAM_ID=<your 10-character team ID> it is
#                            archived and signed with that team (Xcode must be signed in to its
#                            Apple Account) into ios/build/testflight/Workshop.ipa, for Transporter;
#                            UPLOAD=1 also uploads it to App Store Connect.
#
# VERSION_NAME (default ios/VERSION) and VERSION_CODE (default 1; for testflight, the date and
# time, which App Store Connect needs to grow with every upload) set the version.
# The GitHub copy offers the ios-v* releases of UPDATE_REPO (owner/name, default
# catfem/FCguestsys; CI sets this repository) as updates. UPDATE_REPO= (empty) builds an app that
# does not look for them.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
target="${1:-device}"
version="${VERSION_NAME:-$(cat VERSION)}"
code="${VERSION_CODE:-}"
repo="${UPDATE_REPO-catfem/FCguestsys}"
if [[ -n "$repo" && ! "$repo" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]; then
  echo "UPDATE_REPO must be owner/name, like catfem/FCguestsys" >&2
  exit 1
fi

python3 strings.py
xcodegen generate --quiet --spec project.yml

# What App Review and App Store Connect need in every copy.
check_app() { # check_app APP
  if [[ ! -f "$1/PrivacyInfo.xcprivacy" ]]; then
    echo "$1 has no PrivacyInfo.xcprivacy: App Store Connect refuses such an upload" >&2
    exit 1
  fi
  plutil -lint "$1/PrivacyInfo.xcprivacy" > /dev/null
  if plutil -extract LSApplicationQueriesSchemes raw "$1/Info.plist" > /dev/null 2>&1; then
    echo "$1 asks iOS about other apps (LSApplicationQueriesSchemes); it should not" >&2
    exit 1
  fi
}

# And in the TestFlight copy: it says it comes from TestFlight and looks for no GitHub updates.
check_testflight() { # check_testflight APP
  check_app "$1"
  local distribution update
  distribution="$(plutil -extract Distribution raw "$1/Info.plist" 2> /dev/null || true)"
  update="$(plutil -extract UpdateRepo raw "$1/Info.plist" 2> /dev/null || true)"
  if [[ "$distribution" != "testflight" || -n "$update" ]]; then
    echo "$1 is not a TestFlight copy (Distribution=$distribution, UpdateRepo=$update)" >&2
    exit 1
  fi
}

if [[ "$target" == "testflight" ]]; then
  code="${code:-$(date -u +%y%m%d%H%M)}"
  build=(
    -project Workshop.xcodeproj -scheme "Workshop TestFlight" -configuration TestFlight
    -derivedDataPath build/derived -destination 'generic/platform=iOS'
    MARKETING_VERSION="$version" CURRENT_PROJECT_VERSION="$code"
  )
  if [[ -z "${TEAM_ID:-}" ]]; then
    xcodebuild "${build[@]}" CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY="" build -quiet
    check_testflight build/derived/Build/Products/TestFlight-iphoneos/Workshop.app
    echo "The TestFlight copy builds and has what App Review needs (unsigned, version $version ($code))."
    echo "To upload it: TEAM_ID=<your team ID> ios/build.sh testflight (see ios/TESTFLIGHT.md)."
    exit 0
  fi
  if [[ ! "$TEAM_ID" =~ ^[A-Z0-9]{10}$ ]]; then
    echo "TEAM_ID is the 10-character team ID from developer.apple.com -> Account -> Membership" >&2
    exit 1
  fi
  rm -rf build/Workshop.xcarchive build/testflight
  xcodebuild "${build[@]}" -archivePath build/Workshop.xcarchive DEVELOPMENT_TEAM="$TEAM_ID" \
    CODE_SIGN_STYLE=Automatic -allowProvisioningUpdates archive -quiet
  check_testflight build/Workshop.xcarchive/Products/Applications/Workshop.app
  destination="export"
  [[ "${UPLOAD:-}" == "1" ]] && destination="upload"
  cat > build/ExportOptions.plist << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>method</key><string>app-store-connect</string>
	<key>destination</key><string>$destination</string>
	<key>teamID</key><string>$TEAM_ID</string>
	<key>signingStyle</key><string>automatic</string>
	<key>uploadSymbols</key><true/>
	<key>manageAppVersionAndBuildNumber</key><false/>
</dict>
</plist>
EOF
  xcodebuild -exportArchive -archivePath build/Workshop.xcarchive -exportPath build/testflight \
    -exportOptionsPlist build/ExportOptions.plist -allowProvisioningUpdates
  if [[ "$destination" == "upload" ]]; then
    echo "Uploaded version $version ($code) to App Store Connect. It appears under TestFlight once processed."
  else
    echo "Built $here/build/testflight/Workshop.ipa (version $version ($code)). Upload it with Transporter,"
    echo "or run this again with UPLOAD=1."
  fi
  exit 0
fi

code="${code:-1}"
common=(
  -project Workshop.xcodeproj -scheme Workshop -derivedDataPath build/derived
  MARKETING_VERSION="$version" CURRENT_PROJECT_VERSION="$code" UPDATE_REPO="$repo"
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY=""
)

if [[ "$target" == "simulator" ]]; then
  xcodebuild "${common[@]}" -configuration Debug -destination 'generic/platform=iOS Simulator' build -quiet
  rm -rf build/simulator && mkdir -p build/simulator
  cp -R build/derived/Build/Products/Debug-iphonesimulator/Workshop.app build/simulator/
  check_app build/simulator/Workshop.app
  echo "Built $here/build/simulator/Workshop.app"
  exit 0
fi

xcodebuild "${common[@]}" -configuration Release -destination 'generic/platform=iOS' build -quiet
rm -rf build/Payload build/8806-workshop.ipa
mkdir -p build/Payload
cp -R build/derived/Build/Products/Release-iphoneos/Workshop.app build/Payload/
check_app build/Payload/Workshop.app
(cd build && zip -qry 8806-workshop.ipa Payload)
echo "Built $here/build/8806-workshop.ipa ($(du -h build/8806-workshop.ipa | cut -f1), version $version ($code), unsigned)"
