# AgriproPlus (`AgriAI`) — Smart Agriculture & Farm Management System

An offline-first, **AI + IoT** smart agriculture control platform built for **Raspberry Pi 3B+ / Pi 5** and three **ESP32 / ESP8266** field stations. Designed for both **real field prototypes** and **waterless exhibition demos** (using scalable LED water-flow chasers and `WS2812B` strips to simulate canal/irrigation flow without spilling a drop of water).

> **Quick Links:**
> * [Hardware Wiring & GPIO Pinout (Full Diagrams + LED Scaling)](docs/wiring_and_pinout.md)
> * [Student Quick Checklist](docs/STUDENT_SETUP_GUIDE.md)
> * [Bill of Materials (BOM)](docs/bill_of_materials.md)
> * [Wi-Fi & USB Serial Protocol Spec](docs/protocol_spec.md)
> * [Optional ONNX Leaf Disease Model Guide](models/README.md)

---

## 1. System Architecture

```mermaid
flowchart LR
  subgraph Field["Wireless Field Sub-Stations (2.4 GHz Wi-Fi)"]
    S1["Sub 1 · Paddy (ESP32)\nGPIO 34 Soil Moisture\nGPIO 13 Servo 1 (Canal 1)\nSim: Water Lvl, pH, NPK"]
    S2["Sub 2 · Maize (ESP8266-12E)\nA0 Soil Moisture\nD2/GPIO 4 DHT22 Temp & RH\nSim: NPK"]
    S3["Sub 3 · Tomato (ESP32-CAM)\nOV2640 Camera + /capture\nGPIO 13 Soil + GPIO 14 Servo 2\nSim: NPK"]
  end

  subgraph Main["Main Station (Raspberry Pi 3B+ · Port 8000)"]
    API["FastAPI Backend + SQLite WAL\nAutomation + Safety Interlocks\nAgriBeacon UDP :9999"]
    UI["7-inch Touchscreen Dashboard\nChromium Kiosk Mode\nLAN Web & Mobile Access"]
    VISION["AI Vision v2 (OpenCV Lab+HSV)\nHealth Score (0-100) + Advisories\nOptional ONNX Classifier"]
    LEDS["Scalable LED Water Flow\n10 Direct GPIOs · 74HC595\nWS2812B SPI Strip (30-300+ LEDs)"]
    VOICE["Voice & Alerts\nISD1820 (GPIO 17/27/22)\nBuzzer + Relays + GSM AT"]
  end

  S1 -- "HTTP Telemetry + UDP Auto-Discovery" --> API
  S2 -- "HTTP Telemetry + UDP Auto-Discovery" --> API
  S3 -- "HTTP Telemetry + JPEG Snapshots" --> API
  API <--> UI
  API --> VISION
  API --> LEDS
  API --> VOICE
```

### Station Hardware & Sensor Map

| Station | ID | Crop | Board | Real Hardware Wired | Software-Simulated Sensors | Actuator |
|---|---|---|---|---|---|---|
| **Main Station** | `main` | Control Hub | **Raspberry Pi 3B+** | 7" HDMI/DSI Screen, Flow LEDs (`10`–`300+`), `ISD1820`, Buzzer, Pump Relays, GSM (`UART`/`USB`) | 9-Tank Array, Solar/Battery, Rain, Light, Air Quality, Common Canal Flow | `irrigation_pump`, `recycle_pump`, `isd1820`, `buzzer`, `flow_leds` |
| **Sub Station 1** | `sub1` | **Paddy** | **ESP32 DevKit** | Capacitive Soil Moisture (`GPIO 34`), Built-in LED (`GPIO 2`) | Water Level, Soil pH, Nitrogen, Phosphorus, Potassium | `servo_1` Canal 1 Gate (`GPIO 13`) |
| **Sub Station 2** | `sub2` | **Maize** | **NodeMCU ESP8266-12E** | Soil Moisture (`A0`), `DHT22` Air Temp & Humidity (`D2 / GPIO 4`) | Nitrogen, Phosphorus, Potassium | *(Monitor only)* |
| **Sub Station 3** | `sub3` | **Tomato** | **AI-Thinker ESP32-CAM** | `OV2640` Camera, Soil Moisture `DO` (`GPIO 13`) | Nitrogen, Phosphorus, Potassium | `servo_2` Canal 2 Gate (`GPIO 14`) |

> **Why Zero-Config Works Out of the Box:** Every time the Raspberry Pi boots, `AgriBeacon` broadcasts **`AGRI_MAIN|8000`** over UDP port **`9999`** on your LAN every 2 seconds. All 3 ESP boards listen automatically (non-blocking) and lock onto the Raspberry Pi's current IP address — **even when your router or mobile hotspot assigns a brand-new IP.**

---

## 2. Step-by-Step Hardware Wiring

> **CRITICAL SAFETY RULES BEFORE POWERING ON:**
> 1. **Common Ground (`GND`):** Connect the `GND` of the Raspberry Pi, external 5 V power supply, LEDs, servos, and GSM module together.
> 2. **Never Power Heavy Loads from Pi GPIO / 3.3 V:** Servos (`SG90`/`MG90S`), `WS2812B` strips (>10 LEDs), relay coils, and the GSM module (`SIM800L`/`SIM7600`) must use an external **5 V DC** power supply (`4 V–5 V, 2 A+` for GSM).
> 3. **Raspberry Pi Adapter:** Always power the Pi 3B+ + HDMI touchscreen from a proper **5 V / 2.5 A+** wall adapter (laptop USB ports cause brownouts and blank screens).
> 4. **ESP32-CAM Rule:** Do **not** insert a microSD card into the ESP32-CAM (`GPIO 13` & `GPIO 14` are used for Soil Moisture and `Servo 2`). Never pull `GPIO 12` HIGH at boot.

### A. Field Nodes (`ESP32`, `ESP8266-12E`, `ESP32-CAM`)

* **Sub Station 1 — Paddy (`ESP32`):**
  * Soil Moisture (`VCC` → `3.3V`, `GND` → `GND`, `AO` → **`GPIO 34`**)
  * Canal 1 `Servo 1` (Signal → **`GPIO 13`**, `VCC` → External `5V`, `GND` → Common `GND`)
* **Sub Station 2 — Maize (`NodeMCU ESP8266-12E`):**
  * Soil Moisture (`VCC` → `3.3V`, `GND` → `GND`, `AO` → **`A0`**)
  * `DHT22` Sensor (`VCC`/`+` → `3.3V`, `GND`/`-` → `GND`, `DATA`/`OUT` → **`D2` (`GPIO 4`)**)
* **Sub Station 3 — Tomato (`AI-Thinker ESP32-CAM`):**
  * Soil Moisture `DO` (`VCC` → `3.3V`, `GND` → `GND`, `DO` → **`GPIO 13`**)
  * Canal 2 `Servo 2` (Signal → **`GPIO 14`**, `VCC` → External `5V`, `GND` → Common `GND`)
  * Camera: Onboard `OV2640` ribbon cable already seated; supply **`5V`** to `5V` pin (or MB programmer dock).

### B. Main Station (`Raspberry Pi 3B+` — BCM GPIO Pinout)

| Peripheral | BCM GPIO | Physical Pin | Notes |
|---|---|---|---|
| **`ISD1820 PLAYE`** (Playback) | `GPIO 17` | Pin `11` | Plays recorded clip on alerts or button press (`VCC` → `3.3V/5V`, `GND` → `GND`) |
| **`ISD1820 PLAYL`** (Hold Play) | `GPIO 27` | Pin `13` | Optional level-triggered playback |
| **`ISD1820 REC`** (Record) | `GPIO 22` | Pin `15` | Records 5–10 s custom farmer alert from UI |
| **Alert Buzzer** | `GPIO 18` | Pin `12` | Active buzzer (+) or transistor stage |
| **Irrigation Pump Relay** | `GPIO 23` | Pin `16` | Tank 1 main pump (`active_low_relay: true` in `config/agri_config.json`) |
| **Recycle Pump Relay** | `GPIO 24` | Pin `18` | Common Canal → Tank 2 pump |
| **GSM (`SIM800L` / `SIM7600`)** | `TX=14, RX=15` | Pins `8, 10` | Enable hardware UART `/dev/ttyS0` @ `9600` (or USB serial) + **dedicated 4–5 V 2 A PSU** |

### C. Dry-Mode LED Water-Flow Simulator (No Water Needed!)

Choose **any** of the 3 supported hardware configurations — **or run the `WS2812B` strip and GPIO LEDs at the same time**:

#### Option 1: Standard 10-LED Direct GPIO Setup (Simplest)
Wire each LED in series with a **`220 Ω – 330 Ω` resistor** (`+` longer leg → GPIO through resistor, `-` shorter leg → `GND`):
* **Canal 1 (3 LEDs):** `GPIO 5` (Pin 29), `GPIO 6` (Pin 31), `GPIO 13` (Pin 33)
* **Canal 2 (3 LEDs):** `GPIO 19` (Pin 35), `GPIO 26` (Pin 37), `GPIO 12` (Pin 32)
* **Common Canal (3 LEDs):** `GPIO 16` (Pin 36), `GPIO 20` (Pin 38), `GPIO 21` (Pin 40)
* **Irrigation Line (1 LED):** `GPIO 25` (Pin 22)

#### Option 2: Addressable `WS2812B` / `NeoPixel` 5V LED Strip (`30` to `300+` LEDs on 1 Wire!)
Recommended if you want a long continuous flowing strip along every canal on the model board:
* **Data (`DIN`):** Raspberry Pi **`GPIO 10` (`SPI0 MOSI`, Physical Pin `19`)** → `330 Ω` resistor → **`DIN`** on the strip *(works without `sudo` over `/dev/spidev0.0` at `3.2 MHz`)*.
* **Power (`+5V`):** Dedicated external **5 V PSU** (`2 A` for 60 LEDs, `4 A+` for 150 LEDs) + optional `1000 µF` capacitor across `+5V`/`GND`.
* **Ground (`GND`):** Strip `GND` ↔ External PSU `GND` ↔ Raspberry Pi `GND` (Pin 6 or 9).
* **Segment Layout (default `60` LEDs):** `0–14` Canal 1 · `15–29` Canal 2 · `30–49` Common Canal · `50–59` Irrigation Line. You can change the total count to **`30`, `60`, `120`, or `150` LEDs** directly in the dashboard dropdown on **Canals & Control**!

#### Option 3: Expand Standard 5 mm LEDs (`30` to `100+` LEDs) OR `74HC595` Shift Registers
* **3-Phase Transistor Boost (`ULN2803` / `2N2222`):** Wire regular LEDs in alternating `A-B-C-A-B-C` order along each canal and drive 5–15 parallel LEDs per GPIO phase via a transistor on a 5 V rail (**zero software changes required**).
* **`74HC595` Shift Registers (`24+` individual LEDs):** Wire `SER → GPIO 7`, `SRCLK → GPIO 8`, `RCLK → GPIO 9` and set `"enabled": true` under `shift_register_74hc595` in [config/agri_config.json](config/agri_config.json).

---

## 3. Step-by-Step Software Setup (Raspberry Pi 3B+)

1. Flash **Raspberry Pi OS with Desktop** (Bookworm or Trixie, 32-bit or 64-bit) onto your microSD card, boot with your HDMI screen connected, and connect the Pi to your **2.4 GHz Wi-Fi hotspot/router** (`ESP32` and `ESP8266` only support **2.4 GHz**, not 5 GHz).
2. Open the **Terminal** on the Raspberry Pi and run:
   ```bash
   git clone https://github.com/samartha-hm/AgriproPlus.git ~/sms
   cd ~/sms
   chmod +x scripts/install_pi.sh scripts/start_kiosk.sh
   ./scripts/install_pi.sh
   ```
3. Reboot so hardware group permissions (`gpio`, `spi`, `dialout`, `video`, `audio`), SPI interface, and the fullscreen Touchscreen Kiosk start cleanly:
   ```bash
   sudo reboot
   ```

### What `install_pi.sh` Configures Automatically
* Installs prebuilt ARM OpenCV (`python3-opencv`), NumPy, Pillow, `python3-serial`, `python3-gpiozero`, `python3-lgpio`, `python3-spidev`, `espeak-ng`, and Chromium.
* Enables SPI (`/dev/spidev0.0`) for `WS2812B` strips via `raspi-config`.
* Creates Python `.venv` (`--system-site-packages`) and installs FastAPI, Uvicorn, Pydantic, HTTPX, PySerial, and Pytest.
* Installs and starts `agriproplus.service` (`systemd`, auto-restarts on boot with `AGRI_HARDWARE_MODE=auto` on port `8000`).
* Configures desktop autostart (`~/.config/autostart/agriproplus-kiosk.desktop`) to open `http://localhost:8000` fullscreen on boot.

### Useful Pi Maintenance Commands
```bash
# Check server status & live logs
sudo systemctl status agriproplus.service
journalctl -u agriproplus.service -f

# Update code from GitHub later
cd ~/sms && git pull && sudo systemctl restart agriproplus.service

# Launch Touchscreen Dashboard manually
~/sms/scripts/start_kiosk.sh http://localhost:8000
```

---

## 4. Flashing the 3 Field Boards (Arduino IDE)

### One-Time Arduino IDE Setup
1. Open **Arduino IDE** → **File → Preferences → Additional Boards Manager URLs**, and add:
   ```text
   https://espressif.github.io/arduino-esp32/package_esp32_index.json
   http://arduino.esp8266.com/stable/package_esp8266com_index.json
   ```
2. Open **Tools → Board → Boards Manager** and install:
   * **`esp32`** by *Espressif Systems*
   * **`esp8266`** by *ESP8266 Community*
3. Open **Tools → Manage Libraries...** and install:
   * **`DHT sensor library`** by *Adafruit* (accept dependencies including `Adafruit Unified Sensor`)

### Wi-Fi Credentials & Uploading Each Board
> The `config.h` files are pre-set with SSID **`CHRIS`** / Password **`password`**. If you connect to a different 2.4 GHz network, edit `WIFI_SSID` and `WIFI_PASSWORD` inside each `config.h` (or update over USB Serial anytime without re-flashing!). You do **not** need to worry if the Raspberry Pi IP changes — `AgriBeacon` UDP auto-discovery updates `serverHost` automatically!

| Station | Sketch to Open | Tools → Board | Notes |
|---|---|---|---|
| **Sub 1 (Paddy)** | [sub1_esp32_paddy.ino](firmware/sub1_esp32_paddy/sub1_esp32_paddy.ino) | **`ESP32 Dev Module`** | Upload speed `115200` / `921600`. Also streams `$AGRI|...|CRC` frames on USB `115200`. |
| **Sub 2 (Maize)** | [sub2_esp8266_maize.ino](firmware/sub2_esp8266_maize/sub2_esp8266_maize.ino) | **`NodeMCU 1.0 (ESP-12E Module)`** | Requires `DHT sensor library`. Disconnect `D4`/`GPIO2` if upload conflicts. |
| **Sub 3 (Tomato)** | [sub3_esp32cam_tomato.ino](firmware/sub3_esp32cam_tomato/sub3_esp32cam_tomato.ino) | **`AI Thinker ESP32-CAM`** | Use `Partition Scheme: Huge APP (3MB No OTA/1MB SPIFFS)`. If flashing via FTDI without an MB dock, jumper `GPIO 0` → `GND` during upload, then remove jumper and press `RST`. |

### Zero-Reflash Serial Configuration (`115200` baud)
Plug any ESP board into your laptop/Pi USB port, open **Serial Monitor** (`115200` baud, *Newline* / *Both NL & CR*), and send:
* `SET_WIFI YourHotspot,YourPassword` — saves new Wi-Fi credentials to flash (`Preferences`/`EEPROM`) and reconnects immediately.
* `SET_HOST 192.168.1.50` — optional manual Pi IP override (UDP auto-discovery normally sets this automatically).
* `STATUS` — prints the board's IP, target Pi host, servo/camera state.
* `RESET_CONFIG` — clears saved flash overrides and restores `config.h` defaults.

---

## 5. Dashboard Walkthrough & Exhibition Demo Guide

Once the Pi boots (or open `http://<PI_LAN_IP>:8000` on any phone/laptop on the same Wi-Fi — the exact URL appears in the bottom-left **UDP Beacon Active** box):

1. **Field & Sensors Tab:**
   * Live KPI bar (**Air Temp**, **Humidity**, **Canal Flow**, **Recycled Total**, **Weather**, **Solar · Batt**, **LAN Host**).
   * Three crop cards (**Sub 1 Paddy**, **Sub 2 Maize**, **Sub 3 Tomato**) showing live sensor values vs `[SIM]` simulated values.
   * **Streaming Soil Moisture Area Chart** with **Pause Stream** control + live **Alerts & Safety Feed** (`Acknowledge All`).
2. **9 Tanks Tab:**
   * Animated visual reservoirs for **Water & Recycling (`T1–T2`)**, **N/P/K Nutrients (`T3–T5`)**, and **Safety LED-Simulated Chemical Treatments (`T6–T9`)**.
3. **Canals & Control Tab (Best for Waterless Demo!):**
   * Tap **`S1: CLOSED`** or **`S2: CLOSED`** directly on the **Field Digital Twin Map** (or use the buttons on the right) to actuate `Servo 1` and `Servo 2`.
   * Select **`30 / 60 / 120 / 150` LEDs** and click **`Start Dry Demo`** to animate flowing water comets across the screen, physical GPIO chasers, and `WS2812B` strips simultaneously **without water**.
   * Top bar **`MODE: MANUAL / AUTO`** switches automatic flood-drainage & low-moisture irrigation; **`E-STOP`** immediately stops all pumps, flow LEDs, and locks automation. **Tank 1 Empty** engages hardware **Dry-Run Protection** (blocks the Irrigation Pump).
4. **AI Vision Tab (`opencv_botanical_v2`):**
   * Uses `Sub 3 ESP32-CAM` live frames (enable **Auto-Scan (10s)** or click **Capture / Analyze Latest**), upload any leaf photo, or test the 5 synthetic crop samples: **Healthy**, **Pest Bites**, **Leaf Blight**, **Mildew**, **Weed Patch**.
   * Reports `Health Score (0–100)`, Green/Yellow/Brown/Mildew %, bounding-box overlays, and specific Tank advisories.
5. **Voice & GSM Tab:**
   * Record a 5 s alert clip onto hardware **`ISD1820`** (**Record 5s**) and play it (**Play Alert**).
   * Ask live telemetry questions via text/mic in **English**, **Hindi (हिन्दी)**, or **Kannada (ಕನ್ನಡ)**.
   * Configure farmer SMS alerts (`SIM800L`/`SIM7600`, or test cleanly in offline Simulation Mode).
6. **Market & Sim Tab:**
   * Inject exhibition scenarios in 1 tap: **`Normal Farm`**, **`Paddy Flood + Rain`**, **`Drought & Heat`**, **`Acidic Soil & Low NPK`**, **`Tank 1 Empty (Dry-Run)`**.
   * Compare Paddy/Maize/Tomato net profit after transport & mandi fees.
   * Click **`Export CSV`** (`GET /api/export/csv`) to download a spreadsheet of field telemetry & alerts for lab reports.

---

## 6. Running on a Laptop (Simulation & Bench Testing)

No Raspberry Pi or ESP hardware required to test the backend and dashboard on Windows/macOS/Linux:

```bash
python -m pip install -r requirements.txt
python -m agri_out.main
```
Open **`http://127.0.0.1:8000`**. In a second terminal, launch the 3-node field telemetry simulator (simulates live Sub 1, Sub 2, Sub 3 Wi-Fi stations):
```bash
python -m scripts.simulate_nodes
```
Run the automated test suite (`18` tests covering automation safety interlocks, CRC-16 frames, LED flow encoding, UDP beacon, AI vision, GSM/Voice/Market, and CSV export):
```bash
python -m pytest -v
```

---

## 7. Troubleshooting Quick Fixes

| Symptom | Fix |
|---|---|
| **ESP32 / ESP8266 won't connect to Wi-Fi** | Ensure your hotspot/router is set to **2.4 GHz** (5 GHz is unsupported). Send `STATUS` over USB Serial (`115200` baud) or use `SET_WIFI ssid,password`. |
| **Nodes stay `offline` in dashboard** | Confirm Raspberry Pi and ESP boards are on the same 2.4 GHz subnet and port `8000` (HTTP) + UDP `9999` (`AgriBeacon`) are reachable. |
| **WS2812B LED strip stays dark** | Verify SPI is enabled (`sudo raspi-config nonint do_spi 0`), `DIN` goes to `GPIO 10` (Physical Pin `19`), strip `+5V` uses an external **5 V PSU**, and strip `GND` connects to Pi `GND`. |
| **ESP32-CAM fails upload or reboots (`Brownout`)** | Remove any SD card, power ESP32-CAM from **5 V** (not weak 3.3 V), connect `GPIO 0` → `GND` to enter flash mode if not using an MB dock, then remove jumper and press `RST`. |
| **DHT22 shows simulated readings** | Verify `DATA` is on **`D2` (`GPIO 4`)**, `VCC` is `3.3V`, and `DHT sensor library` by Adafruit is installed. While disconnected, fallback simulation keeps values clean. |
| **Pi HDMI screen stays blank on boot** | Use an official **5 V / 2.5 A+** Pi power adapter (not a laptop USB port) and ensure the HDMI cable is plugged in *before* powering on the Pi. |

---

## 8. Repository Structure

```text
AgriproPlus/
├── agri_out/
│   ├── main.py                  # FastAPI server, WebSocket, REST API & CSV export
│   ├── config.py                # JSON config loader & Raspberry Pi detector
│   ├── db.py                    # SQLite WAL persistence (telemetry, alerts, AI, SMS)
│   ├── hal/
│   │   ├── base.py              # Abstract Main Station HAL
│   │   ├── flow_strip.py        # Shared WS2812B 3.2MHz SPI encoder & 74HC595 engine
│   │   ├── rpi_hal.py           # Raspberry Pi 3B+/Pi 5 gpiozero + SPI HAL
│   │   └── sim_hal.py           # Simulation HAL for Windows/macOS/offline dev
│   ├── services/
│   │   ├── node_registry.py     # Telemetry hub, USB CRC-16 parser & AgriBeacon UDP
│   │   ├── simulator_engine.py  # Missing sensors, 9 tanks & Solar/Battery physics
│   │   ├── automation_engine.py # Crop rules, E-STOP, Dry-Run & LED flow sync
│   │   ├── ai_vision.py         # OpenCV Lab+HSV+Laplacian analyzer & ONNX hook
│   │   ├── voice_service.py     # ISD1820 + EN/HI/KN telemetry voice responder
│   │   ├── gsm_service.py       # SIM800L/SIM7600 AT SMS engine
│   │   └── market_service.py    # Net mandi price comparator
│   └── static/                  # Zero-build Touchscreen/Desktop/Mobile Web UI
├── config/agri_config.json      # Editable crop thresholds, GPIOs, LEDs & tanks
├── firmware/
│   ├── sub1_esp32_paddy/        # ESP32 Arduino sketch (Soil + Servo 1 + UDP + Serial)
│   ├── sub2_esp8266_maize/      # ESP8266-12E Arduino sketch (Soil + DHT22 + UDP)
│   └── sub3_esp32cam_tomato/    # ESP32-CAM Arduino sketch (OV2640 + Soil + Servo 2 + UDP)
├── scripts/
│   ├── install_pi.sh            # One-command Raspberry Pi installer & autostart
│   ├── start_kiosk.sh           # Low-RAM Chromium touchscreen kiosk launcher
│   ├── simulate_nodes.py        # Virtual 3-node hardware traffic generator
│   └── deploy_pi.py             # Remote SSH deployer helper
├── docs/                        # Wiring diagrams, BOM, protocol & setup checklist
├── models/                      # Drop optional agri_classifier.onnx here
└── tests/                       # 18 automated pytest tests
```
