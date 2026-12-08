// Copy this file to config.h (same folder) and fill in your values.
// config.h is ignored by git so credentials are never pushed.
#pragma once

#define WIFI_SSID "your-network-name"
#define WIFI_PASS "your-wifi-password"

// WPA2-Enterprise (802.1x) network only: uncomment and fill in; WIFI_PASS is then ignored.
// #define WIFI_EAP_USER "your-username"
// #define WIFI_EAP_PASS "your-password"

#define MQTT_HOST "192.168.1.10"  // IP of the local computer running Mosquitto
#define MQTT_PORT 1883

#define NODE_ID "seat01"           // topics: siot/library/<NODE_ID>/telemetry and /event
