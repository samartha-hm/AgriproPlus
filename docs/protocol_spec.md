# AgriproPlus (`AgriAI`) Communication Protocol Specification

## 1. Topology
AgriproPlus uses a hub-and-spoke topology matching the field layout:
- **Sub Station 1 (`sub1`)**: ESP32 — Crop: **Paddy** (`soil_moisture`, `servo_1`, simulated `water_level`, `ph`, `npk`)
- **Sub Station 2 (`sub2`)**: ESP8266-12E — Crop: **Maize** (`soil_moisture`, `DHT22` temp/humidity, simulated `npk`)
- **Sub Station 3 (`sub3`)**: ESP32-CAM — Crop: **Tomato** (`OV2640` camera, `soil_moisture`, `servo_2`, simulated `npk`)
- **Main Station (`main`)**: Raspberry Pi 3B+ — Central FastAPI controller, Touchscreen UI, AI vision, GSM module, ISD1820 voice playback module, and simulator engine.

Sub-stations communicate over **Wi-Fi (HTTP JSON)** to the Raspberry Pi 3B+ on port `8000` (and Sub 1 ESP32 also mirrors framed telemetry over **USB Serial** at `115200` baud).

---

## 2. Wi-Fi HTTP Telemetry (`POST /api/nodes/telemetry`)
Every 2–5 seconds, each sub-station sends JSON to `http://<PI_IP>:8000/api/nodes/telemetry`:

```json
{
  "station_id": "sub1",
  "controller": "ESP32",
  "crop": "Paddy",
  "seq": 42,
  "uptime_ms": 124500,
  "ip": "192.168.4.11",
  "sensors": {
    "soil_moisture": {"value": 74.2, "unit": "%", "status": "ok", "simulated": false},
    "water_level":   {"value": 5.8,  "unit": "cm", "status": "ok", "simulated": true},
    "ph":            {"value": 6.4,  "unit": "pH", "status": "ok", "simulated": true},
    "nitrogen":      {"value": 52.0, "unit": "mg/kg", "status": "ok", "simulated": true},
    "phosphorus":    {"value": 31.0, "unit": "mg/kg", "status": "ok", "simulated": true},
    "potassium":     {"value": 44.0, "unit": "mg/kg", "status": "ok", "simulated": true}
  },
  "actuators": {
    "servo_1": {"angle": 0, "state": "closed"}
  }
}
```

### HTTP Response (Piggybacked Actuator Commands)
The Pi immediately returns pending commands for that station in the HTTP response body, **so servos work even if the sub-station is behind NAT or firewall**:
```json
{
  "ok": true,
  "server_ts": 1796631927.5,
  "commands": [
    {"target": "servo_1", "action": "open", "angle": 90}
  ]
}
```
Sub-stations also expose `POST /cmd` on port `80` for low-latency direct push commands from the Pi.

---

## 3. USB Serial Framed Protocol (ESP32 ↔ Raspberry Pi)
Line-delimited ASCII frame with **CRC-16/CCITT-FALSE** (`poly=0x1021, init=0xFFFF`):

```text
$AGRI|<JSON_PAYLOAD>|<4_HEX_CRC>\n
```

Example:
```text
$AGRI|{"station_id":"sub1","seq":12,"uptime_ms":30200,"sensors":{"soil_moisture":{"value":71.5,"unit":"%","status":"ok","simulated":false}}}|A3F1\n
```

### Validation & Safe State Rules
1. CRC-16 mismatch or malformed JSON increments `crc_errors` and drops the frame.
2. Each station must check in within `node_stale_timeout_sec` (default `15s`).
3. If a station becomes `stale` or `disconnected`, `Agri-Out` locks out automatic irrigation/gate actions for that zone, displays a fault banner, triggers ISD1820 / GSM alert if configured, and never acts on outdated readings.
