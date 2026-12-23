"""Measure application RTT from Python publish to matching ESP32 ACK (QoS 0)."""
import json
import threading
import time
import uuid


class Indicator:
    def __init__(self, cfg):
        import paho.mqtt.client as mqtt
        self.mqtt = mqtt
        self.cfg = cfg["mqtt"]
        base = f"face-research/{self.cfg['group_id']}/{self.cfg['node_id']}"
        self.cmd, self.ack = base + "/cmd", base + "/ack"
        self.ready, self.done = threading.Event(), threading.Event()
        self.lock = threading.Lock()
        self.pending = None
        self.received = None
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="research-" + uuid.uuid4().hex[:12], protocol=mqtt.MQTTv311)
        self.client.on_connect = self.on_connect
        self.client.on_subscribe = self.on_subscribe
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message
        if self.cfg["username"]:
            self.client.username_pw_set(self.cfg["username"], self.cfg["password"])

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if not reason_code.is_failure:
            client.subscribe(self.ack, qos=0)

    def on_subscribe(self, client, userdata, mid, reason_codes, properties):
        if reason_codes and not any(c.is_failure for c in reason_codes):
            self.ready.set()

    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.ready.clear()

    def on_message(self, client, userdata, msg):
        received_at = time.perf_counter_ns()
        if msg.topic != self.ack or msg.retain:
            return
        try:
            data = json.loads(msg.payload.decode())
        except (ValueError, UnicodeError):
            return
        if not isinstance(data, dict):
            return
        with self.lock:
            if self.pending and self.received is None and (data.get("event_id"), data.get("state")) == self.pending:
                self.received = received_at
                self.done.set()

    def __enter__(self):
        self.client.connect(self.cfg["host"], int(self.cfg["port"]), keepalive=30)
        self.client.loop_start()
        if not self.ready.wait(10):
            self.__exit__(None, None, None)
            raise RuntimeError("Broker / subscription ACK tidak siap")
        return self

    def __exit__(self, *args):
        self.client.disconnect()
        self.client.loop_stop()

    def send(self, state):
        event = uuid.uuid4().hex
        if not self.ready.is_set():
            return event, "disconnected", None
        with self.lock:
            self.pending = (event, state)
            self.received = None
            self.done.clear()
        payload = json.dumps({"event_id": event, "state": state}, separators=(",", ":"))
        started = time.perf_counter_ns()
        result = self.client.publish(self.cmd, payload, qos=0, retain=False)
        if result.rc != self.mqtt.MQTT_ERR_SUCCESS:
            with self.lock:
                self.pending = None
            return event, "publish_error", None
        self.done.wait(float(self.cfg["ack_timeout_s"]))
        with self.lock:
            received = self.received
            self.pending = None
        if received is None or received - started > float(self.cfg["ack_timeout_s"]) * 1e9:
            return event, "timeout", None
        return event, "ack", (received-started)/1e6
