# z2m-light-fixer

[![CI](https://github.com/romkey/z2m-light-fixer/actions/workflows/ci.yaml/badge.svg)](https://github.com/romkey/z2m-light-fixer/actions/workflows/ci.yaml)
[![Lint](https://github.com/romkey/z2m-light-fixer/actions/workflows/lint.yaml/badge.svg)](https://github.com/romkey/z2m-light-fixer/actions/workflows/lint.yaml)
[![Python 3.15](https://img.shields.io/badge/python-3.15-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Builds [Zigbee2MQTT](https://www.zigbee2mqtt.io/) groups from bulb names, so
you don't have to add bulbs to groups by hand.

> **AI disclosure:** This project was written by AI under human oversight,
> following [these rules](https://github.com/romkey/python-ai-rules/blob/main/RULES.md).

Bulbs are named `Bulb <room>-<column>-<row>-<bulb>`. `Bulb 3-1-2-1` goes in:

| Group | Contains |
|-------|----------|
| `Cluster 3-1-2` | every bulb in that cluster |
| `S3 Bulbs` | every bulb in room 3 |
| `S3 Primary Bulbs` | the first bulb (`-1`) of each cluster in room 3 |
| `S3 Secondary Bulbs` | all the other bulbs in room 3 |

Missing groups are created. Other groups are never touched.

## Install

Needs Python 3.15 or newer.

```bash
pip install .
```

Copy `.env.example` to `.env` and fill in your MQTT broker's details. The tool
reads `.env` from the directory you run it in, or the nearest one above it.

## Use

```bash
z2m-light-fixer --dry-run   # show what would change
z2m-light-fixer             # create groups and add missing bulbs
z2m-light-fixer --prune     # also remove members that don't belong
z2m-light-fixer --verbose   # explain every step; works with the others
```

Bulbs must have power to be added to a group. If some fail, turn them on and
run it again; it only does what's still missing.

## Develop

```bash
uv run pytest                     # tests
uvx pre-commit run --all-files    # lint, formatting, types, secrets
uvx pre-commit install            # run those checks on every commit
```

With pip: `pip install -e . --group dev`, then `pytest`.

GitHub runs the same tests and checks on every push and pull request.

## License

[MIT](LICENSE)
