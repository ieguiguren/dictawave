"""Short audible cues played when dictation starts and stops.

A start beep and a stop beep give the user an unmistakable signal that listening has
begun or ended, independent of the (optional) visual HUD. The tones are generated in
memory and played on the default output device; failures are swallowed so audio-cue
problems never affect dictation.
"""

from __future__ import annotations

import threading

from .notify import get_logger

_OUTPUT_RATE = 44100


def _tone(frequency: float, duration_s: float, volume: float = 0.25):
    """Build a fade-in/out sine tone as a float32 numpy array (avoids click artifacts)."""
    import numpy as np

    n = int(_OUTPUT_RATE * duration_s)
    t = np.linspace(0.0, duration_s, n, endpoint=False)
    wave = np.sin(2 * np.pi * frequency * t).astype("float32") * volume
    # 5ms raised-cosine fade in/out
    fade = max(1, int(_OUTPUT_RATE * 0.005))
    ramp = np.linspace(0.0, 1.0, fade, dtype="float32")
    wave[:fade] *= ramp
    wave[-fade:] *= ramp[::-1]
    return wave


def _play(wave) -> None:  # noqa: ANN001
    try:
        import sounddevice as sd

        sd.play(wave, _OUTPUT_RATE)
        sd.wait()
    except Exception as exc:  # noqa: BLE001
        get_logger().warning("Could not play audio cue: %s", exc)


def _play_async(wave) -> None:  # noqa: ANN001
    threading.Thread(target=_play, args=(wave,), name="beep", daemon=True).start()


# Identical short beep for both start and stop, per user request ("same beep").
_BEEP = None


def _beep_wave():
    global _BEEP
    if _BEEP is None:
        _BEEP = _tone(880.0, 0.12)
    return _BEEP


def play_start() -> None:
    """Play the start-of-listening beep (non-blocking)."""
    _play_async(_beep_wave())


def play_stop() -> None:
    """Play the end-of-listening beep (non-blocking). Same tone as start."""
    _play_async(_beep_wave())
