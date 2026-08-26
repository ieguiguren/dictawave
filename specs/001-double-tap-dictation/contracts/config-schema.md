# Contract: config.toml Schema

**File**: `~/.config/dictawave/config.toml`
**Format**: TOML (parsed by Python `tomllib` stdlib)

## Full Schema with Defaults

```toml
[hotkey]
key = ""                     # REQUIRED — evdev KEY_* name (e.g. "KEY_RIGHTCTRL")
double_tap_ms = 300          # int, 50–2000

[stt]
model = "turbo"              # str — openai-whisper model name
device = "auto"              # "auto" | "cuda" | "cpu"
language = "en"              # str — BCP-47 code

[cloud_fallback]
enabled = false              # bool — use a remote Whisper endpoint instead of/alongside local
endpoint = ""                # str — must start with "https://" if non-empty
api_key = ""                 # str — sent as "Authorization: Bearer <key>" if non-empty
model = "whisper-1"          # str — model name sent to the endpoint

[daemon]
vad_silence_seconds = 3.5   # float, 0.5–30.0
vad_aggressiveness = 2       # int, 0–3
log_level = "INFO"           # "DEBUG" | "INFO" | "WARNING" | "ERROR"

[injection]
method = "paste"             # "paste" (clipboard+Ctrl+V, best for accents) | "type"
type_delay_ms = 12           # per-char delay for "type"; 0 mangles accented chars
```

## Validation Rules

| Key | Rule | Error |
|---|---|---|
| `hotkey.key` | Non-empty, valid evdev KEY_* constant | Daemon exits with code 1 |
| `hotkey.double_tap_ms` | Integer 50–2000 | Daemon exits with code 1 |
| `cloud_fallback.endpoint` | Empty OR starts with `https://` | Daemon exits with code 1 |
| `cloud_fallback.model` | Non-empty if `enabled = true` | Daemon exits with code 1 |
| `daemon.vad_silence_seconds` | Float 0.5–30.0 | Daemon exits with code 1 |
| `daemon.vad_aggressiveness` | Integer 0–3 | Daemon exits with code 1 |
| `injection.method` | `"paste"` or `"type"` | Daemon exits with code 1 |
| `injection.type_delay_ms` | Integer 0–200 | Daemon exits with code 1 |

## Installer Write Contract

The installer writes this file atomically (write to temp, rename) after key detection. It MUST NOT overwrite an existing file without user confirmation. The `[hotkey] key` field is the only field the installer populates; all other fields are written with their documented defaults.
