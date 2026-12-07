#!/usr/bin/env bash
set -euo pipefail

# Touchscreen Kiosk Launcher tuned for Raspberry Pi 3B+ (1GB RAM)
URL="${1:-http://localhost:8000}"

# Disable screen blanking if running X11
xset s off 2>/dev/null || true
xset -dpms 2>/dev/null || true
xset s noblank 2>/dev/null || true

BROWSER_BIN="$(command -v chromium-browser || command -v chromium)"

exec "$BROWSER_BIN" \
  --kiosk \
  --noerrdialogs \
  --disable-infobars \
  --disable-session-crashed-bubble \
  --touch-events=enabled \
  --ozone-platform-hint=auto \
  --disable-features=TranslateUI \
  --disk-cache-size=33554432 \
  "$URL"
