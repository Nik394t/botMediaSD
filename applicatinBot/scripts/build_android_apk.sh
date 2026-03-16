#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_DIR="$ROOT_DIR/mobile_flutter"

if ! command -v flutter >/dev/null 2>&1; then
  echo "flutter not found in PATH"
  echo "Install Flutter first: https://docs.flutter.dev/get-started/install"
  exit 1
fi

cd "$APP_DIR"

if [ ! -d android ]; then
  flutter create .
fi

flutter pub get
flutter build apk --debug

echo "APK ready: $APP_DIR/build/app/outputs/flutter-apk/app-debug.apk"
