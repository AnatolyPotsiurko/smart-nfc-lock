#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <Wire.h>
#include <Adafruit_PN532.h>

// Wi-Fi
const char* WIFI_SSID = "YOUR_WIFI_NAME";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// Django backend. Your PC IPv4 is currently 192.168.1.12.
// Start Django with: python myproject\manage.py runserver 0.0.0.0:8000
const char* API_URL = "http://192.168.1.12:8000/api/access-check/";
const char* DEVICE_ID = "LOCK_001";

// PN532 I2C pins for ESP32. Set PN532 board switches to I2C mode.
const int I2C_SDA_PIN = 21;
const int I2C_SCL_PIN = 22;
const int PN532_IRQ_PIN = 4;
const int PN532_RESET_PIN = 5;

Adafruit_PN532 nfc(PN532_IRQ_PIN, PN532_RESET_PIN, &Wire);

String uidToHex(const uint8_t* uid, uint8_t uidLength) {
  String value = "";
  for (uint8_t i = 0; i < uidLength; i++) {
    if (uid[i] < 0x10) {
      value += "0";
    }
    value += String(uid[i], HEX);
  }
  value.toUpperCase();
  return value;
}

void connectWiFi() {
  if (WiFi.status() == WL_CONNECTED) {
    return;
  }

  Serial.print("Connecting to Wi-Fi");
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  while (WiFi.status() != WL_CONNECTED) {
    Serial.print(".");
    delay(500);
  }

  Serial.println();
  Serial.print("ESP32 IP: ");
  Serial.println(WiFi.localIP());
}

bool checkAccess(String uid) {
  connectWiFi();

  HTTPClient http;
  http.begin(API_URL);
  http.addHeader("Content-Type", "application/json");

  StaticJsonDocument<256> request;
  request["uid"] = uid;
  request["device_id"] = DEVICE_ID;

  String body;
  serializeJson(request, body);

  Serial.print("POST ");
  Serial.println(API_URL);
  Serial.println(body);

  int statusCode = http.POST(body);
  String responseBody = http.getString();
  http.end();

  Serial.print("HTTP status: ");
  Serial.println(statusCode);
  Serial.println(responseBody);

  if (statusCode != 200) {
    return false;
  }

  StaticJsonDocument<512> response;
  DeserializationError error = deserializeJson(response, responseBody);
  if (error) {
    Serial.print("JSON error: ");
    Serial.println(error.c_str());
    return false;
  }

  bool allowed = response["allowed"] | false;

  if (allowed) {
    Serial.println("ACCESS ALLOWED");
  } else {
    Serial.print("Access denied: ");
    Serial.println((const char*)response["reason"]);
  }

  return allowed;
}

void setup() {
  Serial.begin(115200);
  delay(1000);

  Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);
  connectWiFi();

  nfc.begin();
  uint32_t versionData = nfc.getFirmwareVersion();
  if (!versionData) {
    Serial.println("PN532 not found. Check wiring and I2C mode.");
    while (true) {
      delay(1000);
    }
  }

  Serial.print("PN532 firmware: ");
  Serial.print((versionData >> 16) & 0xFF, DEC);
  Serial.print(".");
  Serial.println((versionData >> 8) & 0xFF, DEC);

  nfc.SAMConfig();
  Serial.println("Ready. Tap NFC card.");
}

void loop() {
  uint8_t uid[7];
  uint8_t uidLength = 0;

  bool success = nfc.readPassiveTargetID(
    PN532_MIFARE_ISO14443A,
    uid,
    &uidLength,
    1000
  );

  if (success) {
    String uidHex = uidToHex(uid, uidLength);
    Serial.print("Card UID: ");
    Serial.println(uidHex);

    checkAccess(uidHex);
    delay(1500);
  }

  if (WiFi.status() != WL_CONNECTED) {
    connectWiFi();
  }
}
