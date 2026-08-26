# Data Model: Double-Tap Voice Dictation Hotkey

**Branch**: `001-double-tap-dictation` | **Date**: 2026-06-13

---

## Daemon State Machine

The daemon operates as a state machine with three states:

```
IDLE ──(double-tap detected)──► DICTATING ──(double-tap / VAD timeout / error)──► COMMITTING
  ▲                                                                                      │
  └──────────────────────────────────────────────────────────────────────────────────────┘
```

| State | Description | Allowed Transitions |
|---|---|---|
| `IDLE` | Daemon running, key events monitored, no audio capture | → `DICTATING` on valid double-tap |
| `DICTATING` | Audio capture active, STT running, text injecting | → `COMMITTING` on second double-tap, VAD timeout, or STT error |
| `COMMITTING` | Flushing final transcript chunk, stopping audio, closing HUD | → `IDLE` once cleanup complete |

**Error states** (transition back to `IDLE` from any state):
- STT engine unavailable at activation time: emit notification, stay/return `IDLE`
- Microphone access denied: emit system alert, stay/return `IDLE`
- Password field detected on injection: emit notification, transition to `COMMITTING` (discard pending transcript)

---

## Entities

### DictationSession

Represents a single activation-to-commit cycle. Lives entirely in memory; not persisted.

| Field | Type | Description |
|---|---|---|
| `session_id` | `uuid` | Unique ID for this session (used in syslog entries) |
| `started_at` | `float` | Unix timestamp of double-tap activation |
| `ended_at` | `float \| None` | Unix timestamp of session end; None while active |
| `end_reason` | `str \| None` | `"manual"` / `"vad_timeout"` / `"error"` / `"password_field"` |
| `target_window_id` | `int \| None` | X11 window ID of the target at activation time |
| `target_field_role` | `str \| None` | AT-SPI role string of focused widget; `None` if detection failed |
| `transcript_chunks` | `list[str]` | Ordered list of committed text chunks injected so far |
| `clipboard_fallback` | `bool` | True if no text field was focused; transcript went to clipboard |

### TriggerConfiguration

Loaded from config.toml at daemon startup. Immutable during runtime (daemon must restart to pick up config changes).

| Field | Type | Constraint |
|---|---|---|
| `key_code` | `str` | evdev key name (e.g. `"KEY_RIGHTCTRL"`); MUST be non-empty |
| `double_tap_ms` | `int` | 50–2000; default 300 |

### AudioChunk

In-memory buffer unit flowing from the audio capture thread to the STT thread. Never persisted.

| Field | Type | Description |
|---|---|---|
| `data` | `bytes` | Raw 16-bit little-endian PCM samples |
| `sample_rate` | `int` | Always 16000 |
| `channels` | `int` | Always 1 (mono) |
| `captured_at` | `float` | Unix timestamp of first sample in chunk |
| `is_final` | `bool` | True for the last chunk of a session (signals STT thread to flush) |

### TranscriptChunk

In-memory unit flowing from the STT thread to the injection thread. Never persisted.

| Field | Type | Description |
|---|---|---|
| `text` | `str` | Transcribed text with punctuation keywords already resolved |
| `is_final` | `bool` | True for the last chunk of a session |
| `source_session_id` | `uuid` | Back-reference to the owning DictationSession |

---

## Configuration File Schema

**Path**: `~/.config/dictawave/config.toml`

```toml
[hotkey]
key = ""                     # Required; set by installer. evdev key name.
double_tap_ms = 300          # Double-tap detection window in milliseconds (50–2000)

[stt]
model = "turbo"              # openai-whisper model: tiny/base/small/medium/large/turbo
device = "auto"              # "auto" detects CUDA at runtime; "cuda" / "cpu" to force
language = "en"              # BCP-47 language code passed to whisper.transcribe()

[cloud_fallback]
enabled = false              # Must be explicitly true to activate cloud STT
endpoint = ""                # HTTPS URL only; plain HTTP rejected at startup

[daemon]
vad_silence_seconds = 3.5   # Seconds of silence before auto-ending session (0.5–30.0)
vad_aggressiveness = 2       # webrtcvad aggressiveness: 0 (least) – 3 (most aggressive)
log_level = "INFO"           # Syslog level: DEBUG / INFO / WARNING / ERROR
```

**Validation rules**:
- `hotkey.key` MUST be a non-empty string matching a valid evdev KEY_* constant
- `hotkey.double_tap_ms` MUST be between 50 and 2000 (inclusive)
- `cloud_fallback.endpoint`, if non-empty, MUST start with `https://`
- `daemon.vad_silence_seconds` MUST be between 0.5 and 30.0
- Daemon refuses to start if validation fails; logs error to syslog and exits with code 1

---

## Thread Model

```
┌─────────────────────────────────────────────────────┐
│                   dictawave process                   │
│                                                      │
│  [evdev thread] ──key events──► [daemon thread]      │
│                                      │               │
│                               start/stop             │
│                                      │               │
│  [audio thread] ──AudioChunk──► [STT thread]         │
│       ▲               queue         │                │
│       │                      TranscriptChunk         │
│  sounddevice                        │                │
│  callback                    [inject thread]         │
│                                     │                │
│  [HUD thread]  ◄──GLib.idle_add─────┘                │
│   GTK4 loop        (show/hide/update amplitude)      │
└─────────────────────────────────────────────────────┘
```

All queues are `queue.Queue` (thread-safe). The daemon thread owns the state machine and coordinates start/stop signals to audio, STT, and inject threads.
