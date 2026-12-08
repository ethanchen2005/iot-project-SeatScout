/**
 * SeatScout sensing node
 * ESP32-S3 + LD2410C radar (UART) + BH1750 light (I2C) + DHT11 temperature/humidity
 * Decides PRESENT / ABSENT on the board and publishes it over MQTT.
 */

#include <WiFi.h>     // ESP32 Wi-Fi
#include <Wire.h>     // I2C, used by the BH1750 light sensor
#include <MQTT.h>     // "MQTT" by Joel Gaehwiler
#include <DHT.h>      // "DHT sensor library" by Adafruit
#include "config.h"   // Wi-Fi and broker settings: copy config.example.h -> config.h

// --- PINS (ESP32-S3 DevKit) ---
constexpr int PIN_RADAR_RX = 18;  // ESP32 RX <- radar TX
constexpr int PIN_RADAR_TX = 17;  // ESP32 TX -> radar RX
constexpr int PIN_SDA = 8;        // BH1750 SDA
constexpr int PIN_SCL = 9;        // BH1750 SCL
constexpr int PIN_DHT = 4;        // DHT11 data
constexpr uint8_t BH1750_ADDR = 0x23;  // ADDR pin to GND

// --- SETTINGS ---
// Seat zone: radar targets further away than this are not at this seat
// (chosen in docs/calibration_protocol.md).
constexpr uint16_t SEAT_RANGE_CM = 150;

// Presence logic: one vote per second, then the state must stay stable
// for a while before it changes.
constexpr uint32_t VOTE_MS = 1000;            // one majority vote per second
constexpr uint32_t SIT_CONFIRM_MS = 2000;     // 2 s of "someone there" -> PRESENT
constexpr uint32_t LEAVE_CONFIRM_MS = 20000;  // 20 s of "no one" -> ABSENT (chosen from labelled data)

// Network
constexpr uint32_t REPORT_MS = 5000;      // telemetry every 5 s
constexpr uint32_t MQTT_RETRY_MS = 2000;  // wait between broker connection attempts

// --- STATE ---
enum Presence : uint8_t { UNKNOWN, PRESENT, ABSENT };
const char *PRESENCE_TEXT[] = {"UNKNOWN", "PRESENT", "ABSENT"};

// Hardware and network objects
HardwareSerial radar(1);   // UART1 for the LD2410C
DHT dht(PIN_DHT, DHT11);
WiFiClient wifiClient;
MQTTClient mqtt(512);      // 512 B buffer, enough for one telemetry message
const String topicBase = String("siot/library/") + NODE_ID;

// Message identity: (node, bootId, seq) is unique, so the recorder can drop duplicates
uint32_t bootId = 0;       // random number chosen at power-up
uint32_t seq = 0;          // counts every message sent

// Presence decision
Presence presence = UNKNOWN;
bool targetNow = false;    // result of the latest vote
uint32_t targetSince = 0;  // when that result last changed
uint32_t absentSince = 0;  // when the person was last seen

// Counters for the current 1 s vote
uint32_t voteFrames = 0;   // radar frames this second
uint32_t voteHits = 0;     // frames with a target in the seat zone

// Timers (millis)
uint32_t lastVoteAt = 0;
uint32_t lastReportAt = 0;
uint32_t lastMqttTry = 0;

// Radar sums over one 5 s report; divided by frames to get averages
struct RadarWindow {
  uint32_t frames, hits;
  float moveCm, moveEnergy;    // moving target: distance and signal strength
  float stillCm, stillEnergy;  // still target: distance and signal strength
  float detectCm;              // detection distance
};
RadarWindow window;

// --- JSON HELPERS ---
// Number as JSON text; a failed reading (NaN) becomes null
String jsonNumber(float value, int digits = 1) {
  return isnan(value) ? "null" : String(value, digits);
}

// One ,"key":value pair
String jsonField(const char *key, const String &value) {
  return String(",\"") + key + "\":" + value;
}

// Seconds since the person was last seen (0 unless ABSENT)
uint32_t absentSeconds() {
  return presence == ABSENT ? (millis() - absentSince) / 1000 : 0;
}

// Fields shared by telemetry and events.
// No calendar date: the recorder adds day and time of day when a message arrives.
String messageHeader() {
  String json = String("{\"node\":\"") + NODE_ID + "\"";
  json += jsonField("boot", String(bootId));
  json += jsonField("seq", String(seq++));
  json += jsonField("uptime_s", String(millis() / 1000));
  json += jsonField("presence", String("\"") + PRESENCE_TEXT[presence] + "\"");
  json += jsonField("absent_s", String(absentSeconds()));
  return json;
}

// --- PRESENCE ---
// Event message: sent once on every state change
void publishEvent() {
  String json = messageHeader() + "}";
  mqtt.publish(topicBase + "/event", json, false, 1);  // QoS 1
  Serial.println("EVENT " + json);
}

// Change state and tell the recorder
void setPresence(Presence next) {
  presence = next;
  absentSince = targetSince;  // absence counts from when the person was last seen
  publishEvent();
}

// Called once per second with the vote result.
// Switch only when the new result has held for the confirmation time.
void updatePresence(bool target) {
  uint32_t now = millis();
  if (target != targetNow) {
    targetNow = target;
    targetSince = now;
  }

  Presence next = target ? PRESENT : ABSENT;
  uint32_t holdMs = target ? SIT_CONFIRM_MS : LEAVE_CONFIRM_MS;
  if (next != presence && now - targetSince >= holdMs) setPresence(next);
}

// End of a 1 s vote: "someone there" if more than half the frames had a target.
// This removes single false frames.
void finishVote() {
  if (voteFrames > 0) updatePresence(voteHits * 2 > voteFrames);
  voteFrames = 0;
  voteHits = 0;
}

// --- RADAR (LD2410C) ---
// The radar sends about 10 report frames per second:
// F4 F3 F2 F1 | length (2 bytes) | data | F8 F7 F6 F5
const uint8_t FRAME_HEAD[4] = {0xF4, 0xF3, 0xF2, 0xF1};
uint8_t frame[64];     // bytes of the frame being received
size_t framePos = 0;   // how many bytes received so far

// Little-endian 16-bit number
uint16_t readU16(const uint8_t *bytes) {
  return bytes[0] | (bytes[1] << 8);
}

// Is this distance inside the seat zone?
bool inSeat(uint16_t distanceCm) {
  return distanceCm <= SEAT_RANGE_CM;
}

// Add one frame to the 5 s report and to the current vote
void addToWindow(bool target, uint16_t moveCm, uint8_t moveEnergy,
                 uint16_t stillCm, uint8_t stillEnergy, uint16_t detectCm) {
  window.frames++;
  window.hits += target;
  window.moveCm += moveCm;
  window.moveEnergy += moveEnergy;
  window.stillCm += stillCm;
  window.stillEnergy += stillEnergy;
  window.detectCm += detectCm;

  voteFrames++;
  voteHits += target;
}

// Decode one complete frame.
// data: type, 0xAA, state, move cm (2), move energy, still cm (2), still energy, detect cm (2), ...
void handleRadarData(const uint8_t *data) {
  if (data[1] != 0xAA) return;  // not a target report

  uint8_t state = data[2];      // bit 0 = moving target, bit 1 = still target
  uint16_t moveCm = readU16(data + 3);
  uint16_t stillCm = readU16(data + 6);

  // Only targets inside the seat zone count, so people nearby are ignored
  bool moving = (state & 1) && inSeat(moveCm);
  bool still = (state & 2) && inSeat(stillCm);

  addToWindow(moving || still, moveCm, data[5], stillCm, data[8], readU16(data + 9));
}

// Look for the 4-byte frame header
void syncHeader(uint8_t b) {
  if (b == FRAME_HEAD[framePos]) framePos++;
  else framePos = (b == FRAME_HEAD[0]) ? 1 : 0;
}

// Feed one byte from the UART; handles the frame once it is complete
void feedRadarByte(uint8_t b) {
  if (framePos < 4) {
    syncHeader(b);
    return;
  }

  frame[framePos++] = b;
  if (framePos < 6) return;  // length not received yet

  uint16_t dataLen = readU16(frame + 4);
  size_t frameSize = 6 + dataLen + 4;
  if (dataLen < 11 || frameSize > sizeof(frame)) {
    framePos = 0;  // bad length, look for the next header
    return;
  }
  if (framePos < frameSize) return;  // frame not complete yet

  if (frame[6 + dataLen] == 0xF8) handleRadarData(frame + 6);  // check the tail
  framePos = 0;
}

// Read everything waiting in the UART buffer (non-blocking)
void readRadar() {
  while (radar.available()) feedRadarByte(radar.read());
}

// --- LIGHT (BH1750) ---
// Put the sensor in continuous high-resolution mode (1 lx, new value every 120 ms)
void startLightSensor() {
  Wire.beginTransmission(BH1750_ADDR);
  Wire.write(0x10);
  Wire.endTransmission();
}

// Latest light level in lux, or NaN if the read fails
float readLux() {
  if (Wire.requestFrom(BH1750_ADDR, (uint8_t)2) != 2) return NAN;
  uint16_t raw = (Wire.read() << 8) | Wire.read();
  return raw / 1.2f;  // datasheet conversion
}

// --- TELEMETRY ---
// Radar averages over the 5 s window (smooths out noise)
String radarJson() {
  float scale = window.frames ? 1.0f / window.frames : NAN;
  String json = jsonField("frames", String(window.frames));
  // Share of frames with a target in the seat zone (0 = never, 1 = always)
  json += jsonField("target_ratio", jsonNumber(window.hits * scale, 2));
  json += jsonField("mov_cm", jsonNumber(window.moveCm * scale));
  json += jsonField("mov_e", jsonNumber(window.moveEnergy * scale));
  json += jsonField("sta_cm", jsonNumber(window.stillCm * scale));
  json += jsonField("sta_e", jsonNumber(window.stillEnergy * scale));
  json += jsonField("det_cm", jsonNumber(window.detectCm * scale));
  return json;
}

// Desk light, temperature and humidity, read once per report.
// A failed read is sent as null.
String climateJson() {
  String json = jsonField("lux", jsonNumber(readLux()));
  json += jsonField("temp_c", jsonNumber(dht.readTemperature()));
  json += jsonField("rh_pct", jsonNumber(dht.readHumidity()));
  return json;
}

// Telemetry message: sent every 5 s to the recorder and the display node
void publishTelemetry() {
  // No radar frames at all: the sensor has stopped, so the state cannot be trusted
  if (window.frames == 0 && presence != UNKNOWN) setPresence(UNKNOWN);

  String json = messageHeader() + radarJson() + climateJson() + "}";
  mqtt.publish(topicBase + "/telemetry", json, false, 1);  // QoS 1
  Serial.println(json);
  window = RadarWindow{};  // start a new window
}

// --- NETWORK ---
// Join Wi-Fi with the settings from config.h
void startWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
#ifdef WIFI_EAP_USER  // 802.1x network (PEAP, username + password)
  WiFi.begin(WIFI_SSID, WPA2_AUTH_PEAP, WIFI_EAP_USER, WIFI_EAP_USER, WIFI_EAP_PASS);
#else                 // normal home network
  WiFi.begin(WIFI_SSID, WIFI_PASS);
#endif
}

// Print Wi-Fi changes once, for debugging over the serial monitor
void logWifiChange() {
  static bool wasUp = false;
  bool up = WiFi.status() == WL_CONNECTED;
  if (up == wasUp) return;

  wasUp = up;
  if (up) Serial.println("WiFi connected, IP " + WiFi.localIP().toString());
  else Serial.println("WiFi disconnected");
}

// Reconnect to the broker when needed.
// Non-blocking, so radar parsing never stops.
void keepConnected() {
  logWifiChange();
  if (mqtt.connected() || WiFi.status() != WL_CONNECTED) return;
  if (millis() - lastMqttTry < MQTT_RETRY_MS) return;

  lastMqttTry = millis();
  bool ok = mqtt.connect(NODE_ID);
  Serial.println(ok ? "MQTT connected" : "MQTT connect failed (broker IP, firewall?)");
}

// Show the settings in use at start-up
void printSettings() {
  Serial.printf("seat_node: seat range %u cm, vote %lu ms, ",
                SEAT_RANGE_CM, (unsigned long)VOTE_MS);
  Serial.printf("PRESENT %lu ms, ABSENT %lu ms, telemetry %lu ms\n",
                (unsigned long)SIT_CONFIRM_MS, (unsigned long)LEAVE_CONFIRM_MS,
                (unsigned long)REPORT_MS);
}

// --- SETUP ---
// Runs once at power-up
void setup() {
  Serial.begin(115200);
  bootId = esp_random();  // new id every power-up
  printSettings();

  // Sensors
  radar.setRxBufferSize(1024);  // room for ~40 frames if the loop is briefly busy
  radar.begin(256000, SERIAL_8N1, PIN_RADAR_RX, PIN_RADAR_TX);  // LD2410C default baud
  dht.begin();
  Wire.begin(PIN_SDA, PIN_SCL);
  startLightSensor();

  // Network
  startWifi();
  mqtt.begin(MQTT_HOST, MQTT_PORT, wifiClient);
}

// --- LOOP ---
void loop() {
  keepConnected();
  mqtt.loop();
  readRadar();  // parse every frame as it arrives

  // Every second: majority vote -> presence state
  if (millis() - lastVoteAt >= VOTE_MS) {
    lastVoteAt = millis();
    finishVote();
  }

  // Every 5 s: telemetry
  if (millis() - lastReportAt >= REPORT_MS) {
    lastReportAt = millis();
    publishTelemetry();
  }
}
