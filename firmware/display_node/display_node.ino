/**
 * SeatScout display node
 * ESP32-C3 + SSD1306 128x64 OLED next to the desk.
 * Shows the seat status from the sensing node's telemetry, and NO DATA when reports stop.
 * Screen layout and icons are in oled_ui.h.
 */

#include <WiFi.h>               // ESP32 Wi-Fi
#include <Wire.h>               // I2C for the OLED
#include <MQTT.h>               // "MQTT" by Joel Gaehwiler
#include <Adafruit_SSD1306.h>   // OLED driver (needs Adafruit GFX)
#include "config.h"             // Wi-Fi and broker settings: copy config.example.h -> config.h
#include "oled_ui.h"            // what each screen looks like

// --- PINS ---
constexpr int PIN_SDA = 6;  // free GPIOs on the ESP32-C3 (no strapping, USB or LED pins)
constexpr int PIN_SCL = 7;
constexpr uint8_t OLED_ADDR = 0x3C;

// --- SETTINGS ---
constexpr uint32_t STALE_MS = 15000;       // no report for 15 s (3 missed) -> NO DATA
constexpr uint32_t PULSE_MS = 400;         // report dot stays on this long
constexpr uint32_t SLIDE_MS = 240;         // length of the status change animation
constexpr uint32_t DRAW_MS = 100;          // redraw at 10 Hz so the timer ticks smoothly
constexpr uint32_t WIFI_RETRY_MS = 15000;  // re-join Wi-Fi if still down after this long
constexpr uint32_t MQTT_RETRY_MS = 2000;   // wait between broker connection attempts

// --- GLOBALS ---
Adafruit_SSD1306 oled(128, 64, &Wire, -1);  // -1: no reset pin
WiFiClient wifiClient;
MQTTClient mqtt(512);
const String topic = String("siot/library/") + SEAT_ID + "/telemetry";  // telemetry only

// Latest report from the sensing node
String presence = "UNKNOWN";
uint32_t absentSec = 0;    // seconds empty, as sent by the node
float lux = NAN;           // NaN = no reading
float tempC = NAN;
float humidity = NAN;
bool hasReport = false;    // false until the first report arrives
uint32_t lastReportAt = 0;

// Timers (millis)
uint32_t lastDrawAt = 0;
uint32_t lastWifiTry = 0;
uint32_t lastMqttTry = 0;

// Status currently on screen, used to start the slide-in when it changes
ui::Status shownStatus = ui::NO_DATA;

// --- JSON PARSING ---
// Value of a flat JSON key as text ("" if missing or null).
// The telemetry is a flat object, so a full JSON library is not needed.
String jsonValue(const String &json, const char *key) {
  String pattern = String("\"") + key + "\":";
  int start = json.indexOf(pattern);
  if (start < 0) return "";
  start += pattern.length();

  // The value ends at the next comma or closing brace
  int end = start;
  while (end < (int)json.length() && json[end] != ',' && json[end] != '}') end++;

  String value = json.substring(start, end);
  value.replace("\"", "");  // strip quotes from text values
  return value == "null" ? "" : value;
}

// Text -> number; empty text (missing or null) -> NaN
float toNumber(const String &text) {
  return text.length() ? text.toFloat() : NAN;
}

// Called by the MQTT library for every telemetry message
void onMessage(String &msgTopic, String &payload) {
  presence = jsonValue(payload, "presence");
  absentSec = jsonValue(payload, "absent_s").toInt();
  lux = toNumber(jsonValue(payload, "lux"));
  tempC = toNumber(jsonValue(payload, "temp_c"));
  humidity = toNumber(jsonValue(payload, "rh_pct"));
  lastReportAt = millis();
  hasReport = true;
}

// --- SCREEN CONTENT ---
bool wifiUp() {
  return WiFi.status() == WL_CONNECTED;
}

// Wi-Fi and broker both connected
bool online() {
  return wifiUp() && mqtt.connected();
}

// Milliseconds since the last report
uint32_t reportAge() {
  return millis() - lastReportAt;
}

// The timer keeps counting between the 5 s reports, so the screen ticks every second
uint32_t secondsAway() {
  if (presence != "ABSENT") return absentSec;
  return absentSec + reportAge() / 1000;
}

// Shown under NO DATA so the user knows what is wrong
const char *noDataReason() {
  if (!wifiUp()) return "no Wi-Fi";
  if (!mqtt.connected()) return "no broker";
  if (!hasReport) return "waiting...";
  return "sensor silent";
}

// Collect everything the screen needs
ui::Screen buildScreen() {
  // A report only counts while it is recent, so an old "no one" is never shown
  bool fresh = online() && hasReport && reportAge() < STALE_MS;
  uint32_t away = secondsAway();

  ui::Screen screen;
  screen.seat = SEAT_ID;
  screen.status = ui::statusOf(presence.c_str(), away, fresh);
  screen.awaySec = away;
  screen.lux = lux;
  screen.tempC = tempC;
  screen.humidity = humidity;
  screen.reason = noDataReason();
  screen.online = online();
  screen.pulse = hasReport && reportAge() < PULSE_MS;  // flash the dot on each report
  return screen;
}

// --- DRAWING ---
// Slide the new status in from the right (ease-out), so a passer-by notices the change
void slideIn(const ui::Screen &screen) {
  uint32_t start = millis();
  for (uint32_t t = 0; t < SLIDE_MS; t = millis() - start) {
    float progress = (float)t / SLIDE_MS;                     // 0 -> 1
    int offset = lroundf(14 * (1 - ui::easeOut(progress)));  // 14 px -> 0 px
    ui::draw(oled, screen, offset);
    oled.display();
  }
}

// Redraw the whole screen
void draw() {
  ui::Screen screen = buildScreen();
  if (screen.status != shownStatus) {
    shownStatus = screen.status;
    slideIn(screen);
  }
  ui::draw(oled, screen);
  oled.display();
}

// --- NETWORK ---
// Join Wi-Fi.
// Auto-reconnect does not always recover an 802.1x link, so this is repeated while Wi-Fi is down.
void startWifi() {
  lastWifiTry = millis();
  // Last status: 1 = SSID not found, 4 = rejected, 6 = disconnected
  Serial.printf("Wi-Fi join (last status %d)\n", WiFi.status());
  WiFi.disconnect();
#ifdef WIFI_EAP_USER  // 802.1x network (PEAP, username + password)
  WiFi.begin(WIFI_SSID, WPA2_AUTH_PEAP, WIFI_EAP_USER, WIFI_EAP_USER, WIFI_EAP_PASS);
#else                 // normal home network
  WiFi.begin(WIFI_SSID, WIFI_PASS);
#endif
  // The C3 mini board's small antenna cannot join inside the case at full power
  WiFi.setTxPower(WIFI_POWER_8_5dBm);
}

// Connect to the broker and subscribe to this seat's telemetry
void connectMqtt() {
  lastMqttTry = millis();
  String clientId = String("display-") + SEAT_ID;
  if (mqtt.connect(clientId.c_str())) mqtt.subscribe(topic, 1);  // QoS 1
}

// Retry Wi-Fi and broker when needed (non-blocking)
void keepConnected() {
  if (!wifiUp() && millis() - lastWifiTry >= WIFI_RETRY_MS) startWifi();
  if (mqtt.connected() || !wifiUp()) return;
  if (millis() - lastMqttTry >= MQTT_RETRY_MS) connectMqtt();
}

// --- SETUP ---
// Runs once at power-up
void setup() {
  Serial.begin(115200);

  // Screen
  Wire.begin(PIN_SDA, PIN_SCL);
  Wire.setClock(400000);  // fast I2C: a full frame in ~25 ms keeps the slide-in smooth
  oled.begin(SSD1306_SWITCHCAPVCC, OLED_ADDR);

  // Network
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  startWifi();
  mqtt.begin(MQTT_HOST, MQTT_PORT, wifiClient);
  mqtt.onMessage(onMessage);

  draw();  // show NO DATA until the first report
}

// --- LOOP ---
void loop() {
  keepConnected();
  mqtt.loop();  // receives messages and calls onMessage()

  if (millis() - lastDrawAt >= DRAW_MS) {
    lastDrawAt = millis();
    draw();
  }
}
