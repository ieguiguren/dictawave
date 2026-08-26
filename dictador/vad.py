"""Voice Activity Detection via webrtcvad for silence-based auto-stop (FR-010).

Counts consecutive silent 30ms frames; signals timeout after vad_silence_seconds.
"""

from __future__ import annotations

import webrtcvad

from .audio import SAMPLE_RATE

# webrtcvad accepts 10/20/30ms frames; 30ms at 16kHz = 480 samples = 960 bytes (int16)
FRAME_MS = 30
FRAME_BYTES = SAMPLE_RATE * FRAME_MS // 1000 * 2  # 960 bytes


class SilenceDetector:
    """Tracks consecutive silence and reports when the timeout threshold is reached."""

    def __init__(self, aggressiveness: int, silence_seconds: float) -> None:
        self._vad = webrtcvad.Vad(aggressiveness)
        self._silence_frames_needed = int(silence_seconds * 1000 / FRAME_MS)
        self._silent_streak = 0
        self._leftover = b""

    def reset(self) -> None:
        self._silent_streak = 0
        self._leftover = b""

    def is_silent_timeout(self, pcm: bytes) -> bool:
        """Feed PCM bytes; return True once continuous silence exceeds the threshold.

        Speech anywhere in the buffer resets the silence streak.
        """
        buf = self._leftover + pcm
        offset = 0
        while offset + FRAME_BYTES <= len(buf):
            frame = buf[offset : offset + FRAME_BYTES]
            offset += FRAME_BYTES
            try:
                speech = self._vad.is_speech(frame, SAMPLE_RATE)
            except Exception:  # noqa: BLE001 — malformed frame; treat as silence
                speech = False
            if speech:
                self._silent_streak = 0
            else:
                self._silent_streak += 1
                if self._silent_streak >= self._silence_frames_needed:
                    self._leftover = buf[offset:]
                    return True
        self._leftover = buf[offset:]
        return False
