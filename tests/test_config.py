import pytest

from z2m_light_fixer.config import ConfigError, Settings


def test_defaults() -> None:
    assert Settings.from_env({"MQTT_HOST": "broker"}) == Settings(
        host="broker",
        port=1883,
        username=None,
        password=None,
        base_topic="zigbee2mqtt",
    )


def test_every_variable_is_used() -> None:
    env = {
        "MQTT_HOST": "broker",
        "MQTT_PORT": "8883",
        "MQTT_USERNAME": "me",
        "MQTT_PASSWORD": "dummy",
        "Z2M_BASE_TOPIC": "home/z2m",
    }
    assert Settings.from_env(env) == Settings("broker", 8883, "me", "dummy", "home/z2m")


def test_blank_values_mean_the_default() -> None:
    blank = dict.fromkeys(
        ("MQTT_PORT", "MQTT_USERNAME", "MQTT_PASSWORD", "Z2M_BASE_TOPIC"), ""
    )
    assert Settings.from_env({"MQTT_HOST": "broker", **blank}) == Settings("broker")


def test_password_is_not_in_repr() -> None:
    assert "hunter2" not in repr(Settings("broker", password="hunter2"))  # noqa: S106 - dummy


@pytest.mark.parametrize("env", [{}, {"MQTT_HOST": ""}])
def test_host_is_required(env: dict[str, str]) -> None:
    with pytest.raises(ConfigError, match="MQTT_HOST"):
        Settings.from_env(env)


@pytest.mark.parametrize("port", ["x", "0", "-1", "65536", "18.83", " "])
def test_bad_port(port: str) -> None:
    with pytest.raises(ConfigError, match="MQTT_PORT"):
        Settings.from_env({"MQTT_HOST": "broker", "MQTT_PORT": port})


@pytest.mark.parametrize("port", [1, 65535])
def test_port_limits(port: int) -> None:
    env = {"MQTT_HOST": "broker", "MQTT_PORT": str(port)}
    assert Settings.from_env(env).port == port
