"""Command line entry point."""

import argparse
import logging
import os
import sys
from collections.abc import Callable, Sequence
from functools import partial
from importlib.metadata import version

from dotenv import find_dotenv, load_dotenv

from .bridge import Bridge, BridgeError, RequestError
from .config import ConfigError, Settings
from .groups import misnamed, plan

log = logging.getLogger(__name__)


def _attempt(description: str, action: Callable[[], None]) -> bool:
    try:
        action()
    except RequestError as error:
        log.error("  FAILED to %s: %s", description, error)
        return False
    log.info("  %s", description)
    return True


def fix_groups(bridge: Bridge, *, dry_run: bool, prune: bool) -> int:
    """Bring the groups in line with the bulb names; returns how many steps failed."""
    devices, groups = bridge.load()
    names = {d.address: d.name for d in devices}
    for name in misnamed(devices):
        log.warning("Skipping %r: not named like 'Bulb 1-2-3-4'", name)

    done = failed = extras = 0

    def step(description: str, action: Callable[[], None]) -> bool:
        nonlocal done, failed
        if dry_run:
            log.info("  would %s", description)
            ok = True
        else:
            ok = _attempt(description, action)
        done += ok
        failed += not ok
        return ok

    for change in plan(devices, groups):
        group = change.name
        log.info("%s", group)
        if change.create and not step(
            "create group", partial(bridge.create_group, group)
        ):
            continue
        for device in change.add:
            step(
                f"add {device.name}",
                partial(bridge.add_member, group, device.address),
            )
        for member in change.extra:
            name = names.get(member.address, member.address)
            if prune:
                step(f"remove {name}", partial(bridge.remove_member, group, member))
            else:
                extras += 1
                log.info("  doesn't belong: %s", name)

    log.info("%d changes %s, %d failed", done, "needed" if dry_run else "made", failed)
    if extras:
        log.info("%d extra members left alone; --prune removes them", extras)
    if failed:
        log.info("Make sure those bulbs have power, then run this again")
    return failed


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="z2m-light-fixer",
        description="Build Zigbee2MQTT light groups from bulb names.",
    )
    parser.add_argument(
        "-n", "--dry-run", action="store_true", help="only show what would change"
    )
    parser.add_argument(
        "--prune",
        action="store_true",
        help="also remove group members that don't belong",
    )
    parser.add_argument(
        "--version", action="version", version=version("z2m-light-fixer")
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    # No interpolation: a password may contain ${...}.
    load_dotenv(find_dotenv(usecwd=True), interpolate=False)
    try:
        with Bridge(Settings.from_env(os.environ)) as bridge:
            return (
                1 if fix_groups(bridge, dry_run=args.dry_run, prune=args.prune) else 0
            )
    except (ConfigError, BridgeError) as error:
        log.error("%s", error)
        return 2
    except KeyboardInterrupt:
        log.error("Interrupted; run again to finish")
        return 130


if __name__ == "__main__":
    sys.exit(main())
