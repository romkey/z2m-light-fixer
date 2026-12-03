"""Settings, read once at startup from environment variables."""

from collections.abc import Mapping
from dataclasses import dataclass, field


class ConfigError(ValueError):
    """An environment variable is missing or unusable."""


@dataclass(frozen=True)
class Settings:
    host: str
    port: int = 1883
    username: str | None = None
    password: str | None = field(default=None, repr=False)
    base_topic: str = "zigbee2mqtt"

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Settings:
        host = env.get("MQTT_HOST")
        if not host:
            raise ConfigError("MQTT_HOST is not set; put it in .env")

        port_text = env.get("MQTT_PORT") or str(cls.port)
        if not port_text.isdecimal() or not 0 < int(port_text) < 65536:
            raise ConfigError(f"MQTT_PORT must be 1-65535, not {port_text!r}")

        return cls(
            host=host,
            port=int(port_text),
            username=env.get("MQTT_USERNAME") or None,
            password=env.get("MQTT_PASSWORD") or None,
            base_topic=env.get("Z2M_BASE_TOPIC") or cls.base_topic,
        )
