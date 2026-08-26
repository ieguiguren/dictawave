"""Audio capture via sounddevice: 16kHz / 16-bit / mono, 100ms chunks (FR-011).

Audio is captured ONLY during an active session and the stream is fully closed when
the session ends. Raw buffers are handed to the STT thread and never persisted.
"""

from __future__ import annotations

import queue

from .notify import get_logger, notify
from .types import AudioChunk

SAMPLE_RATE = 16000
CHANNELS = 1
DTYPE = "int16"
CHUNK_MS = 100
FRAMES_PER_CHUNK = SAMPLE_RATE * CHUNK_MS // 1000  # 1600 frames


class MicrophoneAccessError(Exception):
    """Raised when the microphone cannot be opened. Maps to exit code 2 / FR-016."""


class AudioCapture:
    """Opens an input stream on start() and pushes AudioChunks onto a queue."""

    def __init__(self, chunk_queue: queue.Queue[AudioChunk]) -> None:
        self.log = get_logger()
        self._queue = chunk_queue
        self._stream = None

    def _callback(self, indata, frames, time_info, status) -> None:  # noqa: ANN001
        if status:
            self.log.warning("Audio capture status: %s", status)
        # indata is an int16 numpy array (frames, channels); copy bytes onto the queue
        self._queue.put(AudioChunk(data=bytes(indata)))

    def start(self) -> None:
        """Open and start the input stream. Raises MicrophoneAccessError on failure (FR-016)."""
        import sounddevice as sd

        try:
            self._stream = sd.RawInputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype=DTYPE,
                blocksize=FRAMES_PER_CHUNK,
                callback=self._callback,
            )
            self._stream.start()
            self.log.info("Audio capture started (%d Hz, %d ms chunks)", SAMPLE_RATE, CHUNK_MS)
        except Exception as exc:  # sounddevice raises PortAudioError subclasses
            notify(
                "Dictation unavailable",
                "Microphone access failed. Check privacy/permission settings.",
                urgency="critical",
            )
            raise MicrophoneAccessError(str(exc)) from exc

    def stop(self) -> None:
        """Stop and fully close the stream so no audio is captured while idle (FR-011)."""
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as exc:  # noqa: BLE001
                self.log.warning("Error closing audio stream: %s", exc)
            self._stream = None
            self.log.info("Audio capture stopped")
