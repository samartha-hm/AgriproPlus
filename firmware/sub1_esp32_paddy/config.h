#pragma once

// ============================================================================
// AgriproPlus - Sub Station 1 (Crop: Paddy, Controller: ESP32)
// ============================================================================

#define STATION_ID          "sub1"
#define STATION_CROP        "Paddy"
#define CONTROLLER_NAME     "ESP32"

// --- Wi-Fi & Main Station (Raspberry Pi 3B+ or Dev PC) ---
#define WIFI_SSID           "CHRIS"
#define WIFI_PASSWORD       "password"
#define PI_SERVER_HOST      "10.142.185.168"
#define PI_SERVER_PORT      8000
#define TELEMETRY_INTERVAL_MS 3000

// --- Physical Sensor & Actuator Pins (ESP32 DevKit) ---
#define PIN_SOIL_MOISTURE   34   // ADC1_CH6 (input-only, safe with Wi-Fi)
#define PIN_SERVO_1         13   // Canal 1 gate servo (50Hz PWM)
#define PIN_STATUS_LED      2    // Built-in LED

// Optional future hardware pins (when real sensors are attached)
#define PIN_WATER_LEVEL     35   // ADC1_CH7
#define PIN_PH_ANALOG       32   // ADC1_CH4
#define PIN_RS485_RX        16
#define PIN_RS485_TX        17
#define PIN_RS485_DE_RE     4

// --- Soil Moisture Calibration (Capacitive v1.2/v2.0 12-bit ADC: 0..4095) ---
// Measure raw ADC in dry air and submerged in water, then update these values.
#define SOIL_RAW_DRY        3300
#define SOIL_RAW_WET        1350

// --- Servo 1 (Canal 1 Gate) Angles ---
#define SERVO1_CLOSED_ANGLE 0
#define SERVO1_OPEN_ANGLE   90

// --- Simulation Flags (Per design brief: Water Level, pH, NPK are simulated) ---
#define SIMULATE_SOIL_IF_FLOATING true
#define SIMULATE_WATER_LEVEL      true
#define SIMULATE_PH               true
#define SIMULATE_NPK              true

// Enable mirrored framed serial output ($AGRI|<json>|<crc>) for USB Serial link
#define ENABLE_USB_SERIAL_FRAMES  true
