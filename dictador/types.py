"""In-memory data structures for the dictation pipeline.

None of these are persisted to disk. See specs/001-double-tap-dictation/data-model.md.
"""

from __future__ import annotations

import enum
import time
import uuid
from dataclasses import dataclass, field


class DaemonState(enum.Enum):
    """The three states of the daemon state machine."""

    IDLE = "idle"
    DICTATING = "dictating"
    COMMITTING = "committing"


@dataclass
class TriggerConfiguration:
    """The user-selected trigger key and double-tap window.

    Loaded from config.toml at startup; immutable during runtime.
    """

    key_code: str
    double_tap_ms: int = 300


@dataclass
class AudioChunk:
    """A buffer of raw PCM samples flowing from capture to STT.

    Never persisted. `data` is discarded immediately after transcription (FR-011).
    """

    data: bytes
    sample_rate: int = 16000
    channels: int = 1
    captured_at: float = field(default_factory=time.time)
    is_final: bool = False


@dataclass
class TranscriptChunk:
    """A unit of transcribed text flowing from STT to injection."""

    text: str
    is_final: bool
    source_session_id: str


@dataclass
class DictationSession:
    """A single activation-to-commit cycle. Lives entirely in memory."""

    session_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    started_at: float = field(default_factory=time.time)
    ended_at: float | None = None
    end_reason: str | None = None  # "manual" | "vad_timeout" | "error" | "password_field"
    target_window_id: int | None = None
    target_field_role: str | None = None
    transcript_chunks: list[str] = field(default_factory=list)
    clipboard_fallback: bool = False

    @property
    def full_transcript(self) -> str:
        return "".join(self.transcript_chunks)
