#!/usr/bin/env bash
set -euo pipefail

# Touchscreen Kiosk Launcher tuned for Raspberry Pi 3B+ (1GB RAM)
URL="${1:-http://localhost:8000}"

# Wait briefly for FastAPI backend on localhost before opening Chromium
for _ in $(seq 1 25); do
  if python3 -c "import urllib.request; urllib.request.urlopen('${URL}/api/health', timeout=1)" >/dev/null 2>&1; then
    break
  fi
  sleep 0.6
done

# Disable screen blanking if running X11
xset s off 2>/dev/null || true
xset -dpms 2>/dev/null || true
xset s noblank 2>/dev/null || true

BROWSER_BIN="$(command -v chromium-browser || command -v chromium)"

exec "$BROWSER_BIN" \
  --kiosk \
  --noerrdialogs \
  --no-first-run \
  --disable-infobars \
  --disable-sync \
  --disable-extensions \
  --disable-background-networking \
  --disable-session-crashed-bubble \
  --disable-dev-shm-usage \
  --touch-events=enabled \
  --ozone-platform-hint=auto \
  --disable-features=TranslateUI \
  --disk-cache-size=16777216 \
  "$URL"
