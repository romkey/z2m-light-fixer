import itertools

import pytest

from z2m_light_fixer.groups import Device, Member, groups_for, misnamed, plan


def member(device: Device) -> Member:
    return Member(device.address, 11)


def house() -> list[Device]:
    """120 bulbs: 3 rooms of 5x2 clusters with 4 bulbs each."""
    spots = itertools.product(range(1, 4), range(1, 6), range(1, 3), range(1, 5))
    return [
        Device(f"0x{i}", f"Bulb {a}-{b}-{c}-{d}")
        for i, (a, b, c, d) in enumerate(spots)
    ]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Bulb 3-1-2-1", ["Cluster 3-1-2", "S3 Bulbs", "S3 Primary Bulbs"]),
        ("Bulb 3-1-2-2", ["Cluster 3-1-2", "S3 Bulbs", "S3 Secondary Bulbs"]),
        ("Bulb 3-1-2-10", ["Cluster 3-1-2", "S3 Bulbs", "S3 Secondary Bulbs"]),
        ("Bulb 3-1-2-11", ["Cluster 3-1-2", "S3 Bulbs", "S3 Secondary Bulbs"]),
        ("Bulb 12-10-2-1", ["Cluster 12-10-2", "S12 Bulbs", "S12 Primary Bulbs"]),
    ],
)
def test_bulb_belongs_in_three_groups(name: str, expected: list[str]) -> None:
    assert groups_for(name) == expected


@pytest.mark.parametrize(
    "name",
    [
        "",
        "Kitchen switch",
        "Bulb",
        "Bulb 3-1-2",
        "Bulb 3-1-2-1-1",
        "Bulb 3-1-2-",
        "Bulb 3-1-2-x",
        "Bulb 3 1 2 1",
        "Bulb  3-1-2-1",
        " Bulb 3-1-2-1",
        "Bulb 3-1-2-1 ",
        "Bulb 3-1-2-1\n",
        "bulb 3-1-2-1",
        "Old Bulb 3-1-2-1",
        "Bulb -3-1-2-1",
        "Bulb ٣-1-2-1",
        "0x00158d0001a2b3c4",
    ],
)
def test_other_names_belong_in_no_group(name: str) -> None:
    assert groups_for(name) == []


def test_misnamed_lists_only_things_that_look_like_bulbs() -> None:
    names = ["Bulb 1-1-1-1", "bulb 1-1-1-2", "Bulb 1-1-1", "Kitchen switch"]
    found = misnamed(Device(n, n) for n in names)
    assert found == ["Bulb 1-1-1", "bulb 1-1-1-2"]


def test_no_devices_means_no_changes() -> None:
    assert plan([], {"S1 Bulbs": [Member("0x1", 11)]}) == []


def test_whole_house_from_scratch() -> None:
    bulbs = house()
    changes = {c.name: c for c in plan(bulbs, {})}

    assert len(changes) == 30 + 3 * 3  # clusters, then three groups per room
    assert all(c.create and not c.extra for c in changes.values())
    assert sum(len(c.add) for c in changes.values()) == 3 * len(bulbs)
    for room in ("1", "2", "3"):
        everything = {d.name for d in changes[f"S{room} Bulbs"].add}
        primary = {d.name for d in changes[f"S{room} Primary Bulbs"].add}
        secondary = {d.name for d in changes[f"S{room} Secondary Bulbs"].add}
        assert len(everything) == 40
        assert len(primary) == 10
        assert primary | secondary == everything
        assert not primary & secondary


def test_nothing_to_do_once_groups_are_right() -> None:
    bulbs = house()
    groups = {c.name: [member(d) for d in c.add] for c in plan(bulbs, {})}
    assert plan(bulbs, groups) == []


def test_finds_the_one_missing_bulb() -> None:
    bulbs = house()
    groups = {c.name: [member(d) for d in c.add] for c in plan(bulbs, {})}
    missing = next(d for d in bulbs if d.name == "Bulb 2-3-1-4")
    groups["S2 Bulbs"].remove(member(missing))

    (change,) = plan(bulbs, groups)
    assert (change.name, change.create, change.add, change.extra) == (
        "S2 Bulbs",
        False,
        [missing],
        [],
    )


def test_adds_missing_reports_extras_and_ignores_other_groups() -> None:
    one, two = Device("0x1", "Bulb 1-1-1-1"), Device("0x2", "Bulb 1-1-1-2")
    switch = Device("0x9", "Kitchen switch")
    changes = plan(
        [two, one, switch],
        {
            "Cluster 1-1-1": [member(one)],
            "S1 Bulbs": [member(one), member(two), member(switch)],
            "S1 Primary Bulbs": [member(one)],
            "Unrelated": [member(switch)],
        },
    )
    assert [(c.name, c.create, c.add, c.extra) for c in changes] == [
        ("Cluster 1-1-1", False, [two], []),
        ("S1 Bulbs", False, [], [member(switch)]),
        ("S1 Secondary Bulbs", True, [two], []),
    ]


def test_bulb_in_the_wrong_group_is_an_extra() -> None:
    bulb = Device("0x1", "Bulb 1-1-1-2")
    groups = {c.name: [member(d) for d in c.add] for c in plan([bulb], {})}
    primary = Device("0x2", "Bulb 1-1-1-1")
    groups["S1 Primary Bulbs"] = [member(bulb)]

    change = next(
        c for c in plan([bulb, primary], groups) if c.name == "S1 Primary Bulbs"
    )
    assert change.add == [primary]
    assert change.extra == [member(bulb)]


def test_existing_empty_group_is_filled_not_created() -> None:
    changes = plan([Device("0x1", "Bulb 1-1-1-1")], {"S1 Bulbs": []})
    assert {c.name: c.create for c in changes}["S1 Bulbs"] is False


def test_no_secondary_group_without_secondary_bulbs() -> None:
    names = [c.name for c in plan([Device("0x1", "Bulb 1-1-1-1")], {})]
    assert "S1 Secondary Bulbs" not in names


def test_sorts_numbers_naturally() -> None:
    names = ["Bulb 1-10-1-1", "Bulb 1-2-1-10", "Bulb 1-2-1-2"]
    changes = plan([Device(n, n) for n in names], {})
    assert [c.name for c in changes][:2] == ["Cluster 1-2-1", "Cluster 1-10-1"]
    assert [d.name for d in changes[0].add] == ["Bulb 1-2-1-2", "Bulb 1-2-1-10"]
