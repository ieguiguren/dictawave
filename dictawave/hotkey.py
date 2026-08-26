"""Global key capture via evdev with double-tap detection.

Display-server agnostic (works under X11 and Wayland). Does NOT grab devices, so
single presses pass through to applications unmodified (FR-002, T023).
"""

from __future__ import annotations

import select
import threading
from collections.abc import Callable

import evdev
from evdev import ecodes

from .notify import get_logger

# evdev key event values
_KEY_UP = 0
_KEY_DOWN = 1
_KEY_REPEAT = 2  # synthetic auto-repeat — must be filtered out


class HardwareAccessError(Exception):
    """Raised when /dev/input devices cannot be opened. Maps to exit code 2."""


def key_name_from_event(event: evdev.InputEvent) -> str | None:
    """Return the KEY_* name for a key-down event, or None if not a key press.

    Used by the installer's interactive key detection (T025).
    """
    if event.type != ecodes.EV_KEY or event.value != _KEY_DOWN:
        return None
    name = ecodes.KEY.get(event.code)
    if isinstance(name, list):  # some codes map to multiple aliases
        name = name[0]
    return name


def _find_devices_for_key(key_code: int) -> list[evdev.InputDevice]:
    """Open all /dev/input devices that can emit the given key code."""
    devices = []
    try:
        paths = evdev.list_devices()
    except OSError as exc:
        raise HardwareAccessError(f"Cannot list /dev/input devices: {exc}") from exc
    for path in paths:
        try:
            dev = evdev.InputDevice(path)
        except OSError:
            continue
        caps = dev.capabilities().get(ecodes.EV_KEY, [])
        if key_code in caps:
            devices.append(dev)
        else:
            dev.close()
    if not devices:
        raise HardwareAccessError(
            "No input device exposes the configured key. "
            "Is the user in the 'input' group? (sudo usermod -aG input $USER)"
        )
    return devices


class DoubleTapDetector:
    """Pure helper that reports whether two key-downs fall within the tap window.

    A single press returns False (no application interference). Two consecutive
    downs within double_tap_ms milliseconds return True.
    """

    def __init__(self, double_tap_ms: int) -> None:
        self.window = double_tap_ms / 1000.0
        self._last_down_ts: float | None = None

    def is_double_tap(self, ts: float) -> bool:
        """Feed a key-down timestamp; return True if it completes a double-tap."""
        if self._last_down_ts is not None and (ts - self._last_down_ts) <= self.window:
            self._last_down_ts = None  # consume; require two fresh taps next time
            return True
        self._last_down_ts = ts
        return False

    def reset(self) -> None:
        self._last_down_ts = None


class HotkeyListener:
    """Background thread that forwards every trigger-key key-down to a callback.

    The daemon decides what each press means based on its state (double-tap to start,
    single press to stop), so the listener stays a thin transport. Auto-repeat is
    filtered; devices are not grabbed, so presses still reach applications (FR-002).
    """

    def __init__(self, key_name: str, on_key_down: Callable[[float], None]):
        self.log = get_logger()
        key_code = ecodes.ecodes.get(key_name)
        if key_code is None:
            raise HardwareAccessError(f"Unknown evdev key name: {key_name}")
        self.key_code = key_code
        self.on_key_down = on_key_down
        self._devices: list[evdev.InputDevice] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._devices = _find_devices_for_key(self.key_code)
        self.log.info(
            "Hotkey listener watching %d device(s) for key code %d",
            len(self._devices),
            self.key_code,
        )
        self._thread = threading.Thread(target=self._run, name="hotkey", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        fd_to_device = {dev.fd: dev for dev in self._devices}
        while not self._stop.is_set():
            try:
                r, _, _ = select.select(fd_to_device, [], [], 0.5)
            except OSError:
                break
            for fd in r:
                dev = fd_to_device[fd]
                try:
                    for event in dev.read():
                        if (
                            event.code == self.key_code
                            and event.type == ecodes.EV_KEY
                            and event.value == _KEY_DOWN  # ignore key-up and auto-repeat
                        ):
                            self.on_key_down(event.timestamp())
                except OSError:
                    continue

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        for dev in self._devices:
            try:
                dev.close()
            except OSError:
                pass
        self._devices = []
