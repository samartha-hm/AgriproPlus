# AgriproPlus (`AgriAI`) — Student Plug-and-Play Setup Guide

Follow these steps in order to wire, flash, and run the complete **AgriproPlus** smart farming system on your hardware.

---

## Step 1: Connect the Hardware
Wire your four stations according to [docs/wiring_and_pinout.md](wiring_and_pinout.md):
1. **Sub Station 1 (`ESP32` — Paddy):** Soil Moisture on `GPIO 34`, `Servo 1` on `GPIO 13` (+ 5V rail & common GND).
2. **Sub Station 2 (`ESP8266-12E` — Maize):** Soil Moisture on `A0`, `DHT22` on `D2` (`GPIO 4`).
3. **Sub Station 3 (`ESP32-CAM` — Tomato):** Soil Moisture `DO` on `GPIO 13`, `Servo 2` on `GPIO 14` (+ 5V & common GND).
4. **Main Station (`Raspberry Pi 3B+`):**
   * Connect your **HDMI/DSI screen** and power the Pi with a **5 V / 2.5 A+ wall adapter**.
   * Connect **`ISD1820`** (`PLAYE=GPIO17`, `PLAYL=GPIO27`, `REC=GPIO22`, `VCC=3.3V/5V`, `GND`).
   * Connect **LED Water-Flow Simulator LEDs**:
     * *Basic 10 LEDs:* wire `220 Ω–330 Ω` resistors on Canal 1 (`GPIO 5, 6, 13`), Canal 2 (`GPIO 19, 26, 12`), Common Canal (`GPIO 16, 20, 21`), Irrigation (`GPIO 25`).
     * *30–300+ LEDs:* plug a **`WS2812B` 5 V LED strip** into `GPIO 10` (**Physical Pin `19` / SPI MOSI**) with an external 5 V supply + common `GND`, OR use a `2N2222`/`ULN2803` driver per phase — see [docs/wiring_and_pinout.md](wiring_and_pinout.md).
   * *(Optional)* Connect **GSM module** (`TX/RX` to `GPIO 14/15` with dedicated 4–5 V 2 A power) and pump relays (`GPIO 23, 24`).

---

## Step 2: Set Up the Raspberry Pi 3B+ First (Zero-Config Auto-Discovery)
1. Connect your Raspberry Pi 3B+ to your **2.4 GHz Wi-Fi hotspot or router** (ESP32 and ESP8266 only work on **2.4 GHz**, not 5 GHz).
2. Open the **Terminal** on the Pi and run:
   ```bash
   git clone https://github.com/samartha-hm/AgriproPlus.git ~/sms
   cd ~/sms
   chmod +x scripts/install_pi.sh scripts/start_kiosk.sh
   ./scripts/install_pi.sh
   hostname -I
   ```
3. Reboot (or run `./scripts/start_kiosk.sh`) — the touchscreen dashboard opens fullscreen automatically, and the Pi broadcasts a **Zero-Config UDP Discovery Beacon (`AGRI_MAIN|8000` on UDP port `9999`)** every 2 seconds!
4. Check the top **LAN Auto-Beacon** chip in the dashboard to open the exact interface from your phone or laptop on the same Wi-Fi.

---

## Step 3: Flash the 3 Field Boards Once (Arduino IDE)
Install the **ESP32** (`esp32` by Espressif) and **ESP8266** (`esp8266` by ESP8266 Community) boards in **Arduino IDE**, plus **`DHT sensor library`** by Adafruit (for Station 2).

For each folder below, open its `config.h` and set your **2.4 GHz Wi-Fi SSID** and **password** (even if the Raspberry Pi IP changes later at home/school/hotspot, all 3 boards **auto-discover the Pi IP automatically via UDP**!):
1. **`firmware/sub1_esp32_paddy/sub1_esp32_paddy.ino`** → Board: `ESP32 Dev Module`
2. **`firmware/sub2_esp8266_maize/sub2_esp8266_maize.ino`** → Board: `NodeMCU 1.0 (ESP-12E Module)`
3. **`firmware/sub3_esp32cam_tomato/sub3_esp32cam_tomato.ino`** → Board: `AI Thinker ESP32-CAM`

> **No Re-Flashing Needed If Wi-Fi Changes Later:**
> Plug any board into USB at `115200` baud in Serial Monitor and send:
> * `SET_WIFI YourSSID,YourPassword`
> * `SET_HOST 192.168.x.x` *(optional manual override; automatic UDP discovery works whenever Pi is on the same Wi-Fi)*
> * `RESET_CONFIG` *(restore `config.h` defaults)*
> * `STATUS` *(prints live IP & target server)*

---

## Step 4: Exhibition Demo Checklist (No Water Needed!)
1. **Scalable Dry LED Water-Flow Simulation:** Open **Canals & Control** on the touchscreen, choose **`30 / 60 / 120 / 150` LEDs** in the strip selector, and tap **Open 90°** on `Servo 1` or `Servo 2`, or tap **Start Dry Demo** — watch the water-comet animation run simultaneously on the **Live Strip Preview**, **SVG canal schematic**, **`GPIO` chaser LEDs**, and **`WS2812B` strip**.
2. **Missing Sensors, Solar & CSV Report:** Open **Field & Sensors** for live **Solar Voltage / Battery** metrics, and open **Market & Sim** to trigger presets (`Paddy Flood + Rain`, `Drought Warning` heat stress, `Acidic Soil & Low NPK`, `Tank 1 Empty`) or click **Export CSV** for lab documentation.
3. **AI Crop, Pest, Disease & Mildew Vision (`OpenCV Lab+HSV`):** Point `Sub 3 (ESP32-CAM)` at a leaf/plant and enable **Auto-Scan (10s)** or tap **Capture / Analyze Latest** in **AI Vision** (or test the 5 built-in demo samples: `Healthy`, `Pest Bites`, `Leaf Blight`, `Mildew`, `Weed Patch`) with Health Score (0–100) and Tank advisories.
4. **Voice (`ISD1820`) & GSM SMS:** Open **Voice & GSM** to record/play the `ISD1820` 5-second alert clip, test multi-language voice queries (`English / Hindi / Kannada`), or send GSM SMS alerts (enable `Hardware Modem` once your SIM/module is wired).
5. **Safety Interlocks:** Test **E-STOP** in the top bar (immediately stops pumps, auto mode, and flow LEDs) and **Dry-Run Protection** (`Tank 1 Empty` blocks the Irrigation Pump).
