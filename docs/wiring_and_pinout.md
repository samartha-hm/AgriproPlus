# AgriproPlus Hardware Wiring & Pinout Guide

Matches the physical field layout (`Sub 1: Paddy / ESP32`, `Sub 2: Maize / ESP8266-12E`, `Sub 3: Tomato / ESP32-CAM`, `Main: Raspberry Pi 3B+`).

> **Simulated Sensors Note:** Per the design brief, **Water Level**, **Soil pH**, **NPK**, and the **9-Tank Array** are simulated in software until physical probes are connected. **Water flow** can also be demonstrated **without water using LED chaser strips** wired to the Raspberry Pi 3B+.

---

## 1. Sub Station 1 — Paddy (`ESP32 DevKit`)
| Function | ESP32 Pin | Wiring Notes |
|---|---|---|
| Capacitive Soil Moisture (`AO`) | `GPIO 34` (`D34`) | `VCC` → `3.3V`, `GND` → `GND`, `AO` → `GPIO 34` |
| Drainage Gate `Servo 1` (Canal 1) | `GPIO 13` (`D13`) | Signal → `GPIO 13`; power Servo from `5V` rail + common `GND` |
| Status LED (Wi-Fi / TX) | `GPIO 2` | Built-in LED |

---

## 2. Sub Station 2 — Maize (`ESP8266-12E / NodeMCU`)
| Function | NodeMCU Pin | GPIO | Wiring Notes |
|---|---|---|---|
| Capacitive Soil Moisture (`AO`) | `A0` | `A0 (ADC0)` | `VCC` → `3.3V`, `GND` → `GND`, `AO` → `A0` |
| `DHT22` Air Temp & Humidity | `D2` | `GPIO 4` | `VCC` → `3.3V`, `GND` → `GND`, `DATA` → `D2` |
| Status LED | `D4` | `GPIO 2` | Built-in LED (active LOW) |

---

## 3. Sub Station 3 — Tomato (`AI-Thinker ESP32-CAM`)
> **Important ESP32-CAM Notes:** Do **not** insert/mount an SD card (`GPIO 12–15` are needed for soil/servo). Never pull `GPIO 12` HIGH during boot.

| Function | ESP32-CAM GPIO | Wiring Notes |
|---|---|---|
| `OV2640` Camera | Onboard ribbon | Pre-wired on AI-Thinker board |
| Soil Moisture (`DO` default) | `GPIO 13` | `VCC` → `3.3V`, `GND` → `GND`, `DO` → `GPIO 13` (`SOIL_MODE 0`) |
| Drainage Gate `Servo 2` (Canal 2) | `GPIO 14` | Signal → `GPIO 14`; power Servo from `5V` + common `GND` |
| Power Input | `5V` + `GND` | Power ESP32-CAM from **5 V** (via MB dock or regulated 5 V) |

---

## 4. Main Station (`Raspberry Pi 3B+`) — BCM GPIO Pinout
Use **BCM GPIO numbering** (wire LEDs with a **`220 Ω – 330 Ω` series resistor** per LED to protect Pi pins; short leg `-` to `GND`).

### A. Voice, Buzzer, Pumps & GSM
| Peripheral | BCM GPIO | Physical Pin | Notes |
|---|---|---|---|
| **ISD1820 `PLAYE`** | `GPIO 17` | Pin 11 | Active-HIGH pulse plays pre-recorded alert clip |
| **ISD1820 `PLAYL`** | `GPIO 27` | Pin 13 | Optional hold-to-play |
| **ISD1820 `REC`** | `GPIO 22` | Pin 15 | Record custom 5–10 s farmer alert (`VCC` → `3.3V/5V`, `GND` → `GND`) |
| **Alert Buzzer** | `GPIO 18` | Pin 12 | Active buzzer or transistor driver |
| **Irrigation Pump Relay** | `GPIO 23` | Pin 16 | Optocoupler relay / MOSFET driver (`active_low_relay` in `agri_config.json`) |
| **Recycle Pump Relay** | `GPIO 24` | Pin 18 | Optocoupler relay / MOSFET driver |
| **GSM Module (`SIM800L` / `SIM7600`)** | `TX=GPIO14, RX=GPIO15` | Pins 8, 10 (or USB) | **Dedicated 4–5 V 2 A supply + common `GND`** (never power GSM VCC from Pi 3.3 V!) |

### B. LED Water-Flow Simulator (Dry Mode — No Water Needed!)
Place 3 blue/cyan LEDs in a row along each physical canal on the plywood board so they **chase sequentially** whenever a gate opens, a pump runs, or **Dry Demo** is active:

| Flow Channel | BCM GPIOs | Physical Pins | Behavior |
|---|---|---|---|
| **Canal 1 Flow (3 LEDs)** | `GPIO 5`, `GPIO 6`, `GPIO 13` | Pins `29`, `31`, `33` | Chases when `Servo 1` is OPEN or Dry Demo is ON |
| **Canal 2 Flow (3 LEDs)** | `GPIO 19`, `GPIO 26`, `GPIO 12` | Pins `35`, `37`, `32` | Chases when `Servo 2` is OPEN or Dry Demo is ON |
| **Common Canal Flow (3 LEDs)** | `GPIO 16`, `GPIO 20`, `GPIO 21` | Pins `36`, `38`, `40` | Chases whenever water enters Common Canal or Recycle Pump runs |
| **Irrigation Line LED (1 LED)** | `GPIO 25` | Pin `22` | Lights when Main Irrigation Pump is ON or Dry Demo is ON |

> **Tip (Fewer LEDs):** If you only want **1 LED per canal**, wire one LED to the first pin of each channel (`GPIO 5`, `GPIO 19`, `GPIO 16`, `GPIO 25`) and set `"canal_1_gpios": [5]` etc. in `config/agri_config.json`.

### C. Scaling Beyond 10 LEDs (30 to 300+ LEDs for Big Canals)
When 10 direct GPIO LEDs are not enough for a large tabletop or plywood model, choose **any of these 3 plug-and-play expansion methods** (all supported simultaneously in `agri_out/hal/rpi_hal.py` and `config/agri_config.json`):

#### Option 1 (Best & Simplest): Addressable `WS2812B` / `NeoPixel` 5V LED Strip (30 – 300+ LEDs on 1 Signal Wire!)
Only **1 Raspberry Pi data pin** drives an entire cuttable waterproof or adhesive RGB strip coiled along every canal:
* **Pi Data Pin:** `GPIO 10` (**`SPI0 MOSI` · Physical Pin `19`**) → `330 Ω` safety resistor → **`DIN`** on the WS2812B strip *(runs without `sudo` via Linux `/dev/spidev0.0` at 3.2 MHz!)*
* **Strip Power:** Dedicated **5 V DC Adapter** (`2 A` for 60 LEDs, `4 A+` for 150 LEDs) → **`+5V`** on strip, **DO NOT** power long strips from Raspberry Pi `5V` header pins.
* **Common Ground:** Strip **`GND`** ↔ External 5 V PSU **`GND`** ↔ Raspberry Pi **`GND` (Physical Pin 6 or 9)**.
* **Default 60-LED Segment Map** *(resize dynamically to `30 / 60 / 120 / 150` in the Touchscreen **Canals & Control** dropdown or in `config/agri_config.json`)*:
  * LEDs `0–14`: Canal 1 (Paddy Drain) — Aqua comet wave
  * LEDs `15–29`: Canal 2 (Tomato Drain) — Aqua comet wave
  * LEDs `30–49`: Common Canal — Turquoise flow wave
  * LEDs `50–59`: Irrigation Supply Line — Emerald-cyan spray flow

#### Option 2 (Use Standard 5 mm Blue LEDs You Already Have): 3-Phase Transistor / `ULN2803` Expansion (30 – 100+ LEDs)
A single Raspberry Pi GPIO pin can safely supply at most ~12 mA (1–2 LEDs), so to wire **15–30 LEDs along Canal 1**, wire the LEDs in alternating **Phase A → B → C → A → B → C** order and boost each Pi phase pin (`GPIO 5`, `GPIO 6`, `GPIO 13`) with a cheap **`2N2222`/`BC547` NPN transistor** (or 1 **`ULN2803`** 8-channel Darlington IC):
* **Base / Input:** Pi `GPIO 5` → `1 kΩ` resistor → Transistor Base (or `ULN2803` Input).
* **Collector / Output:** External **5 V rail** → [`220 Ω` resistor + LED] × 5–15 parallel branches → Collector (Emitter → Common `GND`).
* **Software change needed:** **None!** It works immediately with the default `canal_1_gpios`, `canal_2_gpios`, `common_canal_gpios`, and `irrigation_gpios` chaser!

#### Option 3: Daisy-Chained `74HC595` Shift Registers (24 – 64+ Individually Addressable Single LEDs)
Wire three `74HC595` ICs in series (`SER → GPIO 7`, `SRCLK → GPIO 8`, `RCLK → GPIO 9`), set `"shift_register_74hc595": { "enabled": true, "num_leds": 24 }` in `config/agri_config.json`, and connect 24+ individual LEDs (with `220 Ω` resistors) along the model.

---

## 5. Power & Safety Checklist
* Power the Raspberry Pi 3B+ + HDMI/DSI screen from a **5 V / 2.5 A+** adapter (not a weak laptop USB port).
* Never power WS2812B strips (>10 LEDs), multiple servos, pump coils, or the GSM module from the Raspberry Pi's 3.3 V or 5 V GPIO header pins — use an external 5 V supply with a **common `GND`**.
* Keep `GPIO 2` & `GPIO 3` (`I2C`) and `GPIO 14` & `GPIO 15` (`UART`) free for expansion and GSM.
