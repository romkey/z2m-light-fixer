"""Runs the whole command against the simulated Zigbee2MQTT in conftest.py."""

from importlib.metadata import version
from pathlib import Path

import pytest
from conftest import Zigbee2MQTT

from z2m_light_fixer import bridge
from z2m_light_fixer.__main__ import main

BULBS = ("Bulb 1-1-1-1", "Bulb 1-1-1-2", "Bulb 1-1-1-3", "Bulb 2-1-1-1")


@pytest.fixture
def lights(z2m: Zigbee2MQTT) -> Zigbee2MQTT:
    z2m.add_devices(*BULBS, "Kitchen switch")
    return z2m


# --- Building groups ---------------------------------------------------------


def test_builds_every_group(lights: Zigbee2MQTT) -> None:
    assert main([]) == 0
    assert {name: lights.members(name) for name in lights.groups} == {
        "Cluster 1-1-1": ["Bulb 1-1-1-1", "Bulb 1-1-1-2", "Bulb 1-1-1-3"],
        "Cluster 2-1-1": ["Bulb 2-1-1-1"],
        "S1 Bulbs": ["Bulb 1-1-1-1", "Bulb 1-1-1-2", "Bulb 1-1-1-3"],
        "S1 Primary Bulbs": ["Bulb 1-1-1-1"],
        "S1 Secondary Bulbs": ["Bulb 1-1-1-2", "Bulb 1-1-1-3"],
        "S2 Bulbs": ["Bulb 2-1-1-1"],
        "S2 Primary Bulbs": ["Bulb 2-1-1-1"],
    }


def test_second_run_does_nothing(lights: Zigbee2MQTT) -> None:
    assert main([]) == 0
    lights.requests.clear()
    assert main([]) == 0
    assert lights.requests == []


def test_completes_a_partial_group(lights: Zigbee2MQTT) -> None:
    lights.groups["S1 Bulbs"] = [lights.address_of("Bulb 1-1-1-2")]
    assert main([]) == 0
    assert lights.members("S1 Bulbs") == list(BULBS[:3])
    assert ("group/add", {"friendly_name": "S1 Bulbs"}) not in lights.requests


def test_dry_run_changes_nothing(
    lights: Zigbee2MQTT, caplog: pytest.LogCaptureFixture
) -> None:
    lights.groups["S1 Bulbs"] = [lights.address_of("Kitchen switch")]
    assert main(["--dry-run", "--prune"]) == 0
    assert lights.requests == []
    assert "would add Bulb 1-1-1-1" in caplog.text
    assert "would remove Kitchen switch" in caplog.text


def test_warns_about_misnamed_bulbs(
    lights: Zigbee2MQTT, caplog: pytest.LogCaptureFixture
) -> None:
    lights.add_devices("Bulb 1-1")
    assert main([]) == 0
    assert "Skipping 'Bulb 1-1'" in caplog.text
    assert "Skipping 'Kitchen switch'" not in caplog.text


# --- Verbose ------------------------------------------------------------------


@pytest.mark.parametrize("option", ["-v", "--verbose"])
def test_verbose_explains_each_step(
    lights: Zigbee2MQTT, caplog: pytest.LogCaptureFixture, option: str
) -> None:
    lights.groups["S2 Bulbs"] = [lights.address_of("Bulb 2-1-1-1")]
    assert main([option]) == 0
    for line in (
        "Settings from the environment; no .env file found",
        "Connecting to MQTT at broker:1883 without a login",
        "Found 5 devices and 1 groups",
        "4 devices are bulbs; they belong in 7 groups",
        "S2 Bulbs: already right, 1 bulbs",
        "17 changes to make",
        "  doesn't exist yet; should have 3 bulbs, 3 missing, 0 extra members",
        "  change 1 of 17: create group",
        '    sending group/add {"friendly_name": "Cluster 1-1-1"}',
        "    answered ok after 0.0 seconds",
        "  change 17 of 17: add Bulb 2-1-1-1",
        "  done: add Bulb 2-1-1-1",
    ):
        assert line in caplog.messages


def test_not_verbose_unless_asked(
    lights: Zigbee2MQTT, caplog: pytest.LogCaptureFixture
) -> None:
    assert main([]) == 0
    assert "sending" not in caplog.text
    assert "Connecting" not in caplog.text


def test_verbose_dry_run_says_nothing_will_change(
    lights: Zigbee2MQTT, caplog: pytest.LogCaptureFixture
) -> None:
    assert main(["-v", "-n"]) == 0
    assert "Dry run: nothing will be changed" in caplog.messages
    assert "sending" not in caplog.text


def test_verbose_skips_bulbs_of_a_group_it_cannot_create(
    lights: Zigbee2MQTT, caplog: pytest.LogCaptureFixture
) -> None:
    lights.broken_groups = {"Cluster 1-1-1"}
    assert main(["-v"]) == 1
    assert "    answered error after 0.0 seconds" in caplog.messages
    assert "  skipping its 3 bulbs" in caplog.messages
    assert "  change 16 of 16: add Bulb 2-1-1-1" in caplog.messages


def test_verbose_never_shows_the_login(
    lights: Zigbee2MQTT,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("MQTT_USERNAME", "dummy-user")
    monkeypatch.setenv("MQTT_PASSWORD", "dummy-pass")
    assert main(["-v"]) == 0
    assert "with a login" in caplog.text
    assert "dummy" not in caplog.text


# --- Members that don't belong -----------------------------------------------


def test_extras_are_reported_but_kept(
    lights: Zigbee2MQTT, caplog: pytest.LogCaptureFixture
) -> None:
    lights.groups["S1 Bulbs"] = [lights.address_of("Kitchen switch")]
    assert main([]) == 0
    assert "Kitchen switch" in lights.members("S1 Bulbs")
    assert "doesn't belong: Kitchen switch" in caplog.text
    assert "--prune" in caplog.text


def test_prune_removes_extras_only_from_our_groups(lights: Zigbee2MQTT) -> None:
    switch = lights.address_of("Kitchen switch")
    lights.groups.update({"S1 Bulbs": [switch], "Kitchen": [switch]})
    assert main(["--prune"]) == 0
    assert lights.members("S1 Bulbs") == list(BULBS[:3])
    assert lights.members("Kitchen") == ["Kitchen switch"]


# --- Failures ----------------------------------------------------------------


def test_unpowered_bulb_fails_alone_and_is_picked_up_later(
    lights: Zigbee2MQTT, caplog: pytest.LogCaptureFixture
) -> None:
    lights.unpowered = {lights.address_of("Bulb 1-1-1-1")}
    assert main([]) == 1
    assert lights.members("S1 Bulbs") == ["Bulb 1-1-1-2", "Bulb 1-1-1-3"]
    assert "FAILED to add Bulb 1-1-1-1" in caplog.text
    assert "Delivery failed" in caplog.text

    lights.unpowered.clear()
    assert main([]) == 0
    assert lights.members("S1 Bulbs") == list(BULBS[:3])


def test_group_that_cannot_be_created_gets_no_members(lights: Zigbee2MQTT) -> None:
    lights.broken_groups = {"S1 Bulbs"}
    assert main([]) == 1
    assert "S1 Bulbs" not in [request.get("group") for _, request in lights.requests]
    assert lights.members("S1 Primary Bulbs") == ["Bulb 1-1-1-1"]


def test_no_answer_counts_as_a_failure(
    lights: Zigbee2MQTT,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(bridge, "REQUEST_TIMEOUT", 0.0)
    lights.answers = False
    assert main([]) == 1
    assert "no answer from Zigbee2MQTT" in caplog.text


def test_lost_connection_stops_the_run(
    lights: Zigbee2MQTT, caplog: pytest.LogCaptureFixture
) -> None:
    lights.drops_after = 2
    assert main([]) == 2
    assert len(lights.requests) == 3
    assert "Lost the connection" in caplog.text
    assert lights.closed


def test_unreachable_broker(
    lights: Zigbee2MQTT, caplog: pytest.LogCaptureFixture
) -> None:
    lights.connect_error = ConnectionRefusedError("refused")
    assert main([]) == 2
    assert "Can't connect to MQTT at broker:1883" in caplog.text


def test_wrong_password(lights: Zigbee2MQTT, caplog: pytest.LogCaptureFixture) -> None:
    lights.connect_reason = "Not authorized"
    assert main([]) == 2
    assert "Not authorized" in caplog.text
    assert lights.closed


def test_nothing_published(
    lights: Zigbee2MQTT,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(bridge, "LOAD_TIMEOUT", 0.0)
    lights.publishes_state = False
    assert main([]) == 2
    assert "Z2M_BASE_TOPIC" in caplog.text


def test_unreadable_message(
    lights: Zigbee2MQTT, caplog: pytest.LogCaptureFixture
) -> None:
    lights.raw_devices = b"not json"
    assert main([]) == 2
    assert "Unreadable message on zigbee2mqtt/bridge/devices" in caplog.text


def test_interrupted(lights: Zigbee2MQTT, monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupt(self: bridge.Bridge, name: str) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(bridge.Bridge, "create_group", interrupt)
    assert main([]) == 130
    assert lights.closed


# --- Configuration and options -----------------------------------------------


def test_missing_host(
    z2m: Zigbee2MQTT, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("MQTT_HOST")
    assert main([]) == 2
    assert "MQTT_HOST is not set" in caplog.text


def test_reads_env_file_from_a_parent_directory(
    lights: Zigbee2MQTT,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.delenv("MQTT_HOST")
    (tmp_path / ".env").write_text(
        "MQTT_HOST=filehost\nMQTT_PORT=1884\nMQTT_USERNAME=me\n"
        "MQTT_PASSWORD=a#b$c${HOME}\n"
    )
    below = tmp_path / "below"
    below.mkdir()
    monkeypatch.chdir(below)

    assert main([]) == 0
    assert lights.address == ("filehost", 1884)
    assert lights.login == ("me", "a#b$c${HOME}")
    assert "a#b$c" not in caplog.text


def test_environment_beats_env_file(lights: Zigbee2MQTT, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("MQTT_HOST=filehost\n")
    assert main([]) == 0
    assert lights.address == ("broker", 1883)


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["--version"])
    assert stopped.value.code == 0
    assert capsys.readouterr().out.strip() == version("z2m-light-fixer")


def test_unknown_option() -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["--nope"])
    assert stopped.value.code == 2
