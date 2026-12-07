# AgriproPlus (`AgriAI`) — Complete Smart Agriculture Assembly & Setup Guide

An offline-first, **AI + IoT** smart agriculture control platform built for **Raspberry Pi 3B+ / Pi 5** and three **ESP32 / ESP8266** field stations — engineered so you can assemble the physical model, wire everything safely, flash the boards once, and run a **waterless LED water-flow exhibition demo** or live field prototype.

| Live Operations Console (Touchscreen / Desktop / Mobile) | Dry-Mode Digital Twin & Scalable LED Strip Visualizer |
|---|---|
| ![AgriproPlus Live Dashboard Overview](docs/images/06_dashboard_overview.png) | ![AgriproPlus Dry LED Water Flow Control](docs/images/07_dashboard_dry_flow.png) |

> **All Detailed Docs in This Repo:**
> * [Full Hardware Wiring & Pinout Guide](docs/wiring_and_pinout.md)
> * [Quick Exhibition Checklist](docs/STUDENT_SETUP_GUIDE.md)
> * [Complete Bill of Materials (BOM)](docs/bill_of_materials.md)
> * [Wi-Fi HTTP & USB Serial Protocol](docs/protocol_spec.md)
> * [Optional Custom ONNX Crop Disease Model](models/README.md)

---

## 1. Physical Model Design & Plywood Board Assembly

Before plugging in wires, arrange your model board/tabletop layout following the diagram below so canal slopes, servo gates, and LEDs match the touchscreen schematic:

![Physical Plywood Board Layout](docs/images/01_plywood_physical_layout.png)

### How to Assemble the Physical Model Board
1. **Mount the 3 Crop Zones:** Place **Plot 1 (`Paddy`)** on the left, **Plot 2 (`Maize`)** in the center-top, and **Plot 3 (`Tomato`)** on the right.
2. **Build Canal 1, Canal 2, and Common Canal:** Run two narrow drainage channels downward from **Paddy** (`Canal 1`) and **Tomato** (`Canal 2`) into a sloped **Common Canal** across the bottom edge.
3. **Attach `Servo 1` & `Servo 2` Gates:** Glue/screw `SG90/MG90S` servos with small plastic/cardboard paddles blocking the exit of `Canal 1` (**Servo 1**) and `Canal 2` (**Servo 2**). Make sure `0°` closes the gate and `90°` swings it open.
4. **Mount the `ESP32-CAM` Stand (`Plot 3`):** Position the `OV2640` camera lens `20–35 cm` above/in front of a tomato leaf sample under good room light.
5. **Place the Main Hub (`Center`):** Mount the **Raspberry Pi 3B+ + 7" HDMI Touchscreen**, the `ISD1820` voice board + speaker, relay module, buzzer, and optional `GSM` module.
6. **Set Up the 9-Tank Array (`Bottom Shelf`):** Arrange 9 small labelled transparent containers (`T1–T9`). Fill `T6–T9` (Herbicide, Insecticide, Fungicide, pH) with **safe coloured water / indicator LEDs only** — never use real agricultural chemicals in school/college demos.

---

## 2. Sub-Station Field Boards — Pin-to-Pin Wiring

Each crop plot has its own wireless microcontroller transmitting soil/climate telemetry to the Raspberry Pi over **2.4 GHz Wi-Fi**:

![Field Nodes Pin-to-Pin Wiring Diagrams](docs/images/02_esp_nodes_wiring.png)

### Station 1 — Paddy (`ESP32 DevKit v1`)
| Component Pin | Connect To (`ESP32`) | Notes |
|---|---|---|
| Soil Moisture `VCC` | `3V3` | Use **3.3 V** so ADC doesn't saturate or damage GPIO 34 |
| Soil Moisture `GND` | `GND` | Common ground |
| Soil Moisture `AO` | **`GPIO 34` (`D34`)** | Safe Wi-Fi ADC1 pin (input only) |
| Canal 1 `Servo 1` Signal (Orange/Yellow) | **`GPIO 13` (`D13`)** | 50 Hz PWM gate control (`0° = Closed`, `90° = Open`) |
| Canal 1 `Servo 1` `V+` (Red) | **External `5V` PSU** | Do **not** power servos from `ESP32 3V3` |
| Canal 1 `Servo 1` `GND` (Brown/Black) | **Common `GND`** | Tie Servo PSU `GND` to `ESP32 GND` |

### Station 2 — Maize (`NodeMCU ESP8266-12E`)
| Component Pin | Connect To (`NodeMCU`) | Notes |
|---|---|---|
| Soil Moisture `VCC` & `DHT22 VCC (+)` | `3V3` | Works cleanly from NodeMCU 3.3 V output |
| Soil Moisture `GND` & `DHT22 GND (-)` | `GND` | Shared ground |
| Soil Moisture `AO` | **`A0`** | Single 10-bit analog input on ESP8266 |
| `DHT22 DATA (OUT)` | **`D2` (`GPIO 4`)** | Air Temp + Humidity (`DHT sensor library` required) |

### Station 3 — Tomato (`AI-Thinker ESP32-CAM`)
> **Critical ESP32-CAM Rules:**
> * **Remove any microSD card** (`GPIO 13` & `GPIO 14` share SD pins).
> * **Do not pull `GPIO 12` HIGH at boot** (it sets flash voltage and prevents booting).
> * Always feed **`5V` (not 3.3 V)** into the ESP32-CAM `5V` pin (or use its **ESP32-CAM-MB** USB dock).

| Component Pin | Connect To (`ESP32-CAM`) | Notes |
|---|---|---|
| Board Power Input | **`5V` + `GND`** | Dedicated 5 V or USB MB dock |
| Soil Moisture `DO` *(Digital Comparator)* | **`GPIO 13`** | Set comparator pot on sensor board (`SOIL_MODE 0` default) |
| Soil Moisture `VCC` / `GND` | `3.3V` (or `VCC`) / `GND` | Common ground |
| Canal 2 `Servo 2` Signal | **`GPIO 14`** | Safe PWM channel separated from `OV2640` timer |
| Canal 2 `Servo 2` Power (`V+` / `GND`) | **External `5V` PSU** + Common `GND` | Prevents camera Wi-Fi brownouts |

---

## 3. Main Station (`Raspberry Pi 3B+`) 40-Pin GPIO & Peripheral Wiring

Hold the Raspberry Pi with the **USB & Ethernet ports pointing DOWN** — Odd physical pins (`1, 3, 5 ... 39`) are on the **left** column and Even pins (`2, 4, 6 ... 40`) are on the **right** column:

![Raspberry Pi 3B+ 40-Pin Header and Peripherals](docs/images/03_rpi_header_and_peripherals.png)

### Main Station Wiring Table (BCM GPIO → Physical Header Pin)
| Module / Peripheral | Pin Function | Pi BCM GPIO | Pi Physical Pin | Wiring Notes |
|---|---|---|---|---|
| **`ISD1820` Voice Board** | `P-E` (`PLAYE` edge trigger) | `GPIO 17` | **Pin `11`** | Plays 10 s alert clip automatically |
| **`ISD1820` Voice Board** | `P-L` (`PLAYL`) | `GPIO 27` | **Pin `13`** | Hold-to-play control |
| **`ISD1820` Voice Board** | `REC` | `GPIO 22` | **Pin `15`** | Record 5 s custom alert from touchscreen |
| **`ISD1820` Power & Speaker** | `VCC` / `GND` / `SP+-` | `3.3V` / `GND` | **Pins `1`, `6`** | Connect `8 Ω` mini speaker to `SP+` and `SP-` |
| **Alert Buzzer** | Active Buzzer `+` / `-` | `GPIO 18` | **Pin `12`** | `-` pin to `GND` (Pin `14`) |
| **Irrigation Pump Relay** | Relay `IN1` (`Tank 1`) | `GPIO 23` | **Pin `16`** | Active-LOW relay default; power relay coil from external `5V` |
| **Recycle Pump Relay** | Relay `IN2` (`Canal → Tank 2`) | `GPIO 24` | **Pin `18`** | Active-LOW relay default |
| **GSM (`SIM800L` / `SIM7600`)** | `UART TX` / `UART RX` | `GPIO 14` / `GPIO 15` | **Pins `8`, `10`** | Wire Pi `TX (8)` → GSM `RX`, Pi `RX (10)` → GSM `TX` (or USB) + **dedicated 4–5 V 2 A PSU** |

---

## 4. Dry-Mode LED Water-Flow Simulator Wiring (`10` to `300+` LEDs Without Water)

To demonstrate water movement across `Canal 1`, `Canal 2`, `Common Canal`, and the `Irrigation Line` **without real water**, pick **any** of the 3 wiring setups below (all work simultaneously in software):

![LED Water-Flow Simulator Wiring 10 to 300+ LEDs](docs/images/04_led_waterflow_scaling_wiring.png)

### Quick Summary of LED Connections
* **Option A (10 Standard 5 mm LEDs):** Every LED needs its own **`220 Ω – 330 Ω` resistor**. Wire **Long Leg (`+` Anode)** → Resistor → Pi Pin (`5, 6, 13` Canal 1 · `19, 26, 12` Canal 2 · `16, 20, 21` Common · `25` Irrigation), and **Short Leg (`-` Cathode)** → `GND`.
* **Option B (`WS2812B` Strip — `30` to `300+` LEDs on 1 Wire):** Connect Pi **`GPIO 10` (Physical Pin `19`)** → **`330 Ω` resistor** → Strip **`DIN`** (following the arrow stamped on the strip), power the strip `+5V` from an **external 5 V PSU (`2–4 A`)**, and tie strip `GND` + PSU `GND` + Pi `GND` together. Adjust `30 / 60 / 120 / 150` LEDs directly on the touchscreen!
* **Option C (`30–100+` Standard 5 mm LEDs via `ULN2803` / `2N2222`):** Wire regular LEDs in repeating **`A-B-C-A-B-C`** pattern along each canal and buffer each Pi GPIO through a `ULN2803` or `2N2222` (`1 kΩ` base resistor) powered from external `5 V`.

---

## 5. Power Distribution & Pre-Flight Safety Diagram

Following this power separation stops Raspberry Pi blank-screen brownouts, servo jitter, and blown GPIO pins:

![Power Supply and Common Ground Architecture](docs/images/05_power_and_ground_architecture.png)

**Pre-Power Checklist:**
- [ ] All `GND` wires (Pi, External 5 V PSU, Servos, LEDs, GSM, ESP boards) share a common ground bus.
- [ ] Every direct 5 mm LED has a `220 Ω–330 Ω` current-limiting resistor.
- [ ] `WS2812B` strips, servos, and GSM are powered by the external **5 V PSU**, never Pi `3.3 V` pins.
- [ ] No microSD card is inserted in the `ESP32-CAM`.

---

## 6. Software Installation on Raspberry Pi 3B+

1. Boot **Raspberry Pi OS with Desktop** with your HDMI screen attached and connect the Pi to your **2.4 GHz Wi-Fi network** (`ESP32` and `ESP8266` do **not** support 5 GHz Wi-Fi).
2. Open **Terminal** on the Pi and run:
   ```bash
   git clone https://github.com/samartha-hm/AgriproPlus.git ~/sms
   cd ~/sms
   chmod +x scripts/install_pi.sh scripts/start_kiosk.sh
   ./scripts/install_pi.sh
   sudo reboot
   ```
3. After reboot, the Pi automatically:
   * Starts `agriproplus.service` (`AGRI_HARDWARE_MODE=auto` on port `8000`).
   * Enables SPI (`/dev/spidev0.0`) for `WS2812B` strips and grants `gpio,spi,dialout,video,audio` access.
   * Broadcasts `AgriBeacon` UDP auto-discovery (`AGRI_MAIN|8000` on UDP `9999`) so your ESP boards find the Pi automatically!
   * Opens Chromium Kiosk fullscreen to the dashboard.

### Helpful Pi Terminal Commands
```bash
sudo systemctl status agriproplus.service     # Check backend service status
journalctl -u agriproplus.service -f          # Watch live backend telemetry logs
cd ~/sms && git pull && sudo systemctl restart agriproplus.service   # Update later
```

---

## 7. Flashing the 3 Field Boards (Arduino IDE)

1. In **Arduino IDE → File → Preferences → Additional Boards Manager URLs**, add:
   ```text
   https://espressif.github.io/arduino-esp32/package_esp32_index.json
   http://arduino.esp8266.com/stable/package_esp8266com_index.json
   ```
2. In **Boards Manager**, install **`esp32`** (Espressif Systems) and **`esp8266`** (ESP8266 Community).
3. In **Library Manager**, install **`DHT sensor library`** (Adafruit) + dependencies.
4. All 3 sketches are pre-configured with Wi-Fi SSID **`CHRIS`** / Password **`password`** and **UDP Auto-Discovery** (they find the Raspberry Pi's IP on any router/hotspot without code edits):

| Folder / Sketch | Board in Tools → Board | Extra Settings |
|---|---|---|
| [firmware/sub1_esp32_paddy](firmware/sub1_esp32_paddy/sub1_esp32_paddy.ino) | `ESP32 Dev Module` | Baud `115200` |
| [firmware/sub2_esp8266_maize](firmware/sub2_esp8266_maize/sub2_esp8266_maize.ino) | `NodeMCU 1.0 (ESP-12E Module)` | Uses `DHT sensor library` |
| [firmware/sub3_esp32cam_tomato](firmware/sub3_esp32cam_tomato/sub3_esp32cam_tomato.ino) | `AI Thinker ESP32-CAM` | Partition: `Huge APP`; jumper `GPIO 0 → GND` while flashing if no MB dock, then remove jumper + press `RST` |

> **Change Wi-Fi Later Without Re-Flashing:** Open **Serial Monitor** at `115200` baud and type `SET_WIFI NewSSID,NewPassword`, `SET_HOST 192.168.x.x` (optional manual IP), `STATUS`, or `RESET_CONFIG`.

---

## 8. Exhibition Demo Flow & Interactive Features

1. **Field & Sensors Tab:** Monitor live soil moisture bars, temperature/humidity, Solar/Battery voltage, live streaming area chart (**Pause Stream** supported), and active alerts. Open the **LAN Host** IP shown in the bottom-left sidebar from any phone on the same Wi-Fi!
2. **9 Tanks Tab:** View simulated fill levels across Water/Recycle (`T1–T2`), N/P/K (`T3–T5`), and LED-simulated Treatment tanks (`T6–T9`).
3. **Canals & Control Tab (Dry Demo):** Tap `S1` / `S2` gates directly on the Field Digital Twin map, select **`30 / 60 / 120 / 150` LEDs**, and tap **`Start Dry Demo`** to chase water-flow LEDs along the physical model without water.
4. **AI Vision Tab (`opencv_botanical_v2`):** Capture live frames from `Sub 3 ESP32-CAM`, enable **Auto-Scan (10s)**, upload photos, or test the 5 synthetic crop scenarios (**Healthy**, **Pest Bites**, **Leaf Blight**, **Mildew**, **Weed Patch**) with 0–100 Health Score and Tank advisories.
5. **Voice & GSM Tab:** Record/play 5 s hardware audio alerts on **`ISD1820`**, query live sensors in **English / Hindi / Kannada**, and configure/test GSM SMS alerts.
6. **Market & Sim Tab:** Trigger instant scenarios (`Paddy Flood + Rain`, `Drought & Heat`, `Acidic Soil & Low NPK`, `Tank 1 Empty`) and click **`Export CSV`** for lab report data.

---

## 9. PC Simulation & Automated Tests (No Hardware Required)

```bash
python -m pip install -r requirements.txt
python -m agri_out.main          # Terminal 1: FastAPI Server -> http://127.0.0.1:8000
python -m scripts.simulate_nodes # Terminal 2: Simulates Sub1, Sub2, Sub3 live nodes
python -m pytest -v              # Runs all 18 automated tests
```

---

## 10. Troubleshooting FAQ

| Problem | Quick Solution |
|---|---|
| **ESP board won't join Wi-Fi** | Check that your hotspot is **2.4 GHz** (5 GHz doesn't work on ESP8266/ESP32). Open Serial Monitor @ `115200` and run `STATUS` or `SET_WIFI ssid,pass`. |
| **Boards stay `offline` in UI** | Confirm Pi and ESP nodes are on the same 2.4 GHz router/hotspot and port `8000` (TCP) + `9999` (UDP) are unobstructed. |
| **WS2812B LEDs don't light up** | Run `sudo raspi-config nonint do_spi 0`, check `DIN` → `GPIO 10` (`Pin 19`), ensure strip `+5V` uses an external **5 V PSU** and `GND` ties to Pi `GND`. |
| **ESP32-CAM brownout / upload fails** | Remove any SD card, use a strong 5 V source/MB dock, connect `GPIO 0 → GND` during flashing, then remove `GPIO 0` jumper and press `RST`. |
| **Pi HDMI touchscreen stays blank** | Power Pi from an official **5 V / 2.5 A+** adapter (not a weak laptop USB port) with HDMI connected *before* booting. |
