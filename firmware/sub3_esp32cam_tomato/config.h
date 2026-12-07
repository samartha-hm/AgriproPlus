#pragma once

// ============================================================================
// AgriproPlus - Sub Station 3 (Crop: Tomato, Controller: AI-Thinker ESP32-CAM)
// ============================================================================

#define STATION_ID            "sub3"
#define STATION_CROP          "Tomato"
#define CONTROLLER_NAME       "ESP32-CAM"

// --- Wi-Fi & Main Station (Raspberry Pi 3B+ or Dev PC) ---
#define WIFI_SSID             "CHRIS"
#define WIFI_PASSWORD         "password"
#define PI_SERVER_HOST        "10.142.185.168"
#define PI_SERVER_PORT        8000
#define TELEMETRY_INTERVAL_MS 4000
#define SNAPSHOT_UPLOAD_MS    15000

// --- Soil Moisture Mode on ESP32-CAM ---
// 0 = Digital DO input on GPIO 13 (recommended when Wi-Fi is active 24/7)
// 1 = Timed ADC2 read on GPIO 13 (briefly pauses Wi-Fi every 15s for analog read)
#define SOIL_MODE             0
#define PIN_SOIL_MOISTURE     13   // Safe SD_D3 pin when SD_MMC is unused

// --- Servo 2 (Canal 2 Gate) ---
// Do NOT use GPIO 12 (boot flash voltage strapping pin). GPIO 14 is safe.
#define PIN_SERVO_2           14
#define SERVO2_CLOSED_ANGLE   0
#define SERVO2_OPEN_ANGLE     90

// --- Simulated NPK Flag ---
#define SIMULATE_NPK          true

// --- AI-Thinker ESP32-CAM OV2640 Pin Definition ---
#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27
#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22
