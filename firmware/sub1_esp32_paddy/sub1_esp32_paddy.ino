#include <WiFi.h>
#include <WiFiUdp.h>
#include <HTTPClient.h>
#include <WebServer.h>
#include <Preferences.h>
#include "config.h"

#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  #define USE_LEDC_V3 1
#else
  #define USE_LEDC_V3 0
#endif

// PWM configuration for Servo 1 (50 Hz, 16-bit resolution)
static const int SERVO_CHANNEL = 0;
static const int SERVO_FREQ_HZ = 50;
static const int SERVO_RES_BITS = 16;

WebServer localServer(80);
Preferences prefs;
WiFiUDP udpBeacon;
static const uint16_t AGRI_DISCOVERY_PORT = 9999;
bool udpListening = false;
String wifiSsid = WIFI_SSID;
String wifiPass = WIFI_PASSWORD;
String serverHost = PI_SERVER_HOST;
unsigned long lastTelemetryMs = 0;
unsigned long lastWifiAttemptMs = 0;
uint32_t seqCounter = 0;
int servo1Angle = SERVO1_CLOSED_ANGLE;

// ----------------------------------------------------------------------------
// CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF) matching Python Main Station
// ----------------------------------------------------------------------------
uint16_t crc16_ccitt(const char* data, size_t len) {
  uint16_t crc = 0xFFFF;
  for (size_t i = 0; i < len; i++) {
    crc ^= ((uint16_t)(uint8_t)data[i]) << 8;
    for (int b = 0; b < 8; b++) {
      if (crc & 0x8000) {
        crc = (crc << 1) ^ 0x1021;
      } else {
        crc <<= 1;
      }
    }
  }
  return crc;
}

void setServo1Angle(int angle) {
  angle = constrain(angle, 0, 180);
  servo1Angle = angle;
  // Standard servo pulse: 500 us (0 deg) to 2400 us (180 deg) in 20,000 us period
  uint32_t pulseUs = map(angle, 0, 180, 500, 2400);
  uint32_t duty = (uint32_t)(((uint64_t)pulseUs * 65535ULL) / 20000ULL);
#if USE_LEDC_V3
  ledcWrite(PIN_SERVO_1, duty);
#else
  ledcWrite(SERVO_CHANNEL, duty);
#endif
}

float readSoilMoisturePct(bool* outSimulated, const char** outStatus) {
  long sum = 0;
  for (int i = 0; i < 8; i++) {
    sum += analogRead(PIN_SOIL_MOISTURE);
    delay(2);
  }
  int raw = (int)(sum / 8);

  // Detect disconnected/floating or shorted ADC input
  if (raw <= 20 || raw >= 4085) {
    if (SIMULATE_SOIL_IF_FLOATING) {
      *outSimulated = true;
      *outStatus = "ok";
      return 74.0f + sin(millis() / 15000.0f) * 3.5f;
    }
    *outSimulated = false;
    *outStatus = "fault";
    return 0.0f;
  }

  *outSimulated = false;
  *outStatus = "ok";
  float pct = 100.0f * (float)(SOIL_RAW_DRY - raw) / (float)(SOIL_RAW_DRY - SOIL_RAW_WET);
  return constrain(pct, 0.0f, 100.0f);
}

void applyCommandText(const String& body) {
  if (body.indexOf("\"servo_1\"") < 0) return;

  int angle = servo1Angle;
  if (body.indexOf("\"open\"") >= 0) {
    angle = SERVO1_OPEN_ANGLE;
  } else if (body.indexOf("\"close\"") >= 0 || body.indexOf("\"closed\"") >= 0) {
    angle = SERVO1_CLOSED_ANGLE;
  }
  int idx = body.indexOf("\"angle\":");
  if (idx >= 0) {
    int parsed = body.substring(idx + 8).toInt();
    if (parsed >= 0 && parsed <= 180) {
      angle = parsed;
    }
  }
  setServo1Angle(angle);
  Serial.printf("[SUB1] Servo 1 -> %d deg\n", servo1Angle);
}

void handleDirectCommand() {
  if (localServer.hasArg("plain")) {
    applyCommandText(localServer.arg("plain"));
  }
  char resp[96];
  snprintf(resp, sizeof(resp), "{\"ok\":true,\"servo_1\":%d,\"state\":\"%s\"}",
           servo1Angle, servo1Angle > 15 ? "open" : "closed");
  localServer.send(200, "application/json", resp);
}

void handleSetServer() {
  if (localServer.hasArg("host")) {
    serverHost = localServer.arg("host");
    serverHost.trim();
    prefs.putString("host", serverHost);
    Serial.printf("[SUB1] Server host updated -> %s\n", serverHost.c_str());
  }
  char resp[128];
  snprintf(resp, sizeof(resp), "{\"ok\":true,\"server_host\":\"%s\",\"port\":%d}",
           serverHost.c_str(), PI_SERVER_PORT);
  localServer.send(200, "application/json", resp);
}

void handleStatus() {
  char resp[200];
  snprintf(resp, sizeof(resp),
           "{\"station_id\":\"%s\",\"crop\":\"%s\",\"ip\":\"%s\",\"server_host\":\"%s\",\"servo_1\":%d,\"uptime_ms\":%lu}",
           STATION_ID, STATION_CROP, WiFi.localIP().toString().c_str(),
           serverHost.c_str(), servo1Angle, millis());
  localServer.send(200, "application/json", resp);
}

void startUdpBeacon() {
  if (WiFi.status() == WL_CONNECTED && !udpListening) {
    udpBeacon.begin(AGRI_DISCOVERY_PORT);
    udpListening = true;
    udpBeacon.beginPacket(IPAddress(255, 255, 255, 255), AGRI_DISCOVERY_PORT);
    udpBeacon.print("AGRI_WHO_IS_MAIN");
    udpBeacon.endPacket();
  }
}

void ensureWifi(bool waitAtBoot = false) {
  if (WiFi.status() == WL_CONNECTED) {
    startUdpBeacon();
    return;
  }
  udpListening = false;
  unsigned long now = millis();
  if (!waitAtBoot && lastWifiAttemptMs != 0 && (now - lastWifiAttemptMs) < 15000UL) {
    return;
  }
  lastWifiAttemptMs = now;
  WiFi.mode(WIFI_STA);
  WiFi.persistent(false);
  WiFi.setAutoReconnect(true);
  WiFi.setSleep(false);
  Serial.printf("[SUB1] Connecting to Wi-Fi '%s'...\n", wifiSsid.c_str());
  WiFi.begin(wifiSsid.c_str(), wifiPass.c_str());

  if (waitAtBoot) {
    unsigned long start = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - start < 4000) {
      delay(100);
      yield();
    }
  }
  if (WiFi.status() == WL_CONNECTED) {
    startUdpBeacon();
    Serial.printf("[SUB1] Wi-Fi connected! ESP32 IP: %s | Gateway: %s | Target Server: %s:%d\n",
                  WiFi.localIP().toString().c_str(),
                  WiFi.gatewayIP().toString().c_str(),
                  serverHost.c_str(),
                  PI_SERVER_PORT);
  }
}

bool pollUdpDiscovery() {
  if (WiFi.status() != WL_CONNECTED) {
    udpListening = false;
    return false;
  }
  startUdpBeacon();
  int pktSize = udpBeacon.parsePacket();
  if (pktSize <= 0) return false;
  char buf[64];
  int len = udpBeacon.read(buf, sizeof(buf) - 1);
  if (len <= 0) return false;
  buf[len] = '\0';
  String msg(buf);
  msg.trim();
  if (msg.startsWith("AGRI_MAIN|")) {
    String discovered = udpBeacon.remoteIP().toString();
    if (discovered.length() >= 7 && discovered != "0.0.0.0" && discovered != serverHost) {
      serverHost = discovered;
      prefs.putString("host", serverHost);
      Serial.printf("[SUB1] Auto-discovered Raspberry Pi Main Station -> %s\n", serverHost.c_str());
    }
  }
  return true;
}

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(50);
  delay(200);
  Serial.println("\n[SUB1] AgriproPlus Sub Station 1 (Paddy / ESP32) booting...");

  prefs.begin("agri", false);
  String compileSig = String(WIFI_SSID) + "|" + String(WIFI_PASSWORD) + "|" + String(PI_SERVER_HOST);
  if (prefs.getString("sig", "") != compileSig) {
    prefs.putString("sig", compileSig);
    prefs.putString("ssid", WIFI_SSID);
    prefs.putString("pass", WIFI_PASSWORD);
    prefs.putString("host", PI_SERVER_HOST);
  }
  wifiSsid = prefs.getString("ssid", WIFI_SSID);
  wifiPass = prefs.getString("pass", WIFI_PASSWORD);
  serverHost = prefs.getString("host", PI_SERVER_HOST);

  pinMode(PIN_STATUS_LED, OUTPUT);
  digitalWrite(PIN_STATUS_LED, LOW);

#if USE_LEDC_V3
  ledcAttach(PIN_SERVO_1, SERVO_FREQ_HZ, SERVO_RES_BITS);
#else
  ledcSetup(SERVO_CHANNEL, SERVO_FREQ_HZ, SERVO_RES_BITS);
  ledcAttachPin(PIN_SERVO_1, SERVO_CHANNEL);
#endif
  setServo1Angle(SERVO1_CLOSED_ANGLE);

  ensureWifi(true);
  localServer.on("/cmd", HTTP_POST, handleDirectCommand);
  localServer.on("/set_server", HTTP_ANY, handleSetServer);
  localServer.on("/status", HTTP_GET, handleStatus);
  localServer.begin();
}

void sendTelemetry() {
  seqCounter++;
  bool soilSim = false;
  const char* soilStatus = "ok";
  float soilPct = readSoilMoisturePct(&soilSim, &soilStatus);

  // Simulated sensors per design brief (Water Level, pH, NPK)
  float t = millis() / 1000.0f;
  float waterLevelCm = SIMULATE_WATER_LEVEL ? (5.8f + sin(t / 12.0f) * 0.8f) : 0.0f;
  float phVal        = SIMULATE_PH ? (6.4f + cos(t / 20.0f) * 0.2f) : 0.0f;
  float nVal         = SIMULATE_NPK ? (52.0f + sin(t / 18.0f) * 3.0f) : 0.0f;
  float pVal         = SIMULATE_NPK ? (31.0f + cos(t / 22.0f) * 2.0f) : 0.0f;
  float kVal         = SIMULATE_NPK ? (44.0f + sin(t / 25.0f) * 2.5f) : 0.0f;

  String ipStr = (WiFi.status() == WL_CONNECTED) ? WiFi.localIP().toString() : "0.0.0.0";
  const char* servoState = (servo1Angle > 15) ? "open" : "closed";

  char payload[640];
  int len = snprintf(
    payload, sizeof(payload),
    "{\"station_id\":\"%s\",\"controller\":\"%s\",\"crop\":\"%s\","
    "\"seq\":%lu,\"uptime_ms\":%lu,\"ip\":\"%s\","
    "\"sensors\":{"
      "\"soil_moisture\":{\"value\":%.1f,\"unit\":\"%%\",\"status\":\"%s\",\"simulated\":%s},"
      "\"water_level\":{\"value\":%.1f,\"unit\":\"cm\",\"status\":\"ok\",\"simulated\":%s},"
      "\"ph\":{\"value\":%.2f,\"unit\":\"pH\",\"status\":\"ok\",\"simulated\":%s},"
      "\"nitrogen\":{\"value\":%.1f,\"unit\":\"mg/kg\",\"status\":\"ok\",\"simulated\":%s},"
      "\"phosphorus\":{\"value\":%.1f,\"unit\":\"mg/kg\",\"status\":\"ok\",\"simulated\":%s},"
      "\"potassium\":{\"value\":%.1f,\"unit\":\"mg/kg\",\"status\":\"ok\",\"simulated\":%s}"
    "},"
    "\"actuators\":{\"servo_1\":{\"angle\":%d,\"state\":\"%s\"}}}",
    STATION_ID, CONTROLLER_NAME, STATION_CROP,
    (unsigned long)seqCounter, millis(), ipStr.c_str(),
    soilPct, soilStatus, soilSim ? "true" : "false",
    waterLevelCm, SIMULATE_WATER_LEVEL ? "true" : "false",
    phVal, SIMULATE_PH ? "true" : "false",
    nVal, SIMULATE_NPK ? "true" : "false",
    pVal, SIMULATE_NPK ? "true" : "false",
    kVal, SIMULATE_NPK ? "true" : "false",
    servo1Angle, servoState
  );

  if (ENABLE_USB_SERIAL_FRAMES && len > 0) {
    uint16_t crc = crc16_ccitt(payload, (size_t)len);
    Serial.printf("$AGRI|%s|%04X\n", payload, crc);
  }

  if (WiFi.status() == WL_CONNECTED) {
    HTTPClient http;
    String url = String("http://") + serverHost + ":" + String(PI_SERVER_PORT) + "/api/nodes/telemetry";
    http.begin(url);
    http.setConnectTimeout(1500);
    http.setTimeout(1800);
    http.addHeader("Content-Type", "application/json");
    int code = http.POST((uint8_t*)payload, len);
    if (code == 200) {
      digitalWrite(PIN_STATUS_LED, HIGH);
      String resp = http.getString();
      applyCommandText(resp);
      digitalWrite(PIN_STATUS_LED, LOW);
    }
    Serial.printf("[SUB1] Telemetry seq=%lu -> HTTP %d (%s)\n", (unsigned long)seqCounter, code, serverHost.c_str());
    http.end();
  }
}

void loop() {
  localServer.handleClient();
  while (pollUdpDiscovery()) { yield(); }

  if (Serial.available()) {
    String line = Serial.readStringUntil('\n');
    line.trim();
    if (line.startsWith("SET_HOST ")) {
      serverHost = line.substring(9);
      serverHost.trim();
      prefs.putString("host", serverHost);
      Serial.printf("[SUB1] Saved target server host -> %s\n", serverHost.c_str());
    } else if (line.startsWith("SET_WIFI ")) {
      int comma = line.indexOf(',', 9);
      if (comma > 9) {
        wifiSsid = line.substring(9, comma);
        wifiPass = line.substring(comma + 1);
        wifiSsid.trim();
        wifiPass.trim();
        prefs.putString("ssid", wifiSsid);
        prefs.putString("pass", wifiPass);
        Serial.printf("[SUB1] Saved Wi-Fi -> '%s'. Reconnecting...\n", wifiSsid.c_str());
        WiFi.disconnect(true);
        ensureWifi(true);
      }
    } else if (line == "RESET_CONFIG") {
      prefs.clear();
      Serial.println("[SUB1] Cleared saved NVS config; rebooting to config.h defaults.");
      ESP.restart();
    } else if (line == "STATUS") {
      Serial.printf("[SUB1] IP=%s Server=%s:%d Servo1=%d\n",
                    WiFi.localIP().toString().c_str(), serverHost.c_str(), PI_SERVER_PORT, servo1Angle);
    } else if (line.length() > 0) {
      applyCommandText(line);
    }
  }

  if (millis() - lastTelemetryMs >= TELEMETRY_INTERVAL_MS) {
    lastTelemetryMs = millis();
    ensureWifi();
    sendTelemetry();
  }
}
