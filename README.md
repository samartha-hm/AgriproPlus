# AgriproPlus (`AgriAI`) — Smart Agriculture & Farm Management System

Affordable, modular **AI + IoT** smart farming platform engineered for **Raspberry Pi 3B+ / Pi 5** and **ESP32 / ESP8266** field stations.

> **Start here if setting up hardware for the first time:** [Student Plug-and-Play Setup Guide](docs/STUDENT_SETUP_GUIDE.md)

---

## System Architecture
* **Sub Station 1 (`sub1` — Crop: Paddy · `ESP32`):** Real Soil Moisture (`GPIO 34`), Canal 1 Gate `Servo 1` (`GPIO 13`), plus simulated Water Level, pH, and NPK.
* **Sub Station 2 (`sub2` — Crop: Maize · `ESP8266-12E`):** Real Soil Moisture (`A0`), `DHT22` Air Temp & Humidity (`D2 / GPIO 4`), plus simulated NPK.
* **Sub Station 3 (`sub3` — Crop: Tomato · `ESP32-CAM`):** Live `OV2640` Camera snapshots + `/capture`, Soil Moisture (`GPIO 13`), Canal 2 Gate `Servo 2` (`GPIO 14`), plus simulated NPK.
* **Main Station (`main` — `Raspberry Pi 3B+`):**
  * **Zero-Config UDP Auto-Discovery Beacon (`AgriBeacon`):** ESP32 / ESP8266 field nodes automatically discover the Raspberry Pi LAN IP on any 2.4 GHz hotspot/router without reflashing
  * **Touchscreen Dashboard** (`FastAPI` + `WebSocket` + live pixel strip visualizer + CSV lab report export at `/api/export/csv`)
  * **Scalable Multi-LED Water-Flow Simulator (Dry Mode):** Drives `WS2812B` RGB comet strips over SPI (`GPIO 10`, 30–300+ LEDs), `74HC595` shift registers, AND 10-pin/transistor-boosted GPIO chasers along Canal 1, Canal 2, Common Canal, and Irrigation lines **without water**
  * **9-Tank Array & Solar Monitor** (Water, Recycle, N/P/K, Safety LED-simulated Treatment tanks, Solar Voltage / Battery simulation, Heat-Stress Alerts)
  * **AI Crop, Pest, Disease, Mildew & Weed Vision (`opencv_botanical_v2`):** CIE `L*a*b*` + HSV + Laplacian botanical analyzer with 0–100 Health Score, live ESP32-CAM preview, Auto-Scan (10s), and optional `ONNX` model in [models/](models/README.md)
  * **Voice Assistant + `ISD1820` Module** (Hardware GPIO alert clip + English/Hindi/Kannada voice queries)
  * **GSM SMS Alerts** (`SIM800L` / `SIM7600` AT-command engine with cooldown & simulated log)
  * **Agricultural Market Comparator** (Paddy, Maize, Tomato net-return comparison)

---

## Documentation
* [Student Plug-and-Play Setup Guide](docs/STUDENT_SETUP_GUIDE.md)
* [Hardware Wiring & GPIO Pinout (incl. LED Flow Simulator)](docs/wiring_and_pinout.md)
* [Bill of Materials (BOM)](docs/bill_of_materials.md)
* [Serial & Wi-Fi Communication Protocol](docs/protocol_spec.md)
* [AI Vision Models Guide](models/README.md)

---

## Quick Start on PC (Simulation & Bench Testing)
```bash
python -m pip install -r requirements.txt
python -m agri_out.main
```
Open **`http://127.0.0.1:8000`**. To simulate all 3 ESP field stations in a second terminal:
```bash
python -m scripts.simulate_nodes
```

## Quick Start on Raspberry Pi 3B+ (Real Hardware)
```bash
git clone https://github.com/samartha-hm/AgriproPlus.git ~/sms
cd ~/sms
chmod +x scripts/install_pi.sh scripts/start_kiosk.sh
./scripts/install_pi.sh
```
`install_pi.sh` installs prebuilt ARM OpenCV/NumPy/Pillow/`lgpio`, configures `agriproplus.service` (`AGRI_HARDWARE_MODE=auto`) to start on boot, and sets up Chromium Kiosk autostart.

## Automated Tests
```bash
python -m pytest -v
```
