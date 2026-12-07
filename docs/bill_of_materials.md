# AgriproPlus (`AgriAI`) Bill of Materials (BOM)

| # | Component | Qty | Assigned Station | Notes / Purpose |
|---|---|---|---|---|
| 1 | **Raspberry Pi 3B+** (with microSD + 5 V 2.5 A+ PSU) | 1 | Main Station | Central backend, UI, AI vision, GPIO HAL |
| 2 | **HDMI / DSI Touchscreen Display** (7") | 1 | Main Station | Local farmer dashboard (Chromium Kiosk) |
| 3 | **ESP32 DevKit v1** | 1 | Sub Station 1 (Paddy) | Soil moisture 1 + `Servo 1` + Wi-Fi/Serial |
| 4 | **NodeMCU ESP8266-12E** | 1 | Sub Station 2 (Maize) | Soil moisture 2 + `DHT22` + Wi-Fi |
| 5 | **AI-Thinker ESP32-CAM + MB Dock** | 1 | Sub Station 3 (Tomato) | `OV2640` camera + Soil moisture 3 + `Servo 2` |
| 6 | **Capacitive Soil Moisture Sensors** | 3 | Sub 1, Sub 2, Sub 3 | Analog (`GPIO 34`, `A0`) + Digital/Analog (`GPIO 13`) |
| 7 | **DHT22 Temp & Humidity Sensor** | 1 | Sub Station 2 | Air temperature & relative humidity (`D2 / GPIO 4`) |
| 8 | **Micro Servos (SG90 / MG90S)** | 2 | Sub 1 & Sub 3 | Canal 1 Gate (`Servo 1`) & Canal 2 Gate (`Servo 2`) |
| 9 | **ISD1820 Voice Record/Playback Module + Speaker** | 1 | Main Station | Pre-recorded audible farmer alerts (`GPIO 17, 27, 22`) |
| 10 | **GSM/LTE Module (`SIM800L` or `SIM7600`) + SIM** | 1 | Main Station | SMS alerts to farmer mobile phone |
| 11 | **LEDs (Blue/Cyan 5mm) + `220 Ω–330 Ω` Resistors** | 10+ | Main Station Canals | Dry-mode LED water-flow chasers (`Canal 1, Canal 2, Common, Irrig`) |
| 11b | *(Recommended Scaling)* **`WS2812B` 5V LED Strip (60–150 LEDs) + 330 Ω Resistor** | 1–5 m | Main Station (`GPIO 10`) | Single-wire scalable water-comet strips without water |
| 11c | *(Alternative Scaling)* **`ULN2803` / `2N2222` Transistors or `74HC595` ICs** | 1–3 | Main Station Canals | Drive 30–100+ regular 5 mm LEDs safely |
| 12 | **Active Buzzer + 2-Channel Relay / MOSFET Module** | 1 | Main Station | Alert buzzer (`GPIO 18`) + Pump drivers (`GPIO 23, 24`) |
| 13 | **Dedicated 5 V Power Rail + `1000 µF` Cap + Jumper Wires + Plywood Model** | 1 | Field Prototype | Isolated servo/GSM/LED-strip power with common `GND` |

### Sensors Simulated in Software (Future Hardware Upgrades)
* **Water Level Sensors** (Paddy plot + 9-Tank array)
* **Soil pH Probe + Signal Conditioning Board**
* **RS485 Modbus Soil NPK Probe**
* **Water Flow Sensor (`YF-S201`) & Rain / Light / Air-Quality Modules**
