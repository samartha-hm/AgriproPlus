#!/usr/bin/env bash
set -euo pipefail

# AgriproPlus (AgriAI) Raspberry Pi 3B+ / Pi 5 Setup Script
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
echo "Installing AgriproPlus Main Station in: $PROJECT_DIR"

sudo apt-get update
sudo apt-get install -y \
  python3-venv python3-pip python3-opencv python3-numpy python3-pil \
  python3-serial python3-gpiozero python3-spidev espeak-ng
sudo apt-get install -y python3-lgpio python3-rpi-lgpio || sudo apt-get install -y python3-rpi.gpio || true

# Enable SPI hardware interface (non-root WS2812B LED strip on GPIO 10 MOSI)
if command -v raspi-config >/dev/null 2>&1; then
  sudo raspi-config nonint do_spi 0 2>/dev/null || true
fi

# Grant hardware access for GPIO, SPI, UART/GSM, Camera, and Audio
sudo usermod -aG gpio,spi,dialout,video,audio "$USER" 2>/dev/null || true

# Install Chromium (package name varies across Bullseye / Bookworm / Trixie)
if ! command -v chromium-browser >/dev/null 2>&1 && ! command -v chromium >/dev/null 2>&1; then
  sudo apt-get install -y chromium || sudo apt-get install -y chromium-browser
fi

cd "$PROJECT_DIR"
# Use --system-site-packages so apt's fast prebuilt OpenCV/NumPy/Pillow/lgpio work on 1GB RPi 3B+
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install --upgrade pip
pip install "fastapi>=0.115.0" "uvicorn[standard]>=0.30.0" "pydantic>=2.7.0" \
  "pyserial>=3.5" "httpx>=0.27.0" "python-multipart>=0.0.9" "pytest>=8.0.0"

# Create systemd service so Main Station starts automatically on boot
SERVICE_FILE="/etc/systemd/system/agriproplus.service"
sudo tee "$SERVICE_FILE" > /dev/null <<EOF
[Unit]
Description=AgriproPlus AgriAI Main Station
After=network.target

[Service]
User=$USER
SupplementaryGroups=gpio spi dialout video audio
WorkingDirectory=$PROJECT_DIR
Environment=PYTHONUNBUFFERED=1
Environment=AGRI_HARDWARE_MODE=auto
ExecStart=$PROJECT_DIR/.venv/bin/python -m agri_out.main
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable agriproplus.service
sudo systemctl restart agriproplus.service

# Auto-launch Touchscreen Dashboard on desktop login
mkdir -p "$HOME/.config/autostart"
cat > "$HOME/.config/autostart/agriproplus-kiosk.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=AgriproPlus Kiosk
Exec=$PROJECT_DIR/scripts/start_kiosk.sh http://localhost:8000
X-GNOME-Autostart-enabled=true
EOF

echo "AgriproPlus service installed and running on port 8000."
echo "Touchscreen Kiosk autostart configured."
echo "Run ./scripts/start_kiosk.sh to open the Touchscreen Dashboard immediately."
