"""Integration test for the full session pipeline with mocked audio and STT (T014).

Drives the daemon session worker through DICTATING -> COMMITTING -> IDLE and verifies
transcribed text is injected in order.
"""

import struct
from unittest import mock

import pytest

from dictawave.config import Config
from dictawave.daemon import Daemon
from dictawave.stt import STTError
from dictawave.types import AudioChunk, DaemonState, DictationSession
from dictawave.vad import FRAME_BYTES


@pytest.fixture(autouse=True)
def _mute_beeps():
    """Avoid touching a real audio output device during tests."""
    with (
        mock.patch("dictawave.daemon.play_start"),
        mock.patch("dictawave.daemon.play_stop"),
    ):
        yield


def loud_chunk() -> bytes:
    """A 100ms-ish chunk of high-amplitude PCM that the VAD treats as speech."""
    samples = FRAME_BYTES // 2 * 4  # several frames
    return struct.pack(f"<{samples}h", *([14000, -14000] * (samples // 2)))


def make_daemon() -> Daemon:
    config = Config(key="KEY_RIGHTCTRL", vad_silence_seconds=3.5)
    daemon = Daemon(config)
    # Mock STT: return a fixed transcript regardless of audio.
    daemon.stt = mock.Mock()
    daemon.stt.transcribe.return_value = "hello world"
    daemon.stt.is_ready.return_value = True
    # Mock injector: normal text field, record injected text.
    daemon.injector = mock.Mock()
    daemon.injector.password_field_focused.return_value = False
    daemon.injector.last_had_text_field = True
    daemon.injector.inject.return_value = True
    # Mock HUD so no GTK is needed.
    daemon.hud = mock.Mock()
    return daemon


def test_single_press_stops_active_session():
    """While dictating, a single trigger press ends the session immediately."""
    daemon = make_daemon()
    daemon._capture = mock.Mock()
    daemon.state = DaemonState.DICTATING
    daemon._session = DictationSession()

    daemon._on_key_down(100.0)  # one press while DICTATING

    # The stop sentinel was queued and a restart cooldown was armed.
    chunk = daemon._audio_queue.get_nowait()
    assert chunk.is_final is True
    assert daemon._session.end_reason == "manual"
    assert daemon._cooldown_until == 100.0 + 0.6


def test_double_tap_starts_only_when_idle():
    """Two quick presses while IDLE start a session; a press during cooldown does not."""
    daemon = make_daemon()
    daemon.stt.is_ready.return_value = True
    started = []
    daemon._begin_session = lambda: started.append(True)

    daemon._on_key_down(1.000)  # first tap
    daemon._on_key_down(1.100)  # second tap within 300ms -> start
    assert started == [True]


def test_press_during_cooldown_does_not_restart():
    daemon = make_daemon()
    daemon._begin_session = lambda: (_ for _ in ()).throw(
        AssertionError("should not start")
    )
    daemon.state = DaemonState.IDLE
    daemon._cooldown_until = 200.0
    # Two taps that would normally start, but both fall inside the cooldown window.
    daemon._on_key_down(199.5)
    daemon._on_key_down(199.6)  # no start expected


def test_session_worker_transcribes_and_injects():
    daemon = make_daemon()
    daemon.state = DaemonState.DICTATING
    daemon._session = DictationSession()

    # Queue: one speech chunk, then the manual-stop sentinel.
    daemon._session.end_reason = "manual"
    daemon._audio_queue.put(AudioChunk(data=loud_chunk()))
    daemon._audio_queue.put(AudioChunk(data=b"", is_final=True))

    daemon._session_worker()

    # Text injected (with trailing space appended by the pipeline).
    daemon.injector.inject.assert_called_with("hello world ")
    # State machine returned to IDLE.
    assert daemon.state == DaemonState.IDLE
    assert daemon._session is None


def test_session_worker_clipboard_fallback_when_injection_fails():
    """Clipboard fallback triggers only when xdotool injection actually fails."""
    daemon = make_daemon()
    daemon.injector.inject.return_value = False  # injection cannot happen
    daemon.state = DaemonState.DICTATING
    session = DictationSession()
    session.end_reason = "manual"
    daemon._session = session

    daemon._audio_queue.put(AudioChunk(data=loud_chunk()))
    daemon._audio_queue.put(AudioChunk(data=b"", is_final=True))

    with mock.patch("dictawave.daemon.copy_to_clipboard", return_value=True) as clip:
        daemon._session_worker()

    # Injection failed, so the transcript is routed to the clipboard.
    clip.assert_called_once()
    assert "hello world" in clip.call_args[0][0]
    assert daemon.state == DaemonState.IDLE


def test_falls_back_to_cloud_when_local_stt_fails():
    """If cloud_fallback is configured, a local STT failure is retried on the cloud engine."""
    daemon = make_daemon()
    daemon.stt.transcribe.side_effect = STTError("no GPU / model missing")
    daemon.cloud_stt = mock.Mock()
    daemon.cloud_stt.transcribe.return_value = "hello from the cloud"
    daemon.state = DaemonState.DICTATING
    daemon._session = DictationSession()
    daemon._session.end_reason = "manual"

    daemon._audio_queue.put(AudioChunk(data=loud_chunk()))
    daemon._audio_queue.put(AudioChunk(data=b"", is_final=True))

    daemon._session_worker()

    daemon.injector.inject.assert_called_with("hello from the cloud ")
    assert daemon.state == DaemonState.IDLE


def test_session_errors_when_both_local_and_cloud_stt_fail():
    daemon = make_daemon()
    daemon.stt.transcribe.side_effect = STTError("local down")
    daemon.cloud_stt = mock.Mock()
    daemon.cloud_stt.transcribe.side_effect = STTError("cloud down")
    daemon.state = DaemonState.DICTATING
    session = DictationSession()
    daemon._session = session

    daemon._audio_queue.put(AudioChunk(data=loud_chunk()))
    daemon._audio_queue.put(AudioChunk(data=b"", is_final=True))

    daemon._session_worker()

    daemon.injector.inject.assert_not_called()
    assert session.end_reason == "error"


def test_password_field_ends_session_without_injection():
    daemon = make_daemon()
    daemon.injector.password_field_focused.return_value = True
    daemon.state = DaemonState.DICTATING
    daemon._session = DictationSession()
    daemon._had_text_field = True

    daemon._audio_queue.put(AudioChunk(data=loud_chunk()))
    daemon._audio_queue.put(AudioChunk(data=b"", is_final=True))

    daemon._session_worker()

    daemon.injector.inject.assert_not_called()
    assert daemon.state == DaemonState.IDLE
