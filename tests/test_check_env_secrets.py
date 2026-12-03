"""The pre-commit check that keeps values from .env out of commits."""

import runpy
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "check-env-secrets.py"


def check(*files: str) -> int:
    result = runpy.run_path(str(SCRIPT))["main"](list(files))
    assert isinstance(result, int)
    return result


@pytest.fixture(autouse=True)
def project(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "my-light-app"\n')
    (tmp_path / ".env").write_text(
        "MQTT_USERNAME=my-light-app\nMQTT_PASSWORD=dummy-password\n"
    )
    return tmp_path


def test_project_name_is_allowed(project: Path) -> None:
    (project / "README.md").write_text("# my-light-app\n")
    assert check("README.md") == 0


def test_part_of_the_project_name_is_allowed_only_inside_it(project: Path) -> None:
    (project / ".env").write_text("MQTT_USERNAME=my-light\n")
    (project / "README.md").write_text("# my-light-app\n")
    assert check("README.md") == 0
    (project / "README.md").write_text("# my-light-app\nlog in as my-light\n")
    assert check("README.md") == 1


def test_password_is_still_caught(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (project / "README.md").write_text("# my-light-app\nlog in: dummy-password\n")
    assert check("README.md") == 1
    output = capsys.readouterr().out
    assert "README.md:2: contains the value of MQTT_PASSWORD" in output
    assert "dummy-password" not in output


def test_value_that_only_contains_the_name_is_still_caught(project: Path) -> None:
    (project / ".env").write_text("MQTT_PASSWORD=my-light-app-99\n")
    (project / "README.md").write_text("my-light-app-99\n")
    assert check("README.md") == 1


@pytest.mark.parametrize("content", [None, "[tool.other]\n"])
def test_without_a_project_name_everything_is_checked(
    project: Path, content: str | None
) -> None:
    (project / "pyproject.toml").unlink()
    if content:
        (project / "pyproject.toml").write_text(content)
    (project / "README.md").write_text("# my-light-app\n")
    assert check("README.md") == 1
