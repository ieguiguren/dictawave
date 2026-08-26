"""DictaWave entry point: load config, set up logging, run the daemon.

Usage:
  dictawave                 Run the daemon (normally started by systemd).
  dictawave --reconfigure   Interactively re-detect the trigger key and rewrite config.
  dictawave --version       Print version and exit.
"""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .config import CONFIG_PATH, ConfigError, load_config, write_config
from .notify import setup_logging


def _reconfigure() -> int:
    """Interactively detect a trigger key and write it to config (FR-003, FR-004)."""
    import evdev

    from .hotkey import key_name_from_event

    print("Press the key you want to use for dictation...")
    try:
        devices = [evdev.InputDevice(p) for p in evdev.list_devices()]
    except OSError as exc:
        print(f"Cannot access input devices: {exc}", file=sys.stderr)
        print("Add yourself to the 'input' group: sudo usermod -aG input $USER", file=sys.stderr)
        return 2
    if not devices:
        print("No input devices found.", file=sys.stderr)
        return 2

    import select

    detected: str | None = None
    fd_map = {d.fd: d for d in devices}
    while detected is None:
        r, _, _ = select.select(fd_map, [], [])
        for fd in r:
            for event in fd_map[fd].read():
                name = key_name_from_event(event)
                if name:
                    detected = name
                    break
            if detected:
                break
    for d in devices:
        d.close()

    confirm = input(f"Detected: {detected} — use this key? [Y/n] ").strip().lower()
    if confirm in ("n", "no"):
        print("Aborted. No changes made.")
        return 2

    try:
        existing = load_config() if CONFIG_PATH.exists() else None
    except ConfigError:
        existing = None
    if existing is not None:
        existing.key = detected
        write_config(existing, overwrite=True)
    else:
        from .config import Config

        write_config(Config(key=detected), overwrite=True)
    print(f"Saved {detected} to {CONFIG_PATH}. Restart the daemon to apply:")
    print("  systemctl --user restart dictawave")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dictawave", description=__doc__)
    parser.add_argument("--reconfigure", action="store_true", help="re-detect the trigger key")
    parser.add_argument("--version", action="version", version=f"dictawave {__version__}")
    args = parser.parse_args(argv)

    if args.reconfigure:
        return _reconfigure()

    try:
        config = load_config()
    except ConfigError as exc:
        setup_logging()
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    log = setup_logging(config.log_level)

    # Refuse to start a second instance (duplicate daemons would fight over the GPU).
    from .singleton import AlreadyRunning, SingleInstanceLock

    lock = SingleInstanceLock()
    try:
        lock.acquire()
    except AlreadyRunning as exc:
        log.error(str(exc))
        print(str(exc), file=sys.stderr)
        return 0  # not a failure: the running instance is already serving

    from .daemon import Daemon

    try:
        return Daemon(config).run()
    finally:
        lock.release()


if __name__ == "__main__":
    sys.exit(main())
