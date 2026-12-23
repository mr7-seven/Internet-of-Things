#pragma once
#include <stdint.h>

namespace Config {
constexpr char WIFI_SSID[] = "GANTI_SSID";
constexpr char WIFI_PASSWORD[] = "GANTI_PASSWORD";
// IP komputer yang menjalankan broker; jangan gunakan localhost di ESP32.
constexpr char MQTT_HOST[] = "192.168.1.10";
constexpr unsigned short MQTT_PORT = 1883;
constexpr char MQTT_USER[] = "";
constexpr char MQTT_PASSWORD[] = "";
constexpr char CMD_TOPIC[] = "face-research/research-01/indicator-01/cmd";
constexpr char ACK_TOPIC[] = "face-research/research-01/indicator-01/ack";
constexpr int RED = 25, YELLOW = 26, GREEN = 27, BUZZER = 33;
constexpr uint32_t BUZZER_ON_MS = 200;
constexpr uint32_t WIFI_RETRY_MS = 15000;
constexpr uint32_t MQTT_RETRY_MS = 3000;
constexpr uint32_t MQTT_CONNECT_TIMEOUT_MS = 10000;
constexpr uint16_t MQTT_KEEPALIVE_S = 15;
}
