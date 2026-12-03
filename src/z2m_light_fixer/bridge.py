"""Talks to Zigbee2MQTT over MQTT.

API: https://www.zigbee2mqtt.io/guide/usage/mqtt_topics_and_messages.html
"""

import json
import logging
import queue
import time
import uuid
from types import TracebackType
from typing import Any

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

from .config import Settings
from .groups import Device, Member

log = logging.getLogger(__name__)

LOAD_TIMEOUT = 15.0
# Zigbee2MQTT retries for a while before giving up on an unreachable bulb.
REQUEST_TIMEOUT = 60.0


class BridgeError(Exception):
    """Zigbee2MQTT couldn't be reached."""


class RequestError(Exception):
    """Zigbee2MQTT refused or failed one request."""


class Bridge:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._topic = f"{settings.base_topic}/bridge"
        self._inbox: queue.Queue[tuple[str, bytes] | BridgeError] = queue.Queue()
        self._client = mqtt.Client(CallbackAPIVersion.VERSION2)
        self._client.username_pw_set(settings.username, settings.password)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message

    def __enter__(self) -> Bridge:
        host, port = self._settings.host, self._settings.port
        login = "with" if self._settings.username else "without"
        log.debug("Connecting to MQTT at %s:%d %s a login", host, port, login)
        try:
            self._client.connect(host, port)
        except OSError as error:
            raise BridgeError(
                f"Can't connect to MQTT at {host}:{port}: {error}"
            ) from error
        self._client.loop_start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._client.disconnect()
        self._client.loop_stop()

    # Any: paho passes its own types for flags, reason codes and properties.
    def _on_connect(
        self,
        client: mqtt.Client,
        userdata: Any,
        flags: Any,
        reason: Any,
        properties: Any,
    ) -> None:
        if reason.is_failure:
            self._inbox.put(
                BridgeError(f"The MQTT broker refused the connection: {reason}")
            )
            return
        for topic in ("devices", "groups", "response/#"):
            client.subscribe(f"{self._topic}/{topic}", qos=1)

    def _on_disconnect(
        self,
        client: mqtt.Client,
        userdata: Any,
        flags: Any,
        reason: Any,
        properties: Any,
    ) -> None:
        # Answers may have been missed, so stop; running again picks up the rest.
        self._inbox.put(BridgeError(f"Lost the connection to MQTT: {reason}"))

    def _on_message(
        self, client: mqtt.Client, userdata: Any, message: mqtt.MQTTMessage
    ) -> None:
        self._inbox.put(
            (message.topic.removeprefix(f"{self._topic}/"), bytes(message.payload))
        )

    def _receive(self, deadline: float) -> tuple[str, Any]:  # Any: parsed JSON
        """The next message; raises queue.Empty at the deadline."""
        item = self._inbox.get(timeout=max(0.0, deadline - time.monotonic()))
        if isinstance(item, BridgeError):
            raise item
        topic, payload = item
        try:
            return topic, json.loads(payload)
        except ValueError:
            raise BridgeError(f"Unreadable message on {self._topic}/{topic}") from None

    def load(self) -> tuple[list[Device], dict[str, list[Member]]]:
        """All devices, and the members of each group by group name."""
        log.debug("Waiting for the device and group lists on %s", self._topic)
        found: dict[str, Any] = {}  # Any: parsed JSON
        deadline = time.monotonic() + LOAD_TIMEOUT
        while not {"devices", "groups"} <= found.keys():
            try:
                topic, payload = self._receive(deadline)
            except queue.Empty:
                raise BridgeError(
                    f"Nothing from Zigbee2MQTT on {self._topic}; "
                    "is Z2M_BASE_TOPIC right?"
                ) from None
            found[topic] = payload

        devices = [
            Device(d["ieee_address"], d["friendly_name"]) for d in found["devices"]
        ]
        groups = {
            g["friendly_name"]: [
                Member(m["ieee_address"], m["endpoint"]) for m in g["members"]
            ]
            for g in found["groups"]
        }
        return devices, groups

    def _request(self, action: str, payload: dict[str, str | int]) -> None:
        """Send a request and wait for Zigbee2MQTT to say it worked."""
        log.debug("    sending %s %s", action, json.dumps(payload))
        started = time.monotonic()
        transaction = uuid.uuid4().hex
        self._client.publish(
            f"{self._topic}/request/{action}",
            json.dumps({**payload, "transaction": transaction}),
            qos=1,
        )
        deadline = started + REQUEST_TIMEOUT
        while True:
            try:
                topic, response = self._receive(deadline)
            except queue.Empty:
                raise RequestError("no answer from Zigbee2MQTT") from None
            if (
                topic == f"response/{action}"
                and response.get("transaction") == transaction
            ):
                status, seconds = response["status"], time.monotonic() - started
                log.debug("    answered %s after %.1f seconds", status, seconds)
                if status != "ok":
                    raise RequestError(response.get("error", "unknown error"))
                return

    def create_group(self, name: str) -> None:
        self._request("group/add", {"friendly_name": name})

    def add_member(self, group: str, address: str) -> None:
        self._request("group/members/add", {"group": group, "device": address})

    def remove_member(self, group: str, member: Member) -> None:
        self._request(
            "group/members/remove",
            {"group": group, "device": member.address, "endpoint": member.endpoint},
        )
