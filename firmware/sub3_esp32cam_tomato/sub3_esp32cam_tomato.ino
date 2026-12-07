#include "esp_camera.h"
#include <WiFi.h>
#include <WiFiUdp.h>
#include <HTTPClient.h>
#include <WebServer.h>
#include <Preferences.h>
#include "esp_wifi.h"
#include "config.h"

#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  #define USE_LEDC_V3 1
#else
  #define USE_LEDC_V3 0
#endif

// Use LEDC channel 2 / timer 1 so we do NOT collide with OV2640 XCLK (timer 0)
static const int SERVO2_CHANNEL = 2;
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
unsigned long lastSnapshotMs = 0;
unsigned long lastWifiAttemptMs = 0;
uint32_t seqCounter = 0;
int servo2Angle = SERVO2_CLOSED_ANGLE;
float lastSoilPct = 62.0f;
bool cameraReady = false;

void setServo2Angle(int angle) {
  angle = constrain(angle, 0, 180);
  servo2Angle = angle;
  uint32_t pulseUs = map(angle, 0, 180, 500, 2400);
  uint32_t duty = (uint32_t)(((uint64_t)pulseUs * 65535ULL) / 20000ULL);
#if USE_LEDC_V3
  ledcWrite(PIN_SERVO_2, duty);
#else
  ledcWrite(SERVO2_CHANNEL, duty);
#endif
}

bool initCamera() {
  camera_config_t cfg;
  cfg.ledc_channel = LEDC_CHANNEL_0;
  cfg.ledc_timer = LEDC_TIMER_0;
  cfg.pin_d0 = Y2_GPIO_NUM;
  cfg.pin_d1 = Y3_GPIO_NUM;
  cfg.pin_d2 = Y4_GPIO_NUM;
  cfg.pin_d3 = Y5_GPIO_NUM;
  cfg.pin_d4 = Y6_GPIO_NUM;
  cfg.pin_d5 = Y7_GPIO_NUM;
  cfg.pin_d6 = Y8_GPIO_NUM;
  cfg.pin_d7 = Y9_GPIO_NUM;
  cfg.pin_xclk = XCLK_GPIO_NUM;
  cfg.pin_pclk = PCLK_GPIO_NUM;
  cfg.pin_vsync = VSYNC_GPIO_NUM;
  cfg.pin_href = HREF_GPIO_NUM;
  cfg.pin_sccb_sda = SIOD_GPIO_NUM;
  cfg.pin_sccb_scl = SIOC_GPIO_NUM;
  cfg.pin_pwdn = PWDN_GPIO_NUM;
  cfg.pin_reset = RESET_GPIO_NUM;
  cfg.xclk_freq_hz = 10000000;
  cfg.pixel_format = PIXFORMAT_JPEG;
  cfg.grab_mode = CAMERA_GRAB_LATEST;

  // 480x320 / 640x480 balanced JPEG size (~12-18KB) for fast Wi-Fi upload & RPi 3B+ 1GB RAM
  if (psramFound()) {
    cfg.frame_size = FRAMESIZE_VGA;
    cfg.jpeg_quality = 18;
    cfg.fb_count = 2;
    cfg.fb_location = CAMERA_FB_IN_PSRAM;
  } else {
    cfg.frame_size = FRAMESIZE_QVGA;
    cfg.jpeg_quality = 16;
    cfg.fb_count = 1;
    cfg.fb_location = CAMERA_FB_IN_DRAM;
  }

  esp_err_t err = esp_camera_init(&cfg);
  if (err != ESP_OK) {
    Serial.printf("[SUB3] Camera init failed: 0x%x\n", err);
    return false;
  }
  Serial.printf("[SUB3] OV2640 Camera initialized (PSRAM=%s)\n", psramFound() ? "yes" : "no");
  return true;
}

float readSoilMoisturePct() {
#if SOIL_MODE == 0
  // Digital comparator output: LOW typically indicates wet soil on LM393 modules
  int digitalState = digitalRead(PIN_SOIL_MOISTURE);
  lastSoilPct = (digitalState == LOW) ? 72.0f : 32.0f;
  return lastSoilPct;
#else
  // Timed ADC2 read: momentarily pause Wi-Fi so ADC2 works cleanly
  esp_wifi_stop();
  delay(10);
  int raw = analogRead(PIN_SOIL_MOISTURE);
  esp_wifi_start();
  WiFi.begin(wifiSsid.c_str(), wifiPass.c_str());
  float pct = 100.0f * (float)(3300 - raw) / (float)(3300 - 1350);
  lastSoilPct = constrain(pct, 0.0f, 100.0f);
  return lastSoilPct;
#endif
}

void applyCommandText(const String& body) {
  if (body.indexOf("\"servo_2\"") < 0) return;

  int angle = servo2Angle;
  if (body.indexOf("\"open\"") >= 0) {
    angle = SERVO2_OPEN_ANGLE;
  } else if (body.indexOf("\"close\"") >= 0 || body.indexOf("\"closed\"") >= 0) {
    angle = SERVO2_CLOSED_ANGLE;
  }
  int idx = body.indexOf("\"angle\":");
  if (idx >= 0) {
    int parsed = body.substring(idx + 8).toInt();
    if (parsed >= 0 && parsed <= 180) {
      angle = parsed;
    }
  }
  setServo2Angle(angle);
  Serial.printf("[SUB3] Servo 2 -> %d deg\n", servo2Angle);
}

void handleCapture() {
  if (!cameraReady) {
    localServer.send(503, "text/plain", "Camera not initialized");
    return;
  }
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) {
    localServer.send(500, "text/plain", "Capture failed");
    return;
  }
  localServer.sendHeader("Content-Disposition", "inline; filename=tomato.jpg");
  localServer.setContentLength(fb->len);
  localServer.send(200, "image/jpeg", "");
  WiFiClient client = localServer.client();
  client.write(fb->buf, fb->len);
  esp_camera_fb_return(fb);
}

void handleCmd() {
  if (localServer.hasArg("plain")) {
    applyCommandText(localServer.arg("plain"));
  }
  char resp[96];
  snprintf(resp, sizeof(resp), "{\"ok\":true,\"servo_2\":%d,\"state\":\"%s\"}",
           servo2Angle, servo2Angle > 15 ? "open" : "closed");
  localServer.send(200, "application/json", resp);
}

void handleSetServer() {
  if (localServer.hasArg("host")) {
    serverHost = localServer.arg("host");
    serverHost.trim();
    prefs.putString("host", serverHost);
    Serial.printf("[SUB3] Server host updated -> %s\n", serverHost.c_str());
  }
  char resp[128];
  snprintf(resp, sizeof(resp), "{\"ok\":true,\"server_host\":\"%s\",\"port\":%d}",
           serverHost.c_str(), PI_SERVER_PORT);
  localServer.send(200, "application/json", resp);
}

void handleStatus() {
  char resp[200];
  snprintf(resp, sizeof(resp),
           "{\"station_id\":\"%s\",\"crop\":\"%s\",\"ip\":\"%s\",\"server_host\":\"%s\",\"camera_ready\":%s,\"servo_2\":%d}",
           STATION_ID, STATION_CROP, WiFi.localIP().toString().c_str(),
           serverHost.c_str(), cameraReady ? "true" : "false", servo2Angle);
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
  Serial.printf("[SUB3] Connecting to Wi-Fi '%s'...\n", wifiSsid.c_str());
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
    Serial.printf("[SUB3] Wi-Fi connected! ESP32-CAM IP: %s | Gateway: %s | Target Server: %s:%d\n",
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
      Serial.printf("[SUB3] Auto-discovered Raspberry Pi Main Station -> %s\n", serverHost.c_str());
    }
  }
  return true;
}

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(50);
  delay(200);
  Serial.println("\n[SUB3] AgriproPlus Sub Station 3 (Tomato / ESP32-CAM) booting...");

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

#if SOIL_MODE == 0
  pinMode(PIN_SOIL_MOISTURE, INPUT_PULLUP);
#endif

  cameraReady = initCamera();

#if USE_LEDC_V3
  ledcAttachChannel(PIN_SERVO_2, SERVO_FREQ_HZ, SERVO_RES_BITS, SERVO2_CHANNEL);
#else
  ledcSetup(SERVO2_CHANNEL, SERVO_FREQ_HZ, SERVO_RES_BITS);
  ledcAttachPin(PIN_SERVO_2, SERVO2_CHANNEL);
#endif
  setServo2Angle(SERVO2_CLOSED_ANGLE);

  ensureWifi(true);
  localServer.on("/capture", HTTP_GET, handleCapture);
  localServer.on("/cmd", HTTP_POST, handleCmd);
  localServer.on("/set_server", HTTP_ANY, handleSetServer);
  localServer.on("/status", HTTP_GET, handleStatus);
  localServer.begin();
}

void sendTelemetry() {
  seqCounter++;
  float soilPct = readSoilMoisturePct();
  float t = millis() / 1000.0f;
  float nVal = SIMULATE_NPK ? (46.0f + sin(t / 16.0f) * 2.5f) : 0.0f;
  float pVal = SIMULATE_NPK ? (34.0f + cos(t / 20.0f) * 2.0f) : 0.0f;
  float kVal = SIMULATE_NPK ? (49.0f + sin(t / 23.0f) * 3.0f) : 0.0f;

  String ipStr = (WiFi.status() == WL_CONNECTED) ? WiFi.localIP().toString() : "0.0.0.0";
  const char* servoState = (servo2Angle > 15) ? "open" : "closed";

  char payload[560];
  int len = snprintf(
    payload, sizeof(payload),
    "{\"station_id\":\"%s\",\"controller\":\"%s\",\"crop\":\"%s\","
    "\"seq\":%lu,\"uptime_ms\":%lu,\"ip\":\"%s\","
    "\"camera_ready\":%s,"
    "\"sensors\":{"
      "\"soil_moisture\":{\"value\":%.1f,\"unit\":\"%%\",\"status\":\"ok\",\"simulated\":false},"
      "\"nitrogen\":{\"value\":%.1f,\"unit\":\"mg/kg\",\"status\":\"ok\",\"simulated\":%s},"
      "\"phosphorus\":{\"value\":%.1f,\"unit\":\"mg/kg\",\"status\":\"ok\",\"simulated\":%s},"
      "\"potassium\":{\"value\":%.1f,\"unit\":\"mg/kg\",\"status\":\"ok\",\"simulated\":%s}"
    "},"
    "\"actuators\":{\"servo_2\":{\"angle\":%d,\"state\":\"%s\"}}}",
    STATION_ID, CONTROLLER_NAME, STATION_CROP,
    (unsigned long)seqCounter, millis(), ipStr.c_str(),
    cameraReady ? "true" : "false",
    soilPct,
    nVal, SIMULATE_NPK ? "true" : "false",
    pVal, SIMULATE_NPK ? "true" : "false",
    kVal, SIMULATE_NPK ? "true" : "false",
    servo2Angle, servoState
  );

  if (WiFi.status() == WL_CONNECTED && len > 0) {
    HTTPClient http;
    String url = String("http://") + serverHost + ":" + String(PI_SERVER_PORT) + "/api/nodes/telemetry";
    http.begin(url);
    http.setConnectTimeout(1500);
    http.setTimeout(1800);
    http.addHeader("Content-Type", "application/json");
    int code = http.POST((uint8_t*)payload, len);
    if (code == 200) {
      applyCommandText(http.getString());
    }
    Serial.printf("[SUB3] Telemetry seq=%lu -> HTTP %d (%s)\n", (unsigned long)seqCounter, code, serverHost.c_str());
    http.end();
  } else {
    Serial.printf("[SUB3] Offline telemetry seq=%lu soil=%.1f%%\n", (unsigned long)seqCounter, soilPct);
  }
}

void uploadCameraSnapshot() {
  if (!cameraReady || WiFi.status() != WL_CONNECTED) return;
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) return;

  HTTPClient http;
  String url = String("http://") + serverHost + ":" + String(PI_SERVER_PORT) + "/api/vision/upload/sub3";
  http.begin(url);
  http.setConnectTimeout(1500);
  http.setTimeout(3500);
  http.addHeader("Content-Type", "image/jpeg");
  int code = http.POST(fb->buf, fb->len);
  Serial.printf("[SUB3] Snapshot upload (%u bytes) -> HTTP %d\n", (unsigned int)fb->len, code);
  http.end();
  esp_camera_fb_return(fb);
  yield();
}

void handleSerialCommands() {
  if (!Serial.available()) return;
  String cmd = Serial.readStringUntil('\n');
  cmd.trim();
  if (cmd.startsWith("SET_HOST ")) {
    serverHost = cmd.substring(9);
    serverHost.trim();
    prefs.putString("host", serverHost);
    Serial.printf("[SUB3] Saved target server host -> %s\n", serverHost.c_str());
  } else if (cmd.startsWith("SET_WIFI ")) {
    int comma = cmd.indexOf(',', 9);
    if (comma > 9) {
      wifiSsid = cmd.substring(9, comma);
      wifiPass = cmd.substring(comma + 1);
      wifiSsid.trim();
      wifiPass.trim();
      prefs.putString("ssid", wifiSsid);
      prefs.putString("pass", wifiPass);
      Serial.printf("[SUB3] Saved Wi-Fi -> '%s'. Reconnecting...\n", wifiSsid.c_str());
      WiFi.disconnect(true);
      ensureWifi(true);
    }
  } else if (cmd == "RESET_CONFIG") {
    prefs.clear();
    Serial.println("[SUB3] Cleared saved NVS config; rebooting to config.h defaults.");
    ESP.restart();
  } else if (cmd == "STATUS") {
    Serial.printf("[SUB3] IP=%s Server=%s:%d Cam=%s Servo2=%d\n",
                  WiFi.localIP().toString().c_str(), serverHost.c_str(), PI_SERVER_PORT,
                  cameraReady ? "OK" : "FAIL", servo2Angle);
  }
}

void loop() {
  localServer.handleClient();
  while (pollUdpDiscovery()) { yield(); }
  handleSerialCommands();

  if (millis() - lastTelemetryMs >= TELEMETRY_INTERVAL_MS) {
    lastTelemetryMs = millis();
    ensureWifi();
    sendTelemetry();
  }

  if (millis() - lastSnapshotMs >= SNAPSHOT_UPLOAD_MS) {
    lastSnapshotMs = millis();
    uploadCameraSnapshot();
  }
}
