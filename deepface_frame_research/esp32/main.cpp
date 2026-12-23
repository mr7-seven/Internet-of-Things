#include <Arduino.h>
#include <WiFi.h>
#include <AsyncMqttClient.h>
#include <ArduinoJson.h>
#include <esp_system.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <atomic>
#include <cstring>
#include "app_config.h"

namespace {
enum class FaceState : uint8_t { Idle, Recognized, Unknown };
enum class LinkState : uint32_t { Down, Connecting, Subscribing, Ready, Closing };
struct Command {
  char eventId[33];
  FaceState state;
  uint32_t generation;
};

AsyncMqttClient mqtt;
QueueHandle_t commands = nullptr;
std::atomic<LinkState> link{LinkState::Down};
std::atomic<uint32_t> generation{0};
char clientId[40];
char previousId[33] = {};
FaceState previousState = FaceState::Idle;
uint32_t lastWifi = 0, lastMqtt = 0, connectStarted = 0;
uint32_t beepStarted = 0;
bool beepActive = false;
bool wifiWasUp = false;

// MQTT callbacks may receive fragmented messages. Only parse complete,
// bounded payloads. GPIO changes and buzzer timing belong to loop().
char rx[256];
size_t rxUsed = 0, rxTotal = 0;
uint32_t rxGeneration = 0;
bool rxValid = false;

const char* stateName(FaceState state) {
  switch (state) {
    case FaceState::Recognized: return "recognized";
    case FaceState::Unknown: return "unknown";
    default: return "idle";
  }
}

void indicate(FaceState state) {
  digitalWrite(Config::RED, LOW);
  digitalWrite(Config::YELLOW, LOW);
  digitalWrite(Config::GREEN, LOW);
  switch (state) {
    case FaceState::Recognized: digitalWrite(Config::GREEN, HIGH); break;
    case FaceState::Unknown: digitalWrite(Config::RED, HIGH); break;
    default: digitalWrite(Config::YELLOW, HIGH); break;
  }
  if (state != previousState) {
    beepActive = state == FaceState::Unknown;
    digitalWrite(Config::BUZZER, beepActive ? HIGH : LOW);
    if (beepActive) beepStarted = millis();
  }
  previousState = state;
}

void resetIndicator() {
  indicate(FaceState::Idle);
  digitalWrite(Config::BUZZER, LOW);
  beepActive = false;
  previousId[0] = '\0';
}

void onConnect(bool sessionPresent) {
  (void)sessionPresent;
  LinkState expected = LinkState::Connecting;
  if (WiFi.status() != WL_CONNECTED ||
      !link.compare_exchange_strong(expected, LinkState::Subscribing)) {
    link.store(LinkState::Closing);
    mqtt.disconnect(true);
    return;
  }
  if (mqtt.subscribe(Config::CMD_TOPIC, 0) == 0) {
    link.store(LinkState::Closing);
    mqtt.disconnect(true);
  }
}

void onSubscribe(uint16_t packetId, uint8_t qos) {
  (void)packetId;
  if (link.load() != LinkState::Subscribing) return;
  if (qos != 0) {
    link.store(LinkState::Closing);
    mqtt.disconnect(true);
    return;
  }
  LinkState expected = LinkState::Subscribing;
  link.compare_exchange_strong(expected, LinkState::Ready);
}

void onDisconnect(AsyncMqttClientDisconnectReason reason) {
  (void)reason;
  rxValid = false;
  generation.fetch_add(1);
  link.store(LinkState::Down);
}

void onMessage(char* topic, char* payload,
               AsyncMqttClientMessageProperties properties,
               size_t len, size_t index, size_t total) {
  if (index == 0) {
    rxUsed = 0;
    rxTotal = total;
    rxGeneration = generation.load();
    rxValid = topic && strcmp(topic, Config::CMD_TOPIC) == 0 &&
              !properties.retain && link.load() == LinkState::Ready &&
              total > 0 && total <= sizeof(rx);
  }
  if (!rxValid || total != rxTotal || index != rxUsed ||
      index > total || len > total - index || rxGeneration != generation.load()) {
    rxValid = false;
    return;
  }
  memcpy(rx + index, payload, len);
  rxUsed += len;
  if (rxUsed != rxTotal) return;
  rxValid = false;

  JsonDocument doc;
  if (deserializeJson(doc, rx, rxTotal)) return;
  const char* event = doc["event_id"].as<const char*>();
  const char* state = doc["state"].as<const char*>();
  if (!event || strlen(event) != 32 || !state) return;
  for (size_t i = 0; i < 32; ++i) {
    const char c = event[i];
    if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') ||
          (c >= 'A' && c <= 'F'))) return;
  }

  Command cmd{};
  memcpy(cmd.eventId, event, 32);
  cmd.generation = rxGeneration;
  if (strcmp(state, "recognized") == 0) cmd.state = FaceState::Recognized;
  else if (strcmp(state, "unknown") == 0) cmd.state = FaceState::Unknown;
  else if (strcmp(state, "idle") == 0) cmd.state = FaceState::Idle;
  else return;
  // A full queue results in no ACK; Python records an ACK timeout.
  xQueueSend(commands, &cmd, 0);
}

void applyCommand(const Command& cmd) {
  if (link.load() != LinkState::Ready || cmd.generation != generation.load()) return;
  if (strcmp(cmd.eventId, previousId) == 0) {
    if (cmd.state != previousState) return;
  } else {
    if (cmd.state != previousState) indicate(cmd.state);
    memcpy(previousId, cmd.eventId, sizeof(previousId));
  }
  // ACK after GPIO update, without waiting for the buzzer to finish.
  JsonDocument ack;
  ack["event_id"] = cmd.eventId;
  ack["state"] = stateName(cmd.state);
  char text[128];
  const size_t length = serializeJson(ack, text, sizeof(text));
  if (link.load() == LinkState::Ready && cmd.generation == generation.load()) {
    mqtt.publish(Config::ACK_TOPIC, 0, false, text, length);
  }
}

void closeConnection() {
  LinkState old = link.load();
  while (old != LinkState::Down && old != LinkState::Closing) {
    if (link.compare_exchange_weak(old, LinkState::Closing)) {
      mqtt.disconnect(true);
      return;
    }
  }
}
} // namespace

void setup() {
  Serial.begin(115200);
  pinMode(Config::RED, OUTPUT);
  pinMode(Config::YELLOW, OUTPUT);
  pinMode(Config::GREEN, OUTPUT);
  pinMode(Config::BUZZER, OUTPUT);
  resetIndicator();
  commands = xQueueCreate(8, sizeof(Command));
  if (!commands) {
    Serial.println("[ERROR] MQTT command queue allocation failed");
    return;
  }

  snprintf(clientId, sizeof(clientId), "face-ind-%08lx", (unsigned long)esp_random());
  mqtt.setServer(Config::MQTT_HOST, Config::MQTT_PORT);
  mqtt.setClientId(clientId);
  mqtt.setCleanSession(true);
  mqtt.setKeepAlive(Config::MQTT_KEEPALIVE_S);
  if (strlen(Config::MQTT_USER)) mqtt.setCredentials(Config::MQTT_USER, Config::MQTT_PASSWORD);
  mqtt.onConnect(onConnect);
  mqtt.onSubscribe(onSubscribe);
  mqtt.onDisconnect(onDisconnect);
  mqtt.onMessage(onMessage);

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(Config::WIFI_SSID, Config::WIFI_PASSWORD);
  lastWifi = millis();
}

void loop() {
  if (!commands) return;
  const uint32_t now = millis();
  if (beepActive && now - beepStarted >= Config::BUZZER_ON_MS) {
    digitalWrite(Config::BUZZER, LOW);
    beepActive = false;
  }

  const bool wifiUp = WiFi.status() == WL_CONNECTED;
  static LinkState reported = LinkState::Down;
  static uint32_t seenGeneration = 0;
  if (!wifiUp) {
    if (wifiWasUp) {
      wifiWasUp = false;
      closeConnection();
      resetIndicator();
      Serial.println("[WiFi] Disconnected");
    }
    // Avoid restarting WiFi while STA is already connecting.
    if (WiFi.status() == WL_CONNECT_FAILED && now - lastWifi >= Config::WIFI_RETRY_MS) {
      lastWifi = now;
      WiFi.reconnect();
    }
  } else {
    if (!wifiWasUp) {
      wifiWasUp = true;
      lastMqtt = now - Config::MQTT_RETRY_MS;
      Serial.print("[WiFi] Connected: ");
      Serial.println(WiFi.localIP());
    }
    const auto current = link.load();
    if (current == LinkState::Down && now - lastMqtt >= Config::MQTT_RETRY_MS) {
      lastMqtt = now;
      connectStarted = now;
      link.store(LinkState::Connecting);
      mqtt.connect();
    } else if ((current == LinkState::Connecting || current == LinkState::Subscribing) &&
               now - connectStarted >= Config::MQTT_CONNECT_TIMEOUT_MS) {
      closeConnection();
      lastMqtt = now;
    }
  }

  const auto current = link.load();
  const auto epoch = generation.load();
  if (epoch != seenGeneration) {
    seenGeneration = epoch;
    resetIndicator();
  }
  if (current != reported) {
    if (current == LinkState::Ready) Serial.println("[MQTT] Connected and subscribed");
    if (current == LinkState::Down) Serial.println("[MQTT] Disconnected");
    reported = current;
  }
  if (!wifiUp || current != LinkState::Ready) {
    if (previousState != FaceState::Idle || previousId[0]) resetIndicator();
  }

  Command cmd;
  for (unsigned i = 0; i < 8 && xQueueReceive(commands, &cmd, 0) == pdTRUE; ++i) {
    if (wifiUp && link.load() == LinkState::Ready) applyCommand(cmd);
  }
}
