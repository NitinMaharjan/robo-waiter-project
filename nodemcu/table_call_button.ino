/*
  NodeMCU table-call button.
  Set TABLE_ID to 1 or 2.
*/

#if defined(ESP8266)
#include <ESP8266WiFi.h>
#include <ESP8266HTTPClient.h>
#elif defined(ESP32)
#include <WiFi.h>
#include <HTTPClient.h>
#else
#error "Use ESP8266 or ESP32"
#endif

const char* WIFI_SSID = "YOUR_WIFI";
const char* WIFI_PASSWORD = "YOUR_PASSWORD";
const char* SERVER_URL = "http://192.168.1.100:5000";  // TODO: set backend IP
const int TABLE_ID = 1;                                   // change to 2 for table 2
const int BUTTON_PIN = D2;                                // TODO: confirm your board pin
const int LED_PIN = LED_BUILTIN;
const unsigned long COOLDOWN_MS = 10000;

bool lastButtonState = HIGH;
unsigned long lastSentMs = 0;

void connectWifi() {
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
  }
}

void sendCall() {
  if (WiFi.status() != WL_CONNECTED) connectWifi();
  HTTPClient http;
  String url = String(SERVER_URL) + "/api/call/table/" + String(TABLE_ID);
  http.begin(url);
  int code = http.POST("");
  if (code > 0) {
    digitalWrite(LED_PIN, LOW);
    delay(200);
    digitalWrite(LED_PIN, HIGH);
  }
  http.end();
}

void setup() {
  pinMode(BUTTON_PIN, INPUT_PULLUP);
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, HIGH);
  connectWifi();
}

void loop() {
  bool currentState = digitalRead(BUTTON_PIN);
  if (lastButtonState == HIGH && currentState == LOW) {
    unsigned long now = millis();
    if (now - lastSentMs > COOLDOWN_MS) {
      sendCall();
      lastSentMs = now;
    }
  }
  lastButtonState = currentState;
  delay(30);
}
