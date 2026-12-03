"""Works out which groups should exist and what has to change. No I/O."""

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

# Bulb <room>-<column>-<row>-<bulb in cluster>
BULB_NAME = re.compile(r"Bulb (\d+)-(\d+)-(\d+)-(\d+)", re.ASCII)


@dataclass(frozen=True)
class Device:
    address: str
    name: str


@dataclass(frozen=True)
class Member:
    address: str
    endpoint: int


@dataclass(frozen=True)
class GroupChange:
    """What one group needs to match the bulb names."""

    name: str
    create: bool
    add: list[Device]
    extra: list[Member]


def groups_for(bulb_name: str) -> list[str]:
    """The groups a bulb belongs in; none if it isn't named like a bulb."""
    match = BULB_NAME.fullmatch(bulb_name)
    if not match:
        return []
    room, column, row, bulb = match.groups()
    rank = "Primary" if int(bulb) == 1 else "Secondary"
    return [f"Cluster {room}-{column}-{row}", f"S{room} Bulbs", f"S{room} {rank} Bulbs"]


def misnamed(devices: Iterable[Device]) -> list[str]:
    """Devices that look like bulbs but whose names can't be understood."""
    return sorted(
        d.name
        for d in devices
        if d.name.lower().startswith("bulb") and not groups_for(d.name)
    )


def _natural(text: str) -> list[tuple[int, str]]:
    """Sort key that puts 2 before 10."""
    return [
        (int(part), "") if part.isdecimal() else (0, part)
        for part in re.split(r"(\d+)", text)
    ]


def wanted_groups(devices: Iterable[Device]) -> dict[str, list[Device]]:
    """The groups the bulb names call for, and the bulbs in each."""
    wanted: defaultdict[str, list[Device]] = defaultdict(list)
    for device in sorted(devices, key=lambda d: _natural(d.name)):
        for group in groups_for(device.name):
            wanted[group].append(device)
    return {name: wanted[name] for name in sorted(wanted, key=_natural)}


def plan(
    devices: Iterable[Device], groups: dict[str, list[Member]]
) -> list[GroupChange]:
    """Compare the groups that exist with the ones the bulb names call for."""
    changes = []
    for name, bulbs in wanted_groups(devices).items():
        members = groups.get(name, [])
        present = {m.address for m in members}
        belongs = {d.address for d in bulbs}
        change = GroupChange(
            name=name,
            create=name not in groups,
            add=[d for d in bulbs if d.address not in present],
            extra=[m for m in members if m.address not in belongs],
        )
        if change.create or change.add or change.extra:
            changes.append(change)
    return changes
