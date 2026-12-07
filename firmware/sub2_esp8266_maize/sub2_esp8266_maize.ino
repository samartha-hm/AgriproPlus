#include <ESP8266WiFi.h>
#include <WiFiUdp.h>
#include <ESP8266HTTPClient.h>
#include <ESP8266WebServer.h>
#include <WiFiClient.h>
#include <EEPROM.h>
#include <DHT.h>
#include "config.h"

// Requires "DHT sensor library" by Adafruit in Arduino IDE Library Manager
DHT dht(PIN_DHT, DHT_TYPE);
ESP8266WebServer localServer(80);
WiFiUDP udpBeacon;
static const uint16_t AGRI_DISCOVERY_PORT = 9999;
bool udpListening = false;

static const uint32_t EEPROM_MAGIC = 0x41475232UL; // "AGR2"
struct SavedConfig {
  uint32_t magic;
  char sig[96];
  char ssid[32];
  char pass[64];
  char host[64];
};

String wifiSsid = WIFI_SSID;
String wifiPass = WIFI_PASSWORD;
String serverHost = PI_SERVER_HOST;
unsigned long lastTelemetryMs = 0;
unsigned long lastWifiAttemptMs = 0;
uint32_t seqCounter = 0;

String currentCompileSig() {
  return String(WIFI_SSID) + "|" + String(WIFI_PASSWORD) + "|" + String(PI_SERVER_HOST);
}

void saveConfig() {
  SavedConfig sc;
  memset(&sc, 0, sizeof(sc));
  sc.magic = EEPROM_MAGIC;
  currentCompileSig().substring(0, sizeof(sc.sig) - 1).toCharArray(sc.sig, sizeof(sc.sig));
  wifiSsid.substring(0, sizeof(sc.ssid) - 1).toCharArray(sc.ssid, sizeof(sc.ssid));
  wifiPass.substring(0, sizeof(sc.pass) - 1).toCharArray(sc.pass, sizeof(sc.pass));
  serverHost.substring(0, sizeof(sc.host) - 1).toCharArray(sc.host, sizeof(sc.host));
  EEPROM.put(0, sc);
  EEPROM.commit();
}

void loadSavedConfig() {
  EEPROM.begin(sizeof(SavedConfig));
  SavedConfig sc;
  EEPROM.get(0, sc);
  String sig = currentCompileSig();
  if (sc.magic == EEPROM_MAGIC && String(sc.sig) == sig && sc.host[0] != '\0') {
    sc.ssid[sizeof(sc.ssid) - 1] = '\0';
    sc.pass[sizeof(sc.pass) - 1] = '\0';
    sc.host[sizeof(sc.host) - 1] = '\0';
    wifiSsid = String(sc.ssid);
    wifiPass = String(sc.pass);
    serverHost = String(sc.host);
  } else {
    wifiSsid = WIFI_SSID;
    wifiPass = WIFI_PASSWORD;
    serverHost = PI_SERVER_HOST;
    saveConfig();
  }
}

float readSoilMoisturePct(bool* outSimulated, const char** outStatus) {
  long sum = 0;
  for (int i = 0; i < 8; i++) {
    sum += analogRead(PIN_SOIL_MOISTURE);
    delay(2);
  }
  int raw = (int)(sum / 8);

  if (raw <= 5 || raw >= 1018) {
    if (SIMULATE_SOIL_IF_FLOATING) {
      *outSimulated = true;
      *outStatus = "ok";
      return 58.0f + sin(millis() / 18000.0f) * 3.0f;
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

void handleSetServer() {
  if (localServer.hasArg("host")) {
    serverHost = localServer.arg("host");
    serverHost.trim();
    saveConfig();
    Serial.printf("[SUB2] Server host updated -> %s\n", serverHost.c_str());
  }
  char resp[128];
  snprintf(resp, sizeof(resp), "{\"ok\":true,\"server_host\":\"%s\",\"port\":%d}",
           serverHost.c_str(), PI_SERVER_PORT);
  localServer.send(200, "application/json", resp);
}

void handleStatus() {
  char resp[200];
  snprintf(resp, sizeof(resp),
           "{\"station_id\":\"%s\",\"crop\":\"%s\",\"ip\":\"%s\",\"server_host\":\"%s\",\"uptime_ms\":%lu}",
           STATION_ID, STATION_CROP, WiFi.localIP().toString().c_str(),
           serverHost.c_str(), millis());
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
  WiFi.setSleepMode(WIFI_NONE_SLEEP);
  Serial.printf("[SUB2] Connecting to Wi-Fi '%s'...\n", wifiSsid.c_str());
  WiFi.begin(wifiSsid.c_str(), wifiPass.c_str());

  if (waitAtBoot) {
    unsigned long start = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - start < 4500) {
      delay(100);
      yield();
    }
  }
  if (WiFi.status() == WL_CONNECTED) {
    startUdpBeacon();
    Serial.printf("[SUB2] Wi-Fi connected! ESP8266 IP: %s | Gateway: %s | Target Server: %s:%d\n",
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
      saveConfig();
      Serial.printf("[SUB2] Auto-discovered Raspberry Pi Main Station -> %s\n", serverHost.c_str());
    }
  }
  return true;
}

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(50);
  delay(200);
  Serial.println("\n[SUB2] AgriproPlus Sub Station 2 (Maize / ESP8266-12E) booting...");

  loadSavedConfig();
  pinMode(PIN_STATUS_LED, OUTPUT);
  digitalWrite(PIN_STATUS_LED, HIGH); // Active LOW off
  dht.begin();
  ensureWifi(true);

  localServer.on("/set_server", HTTP_ANY, handleSetServer);
  localServer.on("/status", HTTP_GET, handleStatus);
  localServer.begin();
}

void sendTelemetry() {
  seqCounter++;
  bool soilSim = false;
  const char* soilStatus = "ok";
  float soilPct = readSoilMoisturePct(&soilSim, &soilStatus);

  float airTemp = dht.readTemperature();
  float humidity = dht.readHumidity();
  const char* dhtStatus = "ok";
  bool dhtSim = false;
  if (isnan(airTemp) || isnan(humidity)) {
    if (SIMULATE_DHT_IF_DISCONNECTED) {
      dhtSim = true;
      float t = millis() / 1000.0f;
      airTemp = 29.3f + sin(t / 25.0f) * 0.9f;
      humidity = 63.0f + cos(t / 20.0f) * 2.5f;
    } else {
      dhtStatus = "fault";
      airTemp = 0.0f;
      humidity = 0.0f;
    }
  }

  float t = millis() / 1000.0f;
  float nVal = SIMULATE_NPK ? (48.0f + sin(t / 17.0f) * 3.0f) : 0.0f;
  float pVal = SIMULATE_NPK ? (29.0f + cos(t / 21.0f) * 2.0f) : 0.0f;
  float kVal = SIMULATE_NPK ? (41.0f + sin(t / 24.0f) * 2.5f) : 0.0f;

  String ipStr = (WiFi.status() == WL_CONNECTED) ? WiFi.localIP().toString() : "0.0.0.0";

  char payload[640];
  int len = snprintf(
    payload, sizeof(payload),
    "{\"station_id\":\"%s\",\"controller\":\"%s\",\"crop\":\"%s\","
    "\"seq\":%lu,\"uptime_ms\":%lu,\"ip\":\"%s\","
    "\"sensors\":{"
      "\"soil_moisture\":{\"value\":%.1f,\"unit\":\"%%\",\"status\":\"%s\",\"simulated\":%s},"
      "\"air_temp\":{\"value\":%.1f,\"unit\":\"C\",\"status\":\"%s\",\"simulated\":%s},"
      "\"humidity\":{\"value\":%.1f,\"unit\":\"%%\",\"status\":\"%s\",\"simulated\":%s},"
      "\"nitrogen\":{\"value\":%.1f,\"unit\":\"mg/kg\",\"status\":\"ok\",\"simulated\":%s},"
      "\"phosphorus\":{\"value\":%.1f,\"unit\":\"mg/kg\",\"status\":\"ok\",\"simulated\":%s},"
      "\"potassium\":{\"value\":%.1f,\"unit\":\"mg/kg\",\"status\":\"ok\",\"simulated\":%s}"
    "},\"actuators\":{}}",
    STATION_ID, CONTROLLER_NAME, STATION_CROP,
    (unsigned long)seqCounter, millis(), ipStr.c_str(),
    soilPct, soilStatus, soilSim ? "true" : "false",
    airTemp, dhtStatus, dhtSim ? "true" : "false",
    humidity, dhtStatus, dhtSim ? "true" : "false",
    nVal, SIMULATE_NPK ? "true" : "false",
    pVal, SIMULATE_NPK ? "true" : "false",
    kVal, SIMULATE_NPK ? "true" : "false"
  );

  if (WiFi.status() == WL_CONNECTED && len > 0) {
    WiFiClient client;
    client.setTimeout(1800);
    HTTPClient http;
    String url = String("http://") + serverHost + ":" + String(PI_SERVER_PORT) + "/api/nodes/telemetry";
    if (http.begin(client, url)) {
      http.setTimeout(1800);
      http.addHeader("Content-Type", "application/json");
      int code = http.POST((uint8_t*)payload, len);
      if (code == 200) {
        digitalWrite(PIN_STATUS_LED, LOW);
        delay(20);
        digitalWrite(PIN_STATUS_LED, HIGH);
      }
      Serial.printf("[SUB2] Telemetry seq=%lu -> HTTP %d (%s)\n", (unsigned long)seqCounter, code, serverHost.c_str());
      http.end();
    }
  }
}

void handleSerialCommands() {
  if (!Serial.available()) return;
  String cmd = Serial.readStringUntil('\n');
  cmd.trim();
  if (cmd.startsWith("SET_HOST ")) {
    serverHost = cmd.substring(9);
    serverHost.trim();
    saveConfig();
    Serial.printf("[SUB2] Saved target server host -> %s\n", serverHost.c_str());
  } else if (cmd.startsWith("SET_WIFI ")) {
    int comma = cmd.indexOf(',', 9);
    if (comma > 9) {
      wifiSsid = cmd.substring(9, comma);
      wifiPass = cmd.substring(comma + 1);
      wifiSsid.trim();
      wifiPass.trim();
      saveConfig();
      Serial.printf("[SUB2] Saved Wi-Fi -> '%s'. Reconnecting...\n", wifiSsid.c_str());
      WiFi.disconnect();
      ensureWifi(true);
    }
  } else if (cmd == "RESET_CONFIG") {
    wifiSsid = WIFI_SSID;
    wifiPass = WIFI_PASSWORD;
    serverHost = PI_SERVER_HOST;
    saveConfig();
    Serial.println("[SUB2] Reset config to config.h defaults.");
    ESP.restart();
  } else if (cmd == "STATUS") {
    Serial.printf("[SUB2] IP=%s Server=%s:%d\n",
                  WiFi.localIP().toString().c_str(), serverHost.c_str(), PI_SERVER_PORT);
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
}
