#!/usr/bin/env bash
# Build an unsigned Sherlock.ipa on a Mac with Xcode 16 or newer.
# Usage: ./ios/scripts/make_ipa.sh
# Output: ios/build/Sherlock-unsigned.ipa
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT/ios"

BUILD_DIR="build"
APP_PATH="$BUILD_DIR/Build/Products/Release-iphoneos/Sherlock.app"
IPA_PATH="$BUILD_DIR/Sherlock-unsigned.ipa"

if ! command -v xcodebuild >/dev/null 2>&1; then
  echo "error: xcodebuild not found. Run this on macOS with Xcode 16 or newer." >&2
  exit 1
fi

# Regenerate icons when Pillow is available (the committed icons work as-is otherwise).
python3 "$ROOT/desktop/scripts/make_icons.py" >/dev/null 2>&1 || true

xcodebuild \
  -project Sherlock.xcodeproj \
  -scheme Sherlock \
  -configuration Release \
  -sdk iphoneos \
  -destination 'generic/platform=iOS' \
  -derivedDataPath "$BUILD_DIR" \
  CODE_SIGNING_ALLOWED=NO \
  CODE_SIGNING_REQUIRED=NO \
  CODE_SIGN_IDENTITY="" \
  DEVELOPMENT_TEAM="" \
  build

if [ ! -d "$APP_PATH" ]; then
  echo "error: build finished but $APP_PATH was not found." >&2
  exit 1
fi

rm -rf Payload "$IPA_PATH"
mkdir -p Payload
cp -R "$APP_PATH" Payload/
zip -qry "$IPA_PATH" Payload
rm -rf Payload

echo "Built $IPA_PATH"
ls -lh "$IPA_PATH"
