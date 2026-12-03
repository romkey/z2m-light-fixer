# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `z2m-light-fixer` command: creates Zigbee2MQTT cluster and room groups from
  bulb names and adds the bulbs missing from them.
- `--verbose` explains every step, including each message to Zigbee2MQTT.
- `--dry-run` shows what would change; `--prune` removes members that don't
  belong.
