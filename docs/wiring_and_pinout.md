# AgriproPlus Hardware Assembly, Wiring & Pinout Guide

Visual reference and exact pin mapping for `Sub 1 (Paddy / ESP32)`, `Sub 2 (Maize / ESP8266-12E)`, `Sub 3 (Tomato / ESP32-CAM)`, and `Main Station (Raspberry Pi 3B+)`.

![Physical Plywood Board Assembly Layout](images/01_plywood_physical_layout.png)

> **Simulated Sensors Note:** Water Level, Soil pH, NPK, Solar/Battery, and the 9-Tank Array are simulated in software until optional hardware probes are connected. Water movement is demonstrated **without real water** using LED flow chasers or `WS2812B` strips.

---

## 1. Wireless Field Sub-Stations (`ESP32`, `ESP8266-12E`, `ESP32-CAM`)

![Field Sub-Stations Pin-to-Pin Wiring](images/02_esp_nodes_wiring.png)

### Sub Station 1 — Paddy (`ESP32 DevKit`)
| Function | ESP32 Pin | Wiring Notes |
|---|---|---|
| Capacitive Soil Moisture (`AO`) | `GPIO 34` (`D34`) | `VCC` → `3.3V`, `GND` → `GND`, `AO` → `GPIO 34` |
| Drainage Gate `Servo 1` (Canal 1) | `GPIO 13` (`D13`) | Signal → `GPIO 13`; Servo `V+` → External `5V` rail + Common `GND` |
| Status LED (Wi-Fi / TX) | `GPIO 2` | Built-in LED |

### Sub Station 2 — Maize (`NodeMCU ESP8266-12E`)
| Function | NodeMCU Pin | GPIO | Wiring Notes |
|---|---|---|---|
| Capacitive Soil Moisture (`AO`) | `A0` | `A0 (ADC0)` | `VCC` → `3.3V`, `GND` → `GND`, `AO` → `A0` |
| `DHT22` Air Temp & Humidity | `D2` | `GPIO 4` | `VCC` → `3.3V`, `GND` → `GND`, `DATA` → `D2` |
| Status LED | `D4` | `GPIO 2` | Built-in LED (active LOW) |

### Sub Station 3 — Tomato (`AI-Thinker ESP32-CAM`)
> **Important ESP32-CAM Rules:** Do **not** insert a microSD card (`GPIO 13` & `GPIO 14` are needed for Soil Moisture & `Servo 2`). Never pull `GPIO 12` HIGH during boot.

| Function | ESP32-CAM GPIO | Wiring Notes |
|---|---|---|
| `OV2640` Camera | Onboard ribbon | Pre-wired on AI-Thinker board |
| Soil Moisture (`DO` default) | `GPIO 13` | `VCC` → `3.3V`, `GND` → `GND`, `DO` → `GPIO 13` (`SOIL_MODE 0`) |
| Drainage Gate `Servo 2` (Canal 2) | `GPIO 14` | Signal → `GPIO 14`; power Servo from External `5V` + Common `GND` |
| Power Input | `5V` + `GND` | Supply regulated **5 V** (via MB dock or 5 V PSU) |

---

## 2. Main Station (`Raspberry Pi 3B+`) — 40-Pin GPIO & Peripherals

![Raspberry Pi 3B+ 40-Pin Header Diagram](images/03_rpi_header_and_peripherals.png)

### Peripherals (`ISD1820`, Buzzer, Relays, GSM)
| Peripheral | BCM GPIO | Physical Pin | Notes |
|---|---|---|---|
| **ISD1820 `PLAYE`** | `GPIO 17` | Pin `11` | Edge-triggered alert playback (`VCC` → `3.3V`, `GND` → `GND`) |
| **ISD1820 `PLAYL`** | `GPIO 27` | Pin `13` | Optional level-triggered playback |
| **ISD1820 `REC`** | `GPIO 22` | Pin `15` | Records 5–10 s custom farmer alert |
| **Alert Buzzer** | `GPIO 18` | Pin `12` | Active buzzer (+) to Pin `12`, (-) to `GND` |
| **Irrigation Pump Relay** | `GPIO 23` | Pin `16` | Optocoupler relay / MOSFET (`active_low_relay` in `config/agri_config.json`) |
| **Recycle Pump Relay** | `GPIO 24` | Pin `18` | Optocoupler relay / MOSFET |
| **GSM Module (`SIM800L` / `SIM7600`)** | `TX=14, RX=15` | Pins `8, 10` (or USB) | **Dedicated 4.0–5.0 V 2 A supply + common `GND`** (never use Pi 3.3 V!) |

---

## 3. LED Water-Flow Simulator Wiring (Scale From 10 to 300+ LEDs)

![LED Water-Flow Simulator Wiring Options](images/04_led_waterflow_scaling_wiring.png)

### Option A: 10 Direct GPIO Chaser LEDs (`220 Ω–330 Ω` Resistor Each)
| Flow Channel | BCM GPIOs | Physical Pins | Behavior |
|---|---|---|---|
| **Canal 1 Flow (3 LEDs)** | `GPIO 5`, `GPIO 6`, `GPIO 13` | Pins `29`, `31`, `33` | Chases when `Servo 1` is OPEN or Dry Demo is ON |
| **Canal 2 Flow (3 LEDs)** | `GPIO 19`, `GPIO 26`, `GPIO 12` | Pins `35`, `37`, `32` | Chases when `Servo 2` is OPEN or Dry Demo is ON |
| **Common Canal Flow (3 LEDs)** | `GPIO 16`, `GPIO 20`, `GPIO 21` | Pins `36`, `38`, `40` | Chases whenever water enters Common Canal or Recycle Pump runs |
| **Irrigation Line LED (1 LED)** | `GPIO 25` | Pin `22` | Lights when Main Irrigation Pump is ON or Dry Demo is ON |

### Option B: Addressable `WS2812B` / `NeoPixel` Strip (`30`–`300+` LEDs on 1 Signal Pin)
* **Pi Data Pin:** `GPIO 10` (`SPI0 MOSI`, Physical Pin **`19`**) → `330 Ω` resistor → Strip **`DIN`** *(drives strips without `sudo` via `/dev/spidev0.0` at 3.2 MHz)*.
* **Power & Ground:** External **5 V (`2–4 A`) PSU** → Strip `+5V` (plus optional `1000 µF` capacitor across `+5V`/`GND`); share **common `GND`** between Strip, PSU, and Pi Pin `6`/`9`.
* **Default Segment Map (60 LEDs):** `0–14` Canal 1 · `15–29` Canal 2 · `30–49` Common Canal · `50–59` Irrigation Line *(resize live to `30 / 60 / 120 / 150` on the touchscreen)*.

### Option C: Phase-Boosted Standard LEDs (`ULN2803`/`2N2222`) OR `74HC595`
* **Transistor Phase Boost (`30–100+` regular LEDs):** Wire 5 mm LEDs in alternating `A-B-C` phases along each canal and switch 5–15 parallel LEDs per Pi pin via `ULN2803` / `2N2222` (`1 kΩ` base resistor) on an external `5V` rail (**no config changes needed**).
* **Shift Registers (`24–64+` individual LEDs):** Wire daisy-chained `74HC595` ICs (`SER → GPIO 7 / Pin 26`, `SRCLK → GPIO 8 / Pin 24`, `RCLK → GPIO 9 / Pin 21`) and set `"enabled": true` under `shift_register_74hc595` in [config/agri_config.json](../config/agri_config.json).

---

## 4. Power Supply Separation & Common Ground Safety

![Power Supply and Common Ground Architecture](images/05_power_and_ground_architecture.png)

* Power the Raspberry Pi 3B+ and HDMI screen from a **5 V / 2.5 A+** adapter (not a laptop USB port).
* Always tie **every `GND`** (`Raspberry Pi`, `External 5 V PSU`, `ESP32/ESP8266/ESP32-CAM`, `Servos`, `LEDs`, `GSM`) together into a **Common Ground Bus**.
* Keep `GPIO 2` & `GPIO 3` (`I2C`) and `GPIO 14` & `GPIO 15` (`UART`) free for expansion and GSM.
