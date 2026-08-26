"""Daemon state machine and session pipeline coordinator.

States: IDLE -> DICTATING -> COMMITTING -> IDLE (data-model.md).

Transcription strategy: openai-whisper is not a true token streamer, so we segment
speech by short pauses (phrase boundaries) using the VAD. Each completed phrase is
transcribed once and injected, giving near-real-time phrase-level delivery without the
instability of re-transcribing overlapping windows. A long silence (vad_silence_seconds)
or a second double-tap ends the session.
"""

from __future__ import annotations

import queue
import signal
import threading

from .audio import AudioCapture, MicrophoneAccessError
from .clipboard import copy_to_clipboard
from .config import Config
from .hotkey import DoubleTapDetector, HardwareAccessError, HotkeyListener
from .hud import HUD
from .injection import TextInjector
from .notify import get_logger, notify
from .sound import play_start, play_stop
from .stt import CloudWhisperEngine, STTError, WhisperEngine
from .types import AudioChunk, DaemonState, DictationSession
from .vad import FRAME_BYTES, SilenceDetector

# Phrase-boundary silence: a short pause that ends one phrase (not the whole session).
_PHRASE_PAUSE_SECONDS = 0.7

# After a session ends, ignore key-downs for this long so the second tap of a
# double-tap (or a quick reflex press) cannot immediately restart dictation.
_RESTART_COOLDOWN_SECONDS = 0.6


class Daemon:
    """Owns the state machine and coordinates hotkey, audio, STT, injection, and HUD."""

    def __init__(self, config: Config) -> None:
        self.log = get_logger()
        self.config = config
        self.state = DaemonState.IDLE
        self._state_lock = threading.Lock()
        self._stop = threading.Event()

        self.stt = WhisperEngine(config.model, config.device, config.language)
        self.cloud_stt = (
            CloudWhisperEngine(
                config.cloud_endpoint,
                config.cloud_model,
                config.language,
                config.cloud_api_key,
            )
            if config.cloud_enabled
            else None
        )
        self.injector = TextInjector(config.injection_method, config.type_delay_ms)
        self.hud = HUD()
        self._hotkey: HotkeyListener | None = None
        self._tap = DoubleTapDetector(config.double_tap_ms)
        self._cooldown_until = (
            0.0  # ignore key-downs before this monotonic-ish timestamp
        )

        self._session: DictationSession | None = None
        self._session_thread: threading.Thread | None = None
        self._audio_queue: queue.Queue[AudioChunk] = queue.Queue()
        self._capture: AudioCapture | None = None
        self._unload_timer: threading.Timer | None = None

    # ----- lifecycle -----

    def run(self) -> int:
        """Start the daemon and block until SIGTERM/SIGINT. Returns process exit code."""
        signal.signal(signal.SIGTERM, self._on_signal)
        signal.signal(signal.SIGINT, self._on_signal)

        # STT model loads lazily on first activation (see _begin_session) and unloads after
        # idle_unload_seconds of inactivity, so the daemon can sit resident without holding VRAM.
        self.hud.start()

        try:
            self._hotkey = HotkeyListener(self.config.key, self._on_key_down)
            self._hotkey.start()
        except HardwareAccessError as exc:
            self.log.error("Cannot start hotkey listener: %s", exc)
            notify("Dictation unavailable", str(exc), urgency="critical")
            return 2

        self.log.info("DictaWave running; double-tap %s to dictate", self.config.key)
        self._stop.wait()
        self._shutdown()
        return 0

    def _on_signal(self, signum, frame) -> None:  # noqa: ANN001
        self.log.info("Received signal %d; shutting down", signum)
        self._stop.set()

    def _shutdown(self) -> None:
        self._cancel_unload_timer()
        if self.state != DaemonState.IDLE:
            self._end_session("error")
        if self._hotkey is not None:
            self._hotkey.stop()
        self.hud.stop()

    def _schedule_unload(self) -> None:
        """Start (or restart) the idle-unload countdown; a no-op if disabled in config."""
        self._cancel_unload_timer()
        if self.config.idle_unload_seconds <= 0:
            return
        self._unload_timer = threading.Timer(
            self.config.idle_unload_seconds, self.stt.unload
        )
        self._unload_timer.daemon = True
        self._unload_timer.start()

    def _cancel_unload_timer(self) -> None:
        if self._unload_timer is not None:
            self._unload_timer.cancel()
            self._unload_timer = None

    # ----- state transitions -----

    def _on_key_down(self, ts: float) -> None:
        """Trigger-key handler: double-tap starts dictation; a single press stops it.

        - IDLE: a completed double-tap begins a session (FR-001).
        - DICTATING: any single press immediately ends the session (FR-009), which is
          what the user expects ("stop when I press the button again").
        A short cooldown after stopping prevents an accidental quick second press from
        restarting dictation.
        """
        with self._state_lock:
            if self.state == DaemonState.DICTATING:
                self._request_stop("manual")
                self._cooldown_until = ts + _RESTART_COOLDOWN_SECONDS
                self._tap.reset()
                return
            if self.state == DaemonState.COMMITTING:
                return
            # IDLE
            if ts < self._cooldown_until:
                self._tap.reset()
                return
            if self._tap.is_double_tap(ts):
                self._begin_session()

    def _begin_session(self) -> None:
        """Transition IDLE -> DICTATING and start the capture+transcribe worker (T021)."""
        # Guard: refuse to dictate into a password field (FR-006).
        if self.injector.password_field_focused():
            self.log.info("Activation aborted: password field focused")
            return

        self._cancel_unload_timer()

        if not self.stt.is_ready():
            try:
                self.stt.load()
            except STTError as exc:
                if self.cloud_stt is None:
                    self.log.error("STT unavailable on activation: %s", exc)
                    notify(
                        "Dictation unavailable",
                        "Speech engine could not load.",
                        "critical",
                    )
                    return
                self.log.warning(
                    "Local STT unavailable (%s); using cloud_fallback endpoint", exc
                )

        self._session = DictationSession()
        self.state = DaemonState.DICTATING
        play_start()  # audible cue, played before the mic opens so it isn't recorded
        self._audio_queue = queue.Queue()
        self._capture = AudioCapture(self._audio_queue)
        try:
            self._capture.start()
        except MicrophoneAccessError:
            self.state = DaemonState.IDLE
            self._session = None
            return

        self.hud.show()
        self.log.info("Session %s started", self._session.session_id)
        self._session_thread = threading.Thread(
            target=self._session_worker, name="session", daemon=True
        )
        self._session_thread.start()

    def _request_stop(self, reason: str) -> None:
        """Signal the session worker to finish (does not block the hotkey thread)."""
        if self._session is not None:
            self._session.end_reason = reason
        # The worker observes end_reason and the sentinel to flush and stop.
        self._audio_queue.put(AudioChunk(data=b"", is_final=True))

    def _end_session(self, reason: str) -> None:
        """Transition to COMMITTING, tear down capture, then back to IDLE."""
        with self._state_lock:
            if self.state == DaemonState.IDLE:
                return
            self.state = DaemonState.COMMITTING
        if self._capture is not None:
            self._capture.stop()
            self._capture = None
        self.hud.hide()
        play_stop()  # audible cue that listening has ended (same beep as start)
        if self._session is not None:
            self._session.ended_at = None
            self.log.info(
                "Session %s ended (reason=%s)",
                self._session.session_id,
                self._session.end_reason or reason,
            )
        with self._state_lock:
            self.state = DaemonState.IDLE
        self._session = None
        self._schedule_unload()

    # ----- session worker -----

    def _session_worker(self) -> None:
        """Consume audio chunks, segment by pause, transcribe phrases, inject text."""
        import numpy as np

        session = self._session
        assert session is not None
        silence = SilenceDetector(
            self.config.vad_aggressiveness, self.config.vad_silence_seconds
        )
        phrase_pause = SilenceDetector(
            self.config.vad_aggressiveness, _PHRASE_PAUSE_SECONDS
        )
        phrase_buffer = bytearray()
        spoke_since_flush = False

        def flush_phrase() -> None:
            nonlocal phrase_buffer, spoke_since_flush
            if not phrase_buffer or not spoke_since_flush:
                phrase_buffer = bytearray()
                spoke_since_flush = False
                return
            audio = (
                np.frombuffer(bytes(phrase_buffer), dtype=np.int16).astype(np.float32)
                / 32768.0
            )
            phrase_buffer = bytearray()
            spoke_since_flush = False
            try:
                text = self.stt.transcribe(audio)
            except STTError as local_exc:
                if self.cloud_stt is None:
                    self.log.error("Phrase transcription failed: %s", local_exc)
                    notify(
                        "Dictation error",
                        "Speech engine failed during dictation.",
                        "critical",
                    )
                    if session.end_reason is None:
                        session.end_reason = "error"
                    return
                self.log.warning(
                    "Local transcription failed (%s); falling back to cloud", local_exc
                )
                try:
                    text = self.cloud_stt.transcribe(audio)
                except STTError as cloud_exc:
                    self.log.error("Cloud transcription failed: %s", cloud_exc)
                    notify(
                        "Dictation error",
                        "Speech engine failed during dictation.",
                        "critical",
                    )
                    if session.end_reason is None:
                        session.end_reason = "error"
                    return
            if not text:
                return
            self._deliver_text(session, text + " ")

        while not self._stop.is_set():
            try:
                chunk = self._audio_queue.get(timeout=0.5)
            except queue.Empty:
                continue

            if chunk.is_final:
                flush_phrase()
                break

            self.hud.update_amplitude(chunk.data)
            phrase_buffer.extend(chunk.data)

            # Track speech presence for this phrase.
            if _contains_speech(chunk.data, self.config.vad_aggressiveness):
                spoke_since_flush = True

            # Phrase boundary: short pause after speech -> transcribe the phrase now.
            if spoke_since_flush and phrase_pause.is_silent_timeout(chunk.data):
                flush_phrase()
                phrase_pause.reset()

            # Session end: long continuous silence -> auto-stop (FR-010).
            if silence.is_silent_timeout(chunk.data):
                if session.end_reason is None:
                    session.end_reason = "vad_timeout"
                flush_phrase()
                break

        self._finalize_session(session)

    def _deliver_text(self, session: DictationSession, text: str) -> None:
        """Type text at the current cursor; fall back to clipboard only if injection fails.

        xdotool follows the real keyboard focus, so we always try to inject (this works
        in editors like xed/gedit where AT-SPI role detection is unreliable). The clipboard
        fallback (FR-021) now triggers only when injection genuinely cannot happen — e.g.
        xdotool is missing or the keystroke send fails.
        """
        # Re-check focus each phrase to support focus changes mid-session (FR-014).
        if self.injector.password_field_focused():
            if session.end_reason is None:
                session.end_reason = "password_field"
            return
        session.transcript_chunks.append(text)
        if self.injector.inject(text):
            return
        # Injection failed (no xdotool / send error): accumulate for clipboard fallback.
        session.clipboard_fallback = True

    def _finalize_session(self, session: DictationSession) -> None:
        """Handle clipboard fallback and return to IDLE."""
        if session.clipboard_fallback and session.full_transcript.strip():
            copy_to_clipboard(session.full_transcript.strip())
        self._end_session(session.end_reason or "manual")


def _contains_speech(pcm: bytes, aggressiveness: int) -> bool:
    """Quick check whether a chunk contains any speech frame."""
    import webrtcvad

    from .audio import SAMPLE_RATE

    vad = webrtcvad.Vad(aggressiveness)
    offset = 0
    while offset + FRAME_BYTES <= len(pcm):
        frame = pcm[offset : offset + FRAME_BYTES]
        offset += FRAME_BYTES
        try:
            if vad.is_speech(frame, SAMPLE_RATE):
                return True
        except Exception:  # noqa: BLE001
            continue
    return False
