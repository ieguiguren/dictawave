# Research: Double-Tap Voice Dictation Hotkey

**Branch**: `001-double-tap-dictation` | **Date**: 2026-06-13

---

## Decision 1: Implementation Language

**Decision**: Python 3.12 (system-installed)

**Rationale**: openai-whisper, PyTorch, and pyatspi are already installed and Python-native. All required libraries (evdev, sounddevice, webrtcvad, PyGObject) have mature Python bindings. Python 3.12 is the system Python, so no environment bootstrap is needed.

**Alternatives considered**:
- Rust: better runtime performance but no whisper integration without FFI wrappers; would require reimplementing the entire STT pipeline. Rejected: ecosystem mismatch with the already-installed stack.

---

## Decision 2: STT Backend

**Decision**: `openai-whisper 20250625` with `device="cuda"` (NVIDIA GeForce RTX 5070 Laptop GPU, CUDA 13.0 / PyTorch 2.12)

**Rationale**: Already installed. RTX 5070 provides GPU acceleration making the `turbo` model (large-v3-turbo) fast enough for near-real-time transcription. Default model: `turbo`; user-configurable in config.toml. CUDA device is auto-selected at startup; fallback to CPU if CUDA unavailable.

**Streaming approach**: openai-whisper does not produce true token-by-token streaming. Pseudo-streaming is achieved by feeding overlapping audio chunks (2-3 seconds each with 0.5s overlap) through `model.transcribe()` and injecting each chunk's result progressively. The `word_timestamps=True` option enables word-level timing for injection ordering.

**Alternatives considered**:
- faster-whisper: not installed; would require additional dependency (CTranslate2). Rejected for now to avoid extra installation steps.
- Cloud STT (optional fallback): supported as FR-017 but not the default; requires TLS endpoint in config.

---

## Decision 3: Key Capture

**Decision**: `python-evdev` reading `/dev/input/event*` directly

**Rationale**: Display-server agnostic (works on both X11 and Wayland), as mandated by the constitution. Double-tap detection is implemented as a state machine tracking the timestamp delta between two consecutive `KEY_DOWN` events for the configured key, with key-repeat events (value=2) filtered out.

**Caveats**:
- User must be in the `input` group: `sudo usermod -aG input $USER`
- Modifier keys (Ctrl, Alt, etc.) generate separate events; need to filter synthetic repeats (evdev event.value == 2)
- Device selection: iterate `/dev/input/event*` and pick devices that report the configured key code via `device.capabilities()`

**Alternatives considered**:
- X11 XGrab API (python-xlib): X11-only, breaks under Wayland. Rejected.
- pynput: does not support evdev directly; X11-only global hotkeys. Rejected.

---

## Decision 4: Audio Capture

**Decision**: `sounddevice` with a callback-based input stream

**Rationale**: Clean Python API over PortAudio, supports precise sample rate (16000 Hz), bit depth (int16), mono channel, and configurable block sizes (100ms = 1600 frames at 16kHz). Callback-based design avoids blocking the audio capture thread.

**Alternatives considered**:
- PyAudio: lower-level, more setup code, same PortAudio backend. Rejected: sounddevice is simpler.
- soundcard: less mature, fewer Linux users. Rejected.

---

## Decision 5: Voice Activity Detection (VAD)

**Decision**: `webrtcvad` (Google WebRTC VAD)

**Rationale**: Lightweight (no ML model download), frame-based (10/20/30ms frames compatible with 16kHz audio), well-tested for speech/silence detection. Aggressiveness level 2 provides good balance between false positives and sensitivity. 3.5-second silence threshold implemented by counting consecutive silent frames.

**Alternatives considered**:
- silero-vad: higher accuracy but requires torch model download and higher latency per call. Rejected for v1 (Minimal Footprint principle).
- pyannote.audio: designed for diarization, heavyweight. Rejected.

---

## Decision 6: Text Injection

**Decision**: `xdotool type --clearmodifiers --delay 0 -- "<text>"` via subprocess

**Rationale**: xdotool is already installed (`/usr/bin/xdotool`). `--clearmodifiers` prevents modifier key interference. `--delay 0` maximizes injection speed. For Unicode/special characters, pass via stdin or use `xdotool type --file -`. No Python binding needed.

**Caveats**:
- xdotool is X11-only; ydotool is the Wayland equivalent (not installed, Wayland is out-of-scope for v1)
- Injection speed limit: some applications throttle rapid keystroke injection; the 250ms latency target is measured from word recognition to first keystroke sent, not confirmed display

**Alternatives considered**:
- AT-SPI text insertion: more reliable for accessibility-aware apps but complex; reserved for v2.
- Clipboard paste (xclip + xdotool key ctrl+v): faster for long texts but disruptive (overwrites clipboard). Used only for the no-field-focused fallback.

---

## Decision 7: Active Field / Password Detection

**Decision**: `pyatspi` (AT-SPI2, already installed at version 1.9.0) for focused widget role detection

**Rationale**: pyatspi is already installed. `pyatspi.Registry.getDesktop(0)` + focused object role check detects `pyatspi.ROLE_PASSWORD_TEXT` to identify masked fields before injection begins.

**Caveats**:
- Some Electron apps and terminals expose limited AT-SPI trees; if role query fails or times out (>50ms), default to safe injection (allow) with a log warning
- AT-SPI2 accessibility daemon (`at-spi2-core`) must be running; it is started automatically by most desktop environments

**Alternatives considered**:
- `xdotool getactivewindow getwindowname`: gives window title only, cannot detect field type. Rejected for password detection.

---

## Decision 8: HUD Overlay

**Decision**: PyGObject/GTK4 floating window in a dedicated thread, communicating via GLib.idle_add

**Rationale**: GTK4 Python bindings (PyGObject) provide the required borderless, always-on-top, focus-stealing-prevented window. Window type hint `Gdk.SurfaceTypeHint.TOOLTIP` or `Gdk.SurfaceTypeHint.POPUP_MENU` prevents focus stealing. GTK main loop runs in a dedicated daemon thread; cross-thread UI updates go through `GLib.idle_add()`.

**Caveats**:
- GTK4 requires `python3-gi` and `gir1.2-gtk-4.0` system packages (apt)
- Window position must be polled/updated when focus changes; AT-SPI cursor coordinates used for anchoring

**Alternatives considered**:
- tkinter: simpler but cannot reliably prevent focus stealing or set always-on-top on all compositors. Rejected.
- Qt (PyQt6/PySide6): not installed, heavier dependency. Rejected.

---

## Decision 9: Configuration

**Decision**: TOML format at `~/.config/dictawave/config.toml` using `tomllib` (Python 3.11+ stdlib)

**Rationale**: Python 3.12 includes `tomllib` in the stdlib (read-only). For writes, use `tomli-w`. XDG-compliant path as mandated by constitution.

**Config keys (minimum)**:
```toml
[hotkey]
key = ""          # populated by installer (e.g. "KEY_RIGHTCTRL")
double_tap_ms = 300

[stt]
model = "turbo"   # openai-whisper model name
device = "auto"   # "auto" | "cuda" | "cpu"
language = "en"   # whisper language code

[cloud_fallback]
enabled = false
endpoint = ""     # must be https://

[daemon]
vad_silence_seconds = 3.5
vad_aggressiveness = 2    # 0-3; webrtcvad aggressiveness level
```

---

## Decision 10: Syslog Logging

**Decision**: Python `logging` module with `logging.handlers.SysLogHandler`

**Rationale**: Routes all daemon events (session start/end, errors, STT failures) to `/dev/log` (syslog). Viewable via `journalctl -t dictawave` when running as a systemd user service. No log file needed.

---

## System Dependencies Summary

| Dependency | Status | Install |
|---|---|---|
| openai-whisper | installed (20250625) | - |
| PyTorch + CUDA | installed (2.12+cu130) | - |
| pyatspi | installed (1.9.0) | - |
| xdotool | installed (/usr/bin) | - |
| notify-send | installed (/usr/bin) | - |
| xclip | installed (/usr/bin) | - |
| sounddevice | not installed | `pip install sounddevice` |
| python-evdev | not installed | `pip install evdev` |
| webrtcvad | not installed | `pip install webrtcvad` |
| PyGObject/GTK4 | not installed | `sudo apt install python3-gi gir1.2-gtk-4.0` |
| tomli-w | not installed | `pip install tomli-w` |
