#!/usr/bin/env python3
"""Standalone trigger-key detector for DictaWave.

Press a key when prompted; this prints the evdev key name and code. With --write it
sets the key directly in the DictaWave config so the daemon picks it up on restart.

Usage:
  python3 scripts/detect_key.py            # detect and print the key name + code
  python3 scripts/detect_key.py --write    # detect and save it into config.toml
  python3 scripts/detect_key.py --export    # print a shell line: DICTAWAVE_KEY=KEY_X

Requires membership in the 'input' group:
  sudo usermod -aG input $USER   # then log out and back in
"""

from __future__ import annotations

import argparse
import select
import sys

import evdev
from evdev import ecodes

_KEY_DOWN = 1


def detect_key() -> tuple[str, int]:
    """Block until a key is pressed; return (KEY_NAME, key_code)."""
    try:
        devices = [evdev.InputDevice(p) for p in evdev.list_devices()]
    except OSError as exc:
        print(f"Cannot access input devices: {exc}", file=sys.stderr)
        print("Add yourself to the 'input' group: sudo usermod -aG input $USER", file=sys.stderr)
        raise SystemExit(2) from exc
    if not devices:
        print("No input devices found under /dev/input.", file=sys.stderr)
        raise SystemExit(2)

    print("Press the key you want to use for dictation...", file=sys.stderr)
    fd_map = {d.fd: d for d in devices}
    try:
        while True:
            ready, _, _ = select.select(fd_map, [], [])
            for fd in ready:
                for event in fd_map[fd].read():
                    if event.type == ecodes.EV_KEY and event.value == _KEY_DOWN:
                        name = ecodes.KEY.get(event.code)
                        if isinstance(name, list):
                            name = name[0]
                        if name:
                            return name, event.code
    finally:
        for d in devices:
            d.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--write", action="store_true", help="save the key into config.toml")
    group.add_argument("--export", action="store_true", help="print DICTAWAVE_KEY=... shell line")
    args = parser.parse_args(argv)

    key_name, key_code = detect_key()

    if args.export:
        # Machine-readable: eval-able in a shell, e.g. eval "$(detect_key.py --export)"
        print(f"DICTAWAVE_KEY={key_name}")
        return 0

    if args.write:
        # Save into the DictaWave config so the daemon uses it on next restart.
        from dictawave.config import CONFIG_PATH, Config, ConfigError, load_config, write_config

        try:
            cfg = load_config() if CONFIG_PATH.exists() else Config(key=key_name)
            cfg.key = key_name
            write_config(cfg, overwrite=True)
        except ConfigError as exc:
            print(f"Failed to write config: {exc}", file=sys.stderr)
            return 1
        print(f"Saved {key_name} (code {key_code}) to {CONFIG_PATH}", file=sys.stderr)
        print("Restart the daemon to apply: systemctl --user restart dictawave", file=sys.stderr)
        return 0

    # Default: human-readable report.
    print(f"Key name: {key_name}")
    print(f"Key code: {key_code}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
