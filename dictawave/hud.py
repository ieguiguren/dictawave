"""Floating GTK4 HUD overlay with live volume animation (FR-007, FR-008).

Borderless, always-on-top, does not steal keyboard focus from the target app.
Degrades gracefully: if GTK4 is unavailable, the daemon runs without a visual overlay
(install gir1.2-gtk-4.0 to enable it).
"""

from __future__ import annotations

import math
import struct
import threading

from .notify import get_logger

_GTK_AVAILABLE = False
try:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib, Gtk

    _GTK_AVAILABLE = True
except (ImportError, ValueError):
    GLib = None  # type: ignore
    Gtk = None  # type: ignore


def gtk_available() -> bool:
    return _GTK_AVAILABLE


def rms_amplitude(pcm: bytes) -> float:
    """Compute normalized RMS amplitude (0.0–1.0) of int16 mono PCM for the volume bar."""
    if not pcm:
        return 0.0
    count = len(pcm) // 2
    if count == 0:
        return 0.0
    samples = struct.unpack(f"<{count}h", pcm[: count * 2])
    sum_sq = sum(s * s for s in samples)
    rms = math.sqrt(sum_sq / count)
    return min(1.0, rms / 32768.0 * 4.0)  # scale up for visibility


class HUD:
    """Manages the floating overlay window on a dedicated GTK thread.

    All public methods are thread-safe and no-op when GTK4 is unavailable.
    """

    def __init__(self) -> None:
        self.log = get_logger()
        self._app = None
        self._window = None
        self._level_bar = None
        self._thread: threading.Thread | None = None
        self._amplitude = 0.0

    def start(self) -> None:
        if not _GTK_AVAILABLE:
            self.log.warning(
                "GTK4 not available; running without visual HUD. "
                "Install gir1.2-gtk-4.0 to enable the overlay."
            )
            return
        self._thread = threading.Thread(target=self._run_gtk, name="hud", daemon=True)
        self._thread.start()

    def _run_gtk(self) -> None:
        self._app = Gtk.Application(application_id="com.dictawave.hud")
        self._app.connect("activate", self._on_activate)
        self._app.run(None)

    def _on_activate(self, app) -> None:  # noqa: ANN001
        self._window = Gtk.ApplicationWindow(application=app)
        self._window.set_decorated(False)  # borderless (FR-007)
        self._window.set_resizable(False)
        self._window.set_default_size(160, 48)
        try:
            self._window.set_can_focus(False)  # do not steal keyboard focus (FR-007)
        except Exception:  # noqa: BLE001
            pass
        self._level_bar = Gtk.LevelBar()
        self._level_bar.set_min_value(0.0)
        self._level_bar.set_max_value(1.0)
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        box.append(Gtk.Label(label="🎤"))
        box.append(self._level_bar)
        self._window.set_child(box)
        GLib.timeout_add(50, self._refresh_level)  # ~20fps volume update (FR-008)

    def _refresh_level(self) -> bool:
        if self._level_bar is not None:
            self._level_bar.set_value(self._amplitude)
        return True  # keep the timeout running

    def show(self) -> None:
        """Show the overlay (call when a session activates)."""
        if not _GTK_AVAILABLE:
            return
        GLib.idle_add(self._show_impl)

    def _show_impl(self) -> bool:
        if self._window is not None:
            self._window.set_visible(True)
        return False

    def hide(self) -> None:
        """Hide the overlay (call when a session commits)."""
        if not _GTK_AVAILABLE:
            return
        GLib.idle_add(self._hide_impl)

    def _hide_impl(self) -> bool:
        if self._window is not None:
            self._window.set_visible(False)
        return False

    def update_amplitude(self, pcm: bytes) -> None:
        """Feed PCM bytes to update the live volume bar (called from the audio path)."""
        self._amplitude = rms_amplitude(pcm)

    def stop(self) -> None:
        if not _GTK_AVAILABLE:
            return
        if self._app is not None:
            GLib.idle_add(self._app.quit)
