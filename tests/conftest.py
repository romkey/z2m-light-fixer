"""A simulated Zigbee2MQTT behind a fake paho client, so tests need no network."""

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.reasoncodes import ReasonCode

PREFIX = "zigbee2mqtt/bridge/"
VARIABLES = (
    "MQTT_HOST",
    "MQTT_PORT",
    "MQTT_USERNAME",
    "MQTT_PASSWORD",
    "Z2M_BASE_TOPIC",
)


class Zigbee2MQTT:
    """Keeps groups like the real one, and fails in the ways it does."""

    def __init__(self) -> None:
        self.devices: dict[str, str] = {}  # address -> name
        self.groups: dict[str, list[str]] = {}  # name -> member addresses
        self.requests: list[tuple[str, dict[str, Any]]] = []
        self.unpowered: set[str] = set()
        self.broken_groups: set[str] = set()
        # Ways the connection itself can go wrong.
        self.connect_error: OSError | None = None
        self.connect_reason = "Success"
        self.publishes_state = True
        self.answers = True
        self.drops_after: int | None = None
        self.raw_devices: bytes | None = None
        # What the tool connected with.
        self.login: tuple[str | None, str | None] | None = None
        self.address: tuple[str, int] | None = None
        self.closed = False

    def add_devices(self, *names: str) -> None:
        for name in names:
            self.devices[f"0x{len(self.devices):016x}"] = name

    def address_of(self, name: str) -> str:
        return next(a for a, n in self.devices.items() if n == name)

    def members(self, group: str) -> list[str]:
        return sorted(self.devices[a] for a in self.groups[group])

    def handle(self, action: str, request: dict[str, Any]) -> str | None:
        """Carry out a request; returns the error message if it fails."""
        if action == "group/add":
            name = request["friendly_name"]
            if name in self.groups or name in self.broken_groups:
                return f"friendly_name '{name}' is already in use"
            self.groups[name] = []
            return None
        group, device = request["group"], request["device"]
        if group not in self.groups:
            return f"Group '{group}' does not exist"
        if device in self.unpowered:
            return "Failed to add to group (Delivery failed)"
        if action == "group/members/add":
            self.groups[group].append(device)
        else:
            assert action == "group/members/remove"
            assert request["endpoint"] == 11
            self.groups[group].remove(device)
        return None


class FakeClient:
    """The parts of paho's Client the tool uses. Any: paho's callbacks are loose."""

    z2m: Zigbee2MQTT
    on_connect: Any
    on_disconnect: Any
    on_message: Any

    def __init__(self, *args: object) -> None: ...

    def username_pw_set(self, username: str | None, password: str | None) -> None:
        self.z2m.login = (username, password)

    def connect(self, host: str, port: int) -> None:
        if self.z2m.connect_error:
            raise self.z2m.connect_error
        self.z2m.address = (host, port)

    def loop_start(self) -> None:
        reason = ReasonCode(PacketTypes.CONNACK, self.z2m.connect_reason)
        self.on_connect(self, None, None, reason, None)

    def loop_stop(self) -> None:
        self.z2m.closed = True

    def disconnect(self) -> None:
        self._disconnected("Normal disconnection")

    def _disconnected(self, why: str) -> None:
        reason = ReasonCode(PacketTypes.DISCONNECT, why)
        self.on_disconnect(self, None, None, reason, None)

    def _deliver(self, topic: str, payload: bytes) -> None:
        message = SimpleNamespace(topic=PREFIX + topic, payload=payload)
        self.on_message(self, None, message)

    def subscribe(self, topic: str, qos: int) -> None:
        z2m = self.z2m
        if not z2m.publishes_state or not topic.startswith(PREFIX):
            return
        if topic == f"{PREFIX}devices":
            devices = [
                {"ieee_address": a, "friendly_name": n} for a, n in z2m.devices.items()
            ]
            self._deliver("devices", z2m.raw_devices or json.dumps(devices).encode())
        elif topic == f"{PREFIX}groups":
            groups = [
                {
                    "id": number,
                    "friendly_name": name,
                    "members": [{"ieee_address": a, "endpoint": 11} for a in members],
                }
                for number, (name, members) in enumerate(z2m.groups.items(), 1)
            ]
            self._deliver("groups", json.dumps(groups).encode())

    def publish(self, topic: str, payload: str, qos: int) -> None:
        z2m = self.z2m
        action = topic.removeprefix(f"{PREFIX}request/")
        request = json.loads(payload)
        transaction = request.pop("transaction")
        z2m.requests.append((action, request))
        if z2m.drops_after is not None and len(z2m.requests) > z2m.drops_after:
            self._disconnected("Unspecified error")
            return
        if not z2m.answers:
            return
        # Someone else's answer arrives first and must be ignored.
        other = {"status": "error", "error": "not yours", "transaction": "other"}
        self._deliver(f"response/{action}", json.dumps(other).encode())

        error = z2m.handle(action, request)
        answer = {"status": "error", "error": error} if error else {"status": "ok"}
        answer["transaction"] = transaction
        self._deliver(f"response/{action}", json.dumps(answer).encode())


@pytest.fixture
def z2m(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> Zigbee2MQTT:
    simulated = Zigbee2MQTT()

    class Client(FakeClient):
        z2m = simulated

    monkeypatch.setattr("paho.mqtt.client.Client", Client)
    monkeypatch.chdir(tmp_path)  # so no real .env is found
    for name in VARIABLES:
        # Set before deleting so monkeypatch also undoes what load_dotenv sets.
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    monkeypatch.setenv("MQTT_HOST", "broker")
    caplog.set_level(logging.DEBUG)  # capture all; main() sets the real level
    return simulated
