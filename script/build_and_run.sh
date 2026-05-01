#!/usr/bin/env bash
set -euo pipefail

MODE="${1:-run}"
APP_NAME="FoldForge"
BUNDLE_ID="com.foldforge.app"
MIN_SYSTEM_VERSION="14.0"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SWIFT_PACKAGE_DIR="$ROOT_DIR/gui/macos"
DIST_DIR="$ROOT_DIR/dist"
DEV_RUNTIME_DIR="${FOLDFORGE_DEV_RUNTIME:-$HOME/Library/Caches/FoldForge/dev-runtime}"
APP_BUNDLE="$DIST_DIR/$APP_NAME.app"
APP_CONTENTS="$APP_BUNDLE/Contents"
APP_MACOS="$APP_CONTENTS/MacOS"
APP_RESOURCES="$APP_CONTENTS/Resources"
APP_BINARY="$APP_MACOS/$APP_NAME"
INFO_PLIST="$APP_CONTENTS/Info.plist"

pkill -x "$APP_NAME" >/dev/null 2>&1 || true

prepare_cli_runtime() {
  command -v uv >/dev/null 2>&1 || {
    echo "uv is required to prepare the FoldForge CLI runtime" >&2
    exit 127
  }

  mkdir -p "$DEV_RUNTIME_DIR"
  rsync -a --delete "$ROOT_DIR/src/" "$DEV_RUNTIME_DIR/src/"
  cp "$ROOT_DIR/pyproject.toml" "$ROOT_DIR/uv.lock" "$ROOT_DIR/README.md" "$DEV_RUNTIME_DIR/"
  if [[ -f "$ROOT_DIR/.python-version" ]]; then
    cp "$ROOT_DIR/.python-version" "$DEV_RUNTIME_DIR/"
  fi

  if [[ -f "$ROOT_DIR/.env" ]]; then
    awk -F= '
      /^[[:space:]]*#/ || /^[[:space:]]*$/ { next }
      {
        key = $1
        gsub(/^[[:space:]]+|[[:space:]]+$/, "", key)
        if (key == "NCBI_EMAIL" || key == "NCBI_TOOL") {
          print $0
        }
      }
    ' "$ROOT_DIR/.env" >"$DEV_RUNTIME_DIR/.env.tmp"
    if [[ -s "$DEV_RUNTIME_DIR/.env.tmp" ]]; then
      mv "$DEV_RUNTIME_DIR/.env.tmp" "$DEV_RUNTIME_DIR/.env"
      chmod 600 "$DEV_RUNTIME_DIR/.env"
    else
      rm -f "$DEV_RUNTIME_DIR/.env.tmp" "$DEV_RUNTIME_DIR/.env"
    fi
  else
    rm -f "$DEV_RUNTIME_DIR/.env"
  fi

  uv sync --project "$DEV_RUNTIME_DIR" --frozen --no-dev --no-editable
}

prepare_cli_runtime
swift build --package-path "$SWIFT_PACKAGE_DIR"
BUILD_BINARY="$(swift build --package-path "$SWIFT_PACKAGE_DIR" --show-bin-path)/$APP_NAME"

rm -rf "$APP_BUNDLE"
mkdir -p "$APP_MACOS" "$APP_RESOURCES"
cp "$BUILD_BINARY" "$APP_BINARY"
chmod +x "$APP_BINARY"
printf '%s\n' "$DEV_RUNTIME_DIR" >"$APP_RESOURCES/repo-root.txt"

cat >"$INFO_PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleExecutable</key>
  <string>$APP_NAME</string>
  <key>CFBundleIdentifier</key>
  <string>$BUNDLE_ID</string>
  <key>CFBundleName</key>
  <string>$APP_NAME</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>LSMinimumSystemVersion</key>
  <string>$MIN_SYSTEM_VERSION</string>
  <key>NSPrincipalClass</key>
  <string>NSApplication</string>
</dict>
</plist>
PLIST

open_app() {
  /usr/bin/open -n "$APP_BUNDLE"
}

case "$MODE" in
  run|--run)
    open_app
    ;;
  debug|--debug)
    lldb -- "$APP_BINARY"
    ;;
  logs|--logs)
    open_app
    /usr/bin/log stream --info --style compact --predicate "process == \"$APP_NAME\""
    ;;
  telemetry|--telemetry)
    open_app
    /usr/bin/log stream --info --style compact --predicate "subsystem == \"$BUNDLE_ID\""
    ;;
  verify|--verify)
    open_app
    sleep 2
    pgrep -x "$APP_NAME" >/dev/null
    ;;
  *)
    echo "usage: $0 [run|--debug|--logs|--telemetry|--verify]" >&2
    exit 2
    ;;
esac
