#pragma once

// ============================================================================
// AgriproPlus - Sub Station 2 (Crop: Maize, Controller: ESP8266-12E)
// ============================================================================

#define STATION_ID            "sub2"
#define STATION_CROP          "Maize"
#define CONTROLLER_NAME       "ESP8266-12E"

// --- Wi-Fi & Main Station (Raspberry Pi 3B+ or Dev PC) ---
#define WIFI_SSID             "CHRIS"
#define WIFI_PASSWORD         "password"
#define PI_SERVER_HOST        "10.142.185.168"
#define PI_SERVER_PORT        8000
#define TELEMETRY_INTERVAL_MS 3000

// --- Physical Pins (NodeMCU / ESP-12E) ---
#define PIN_SOIL_MOISTURE     A0   // Analog 10-bit ADC (0..1023)
#define PIN_DHT               4    // D2 on NodeMCU (GPIO 4)
#define DHT_TYPE              DHT22
#define PIN_STATUS_LED        2    // D4 onboard LED (active LOW)

// --- Soil Moisture Calibration (10-bit ADC: 0..1023) ---
#define SOIL_RAW_DRY          860
#define SOIL_RAW_WET          340

// --- Simulation Flags (Per design brief: NPK is simulated) ---
#define SIMULATE_SOIL_IF_FLOATING    true
#define SIMULATE_DHT_IF_DISCONNECTED true
#define SIMULATE_NPK                 true
