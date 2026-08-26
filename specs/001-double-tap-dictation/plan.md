# Implementation Plan: Double-Tap Voice Dictation Hotkey

**Branch**: `001-double-tap-dictation` | **Date**: 2026-06-13 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-double-tap-dictation/spec.md`

---

## Summary

A system-wide Linux voice dictation daemon triggered by a user-configured double-tap hotkey. The daemon intercepts key events globally via evdev, captures 16kHz mono PCM audio via sounddevice, transcribes locally using `openai-whisper` with CUDA acceleration (RTX 5070), and injects transcribed text word-by-word into the active application via xdotool. A GTK4 floating HUD provides live audio volume feedback. The daemon runs as a systemd user service and logs to syslog.

---

## Technical Context

**Language/Version**: Python 3.12 (system-installed)

**Primary Dependencies**:
- `openai-whisper 20250625` + PyTorch 2.12+cu130 (installed) — STT engine with CUDA
- `sounddevice` (pip) — audio capture, 16kHz/16-bit mono, 100ms callbacks
- `evdev` (pip) — global key capture via `/dev/input`
- `webrtcvad` (pip) — voice activity detection, 3.5s silence threshold
- `PyGObject/GTK4` (apt: `python3-gi gir1.2-gtk-4.0`) — floating HUD overlay
- `pyatspi 1.9.0` (installed) — focused widget role detection (password field guard)
- `tomli-w` (pip) — TOML config writes; stdlib `tomllib` for reads
- `xdotool` (installed at `/usr/bin`) — text injection into active window
- `xclip` (installed at `/usr/bin`) — clipboard fallback
- `notify-send` (installed at `/usr/bin`) — desktop notifications

**Storage**: `~/.config/dictawave/config.toml` (TOML, XDG Base Dir). No database. No audio files persisted.

**Testing**: `pytest` with `unittest.mock` for unit tests; manual integration tests per `quickstart.md`

**Target Platform**: Linux desktop, X11 (Wayland out of scope for v1)

**Project Type**: Desktop daemon (single-process, multi-threaded, systemd user service)

**Performance Goals**:
- Text injection within 250ms of word recognition (SC-001)
- Activation within 100ms of second key press (SC-003)
- Idle CPU < 1%, idle RSS < 50MB (SC-002)

**Constraints**:
- No background audio recording (Constitution IV)
- Raw audio discarded immediately after each transcription call (FR-011)
- Cloud fallback endpoint must use TLS; plain HTTP rejected at startup (FR-017)
- Single active session at a time

**Scale/Scope**: Single-user desktop daemon; no concurrency beyond its own thread model

---

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked post-design.*

| Principle | Requirement | Status | Evidence |
|---|---|---|---|
| I. Configurable Hotkey | Key set by user at install; none hardcoded | PASS | installer-cli.md: interactive key detection step 3-4; config.toml `key` field has no default |
| II. Double-tap Activation | Single press passes through; double-tap window user-configurable | PASS | FR-001, FR-002, FR-003; config `double_tap_ms` (50-2000ms range) |
| III. System-wide Input Capture | evdev intercepts globally; xdotool injects generically | PASS | research.md Decision 3 (python-evdev); Decision 6 (xdotool); no app-specific plugins |
| IV. Minimal Footprint | Audio only during session; immediate discard after transcription | PASS | FR-011 (audio discard); SC-002 (<1% CPU idle); sounddevice stream opened/closed per session |
| V. Graceful Degradation | STT unavailable → notify + pass-through; no crash | PASS | FR-015, FR-016, FR-018; daemon state machine returns to IDLE on all error paths |

**TODO(LANGUAGE)**: Python 3.12. Resolved.
**TODO(STT_BACKEND)**: `openai-whisper` with `device="cuda"` (RTX 5070 detected). Resolved.

**Post-design re-check**: All five principles satisfied. No violations requiring justification.

---

## Project Structure

### Documentation (this feature)

```text
specs/001-double-tap-dictation/
├── plan.md              # This file
├── research.md          # Phase 0 — technology decisions
├── data-model.md        # Phase 1 — entities, state machine, thread model
├── quickstart.md        # Phase 1 — validation guide
├── contracts/
│   ├── config-schema.md     # config.toml schema + validation rules
│   ├── systemd-service.md   # systemd unit contract + exit codes
│   └── installer-cli.md     # install.sh CLI contract
└── tasks.md             # Phase 2 output (/speckit-tasks — not yet created)
```

### Source Code (repository root)

```text
dictawave/
├── __init__.py
├── __main__.py          # Entry point: parse args, load config, start daemon
├── daemon.py            # State machine (IDLE / DICTATING / COMMITTING)
├── hotkey.py            # evdev reader + double-tap detection
├── audio.py             # sounddevice capture → AudioChunk queue
├── vad.py               # webrtcvad wrapper; 3.5s silence detection
├── stt.py               # openai-whisper interface; CUDA auto-select; chunk transcription
├── injection.py         # xdotool text injection; password field guard via pyatspi
├── hud.py               # GTK4 floating overlay; amplitude animation
├── config.py            # tomllib load + validation; tomli-w write
├── clipboard.py         # xclip clipboard write + notify-send notification
└── notify.py            # notify-send wrapper

tests/
├── unit/
│   ├── test_hotkey.py       # double-tap state machine, key-repeat filtering
│   ├── test_vad.py          # silence detection frame counting
│   ├── test_stt.py          # transcription chunking, punctuation keyword resolution
│   ├── test_injection.py    # password field detection, xdotool command construction
│   └── test_config.py       # validation rules, TOML parse/write
└── integration/
    └── test_session_flow.py # full session: double-tap → audio → STT → injection

install.sh               # Interactive installer (see contracts/installer-cli.md)
uninstall-voicekey.sh    # Existing VoiceKey removal script
pyproject.toml           # Project metadata + dependency list
```

---

## Complexity Tracking

No constitution violations. No complexity justification required.
