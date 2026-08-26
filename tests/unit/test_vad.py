"""Unit tests for silence-based VAD timeout (T012)."""

from dictawave.vad import FRAME_BYTES, SilenceDetector


def silent_pcm(seconds: float) -> bytes:
    """Generate `seconds` of digital silence (zeros) as int16 PCM bytes."""
    n_frames = int(seconds * 1000 / 30)
    return b"\x00\x00" * (FRAME_BYTES // 2) * n_frames


def loud_pcm(seconds: float) -> bytes:
    """Generate `seconds` of high-amplitude noise (treated as speech by VAD)."""
    import struct

    samples_per_frame = FRAME_BYTES // 2
    n_frames = int(seconds * 1000 / 30)
    frame = struct.pack(f"<{samples_per_frame}h", *([12000, -12000] * (samples_per_frame // 2)))
    return frame * n_frames


def test_silence_triggers_timeout():
    det = SilenceDetector(aggressiveness=2, silence_seconds=1.0)
    # 1.2s of silence exceeds the 1.0s threshold
    assert det.is_silent_timeout(silent_pcm(1.2)) is True


def test_short_silence_no_timeout():
    det = SilenceDetector(aggressiveness=2, silence_seconds=3.5)
    assert det.is_silent_timeout(silent_pcm(1.0)) is False


def test_speech_resets_silence_streak():
    det = SilenceDetector(aggressiveness=0, silence_seconds=1.0)
    # Feed some silence, then speech (resets), then a little silence -> no timeout yet
    det.is_silent_timeout(silent_pcm(0.6))
    det.is_silent_timeout(loud_pcm(0.3))
    assert det.is_silent_timeout(silent_pcm(0.6)) is False


def test_reset_clears_state():
    det = SilenceDetector(aggressiveness=2, silence_seconds=1.0)
    det.is_silent_timeout(silent_pcm(0.9))
    det.reset()
    # After reset, a fresh sub-threshold silence must not immediately time out
    assert det.is_silent_timeout(silent_pcm(0.5)) is False
