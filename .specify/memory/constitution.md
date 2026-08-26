<!--
SYNC IMPACT REPORT
==================
Version change: [TEMPLATE] → 1.0.0 (initial ratification)

Modified principles: N/A (first population of template)

Added sections:
- I. Configurable Hotkey
- II. Double-tap Activation
- III. System-wide Input Capture
- IV. Minimal Footprint
- V. Graceful Degradation
- Technical Constraints
- Installation & Distribution
- Governance

Removed sections: N/A

Templates requiring updates:
- plan-template.md: ✅ no changes needed (Constitution Check gates are generic)
- spec-template.md: ✅ no changes needed
- tasks-template.md: ✅ no changes needed

Follow-up TODOs:
- TODO(STT_BACKEND): Choose between local Whisper, cloud STT, or both at plan stage
- TODO(LANGUAGE): Confirm implementation language (Python 3.10+ vs Rust) at plan stage
- TODO(WAYLAND): Confirm Wayland support scope (X11 first, Wayland as stretch goal?)
-->

# DictaWave Constitution

## Core Principles

### I. Configurable Hotkey
The trigger key MUST be chosen by the user during installation via an interactive
detection step: the installer presents a prompt, the user presses any key, and the
installer captures and confirms it. No key is hardcoded. The selected key MUST be
persisted to the user configuration file before the installer completes.

**Rationale**: different keyboards and workflows require different keys; forcing a
default creates conflicts with existing shortcuts.

### II. Double-tap Activation
Dictation mode MUST activate ONLY when the trigger key is pressed twice within a
configurable time window (default: < 1 second / 1000 ms). A single press MUST pass
through to the underlying application unmodified. The double-tap window MUST be
user-configurable in the config file without reinstalling.

**Rationale**: prevents accidental activation; single-press pass-through ensures
the chosen key retains its normal function.

### III. System-wide Input Capture
The daemon MUST intercept the trigger key globally, regardless of which application
has focus. Transcribed text MUST be injected into the currently active window at
the cursor position. No application-specific integrations or plugins are permitted;
the injection mechanism MUST be generic (xdotool / ydotool / AT-SPI).

**Rationale**: a dictation tool is only useful if it works everywhere.

### IV. Minimal Footprint
The background daemon MUST consume negligible CPU and memory while idle (no
active dictation). Audio capture MUST start ONLY after a valid double-tap is
detected and MUST stop as soon as the user signals end-of-dictation or a timeout
is reached. No continuous background audio recording is permitted under any
circumstances.

**Rationale**: respects user privacy and system resources; continuous recording
would be a deal-breaker for privacy-conscious users.

### V. Graceful Degradation
If the STT backend is unavailable (network down, model not loaded, service crashed),
the daemon MUST notify the user clearly (desktop notification or log) and MUST NOT
crash. The trigger key MUST remain in pass-through mode when dictation is
non-operational. Recovery MUST be automatic when the backend becomes available again.

**Rationale**: a crashed daemon that swallows the trigger key is worse than no
dictation tool at all.

## Technical Constraints

- **Target platform**: Linux (X11 primary; Wayland support is a stretch goal)
- **Key capture**: evdev (via `/dev/input`) or X11 XGrab API; ydotool for Wayland
- **STT backend**: local Whisper (offline) or configurable cloud endpoint
- **Text injection**: xdotool (X11), ydotool (Wayland), or AT-SPI accessibility bus
- **Configuration file**: `~/.config/dictawave/config.toml` (XDG Base Dir compliant)
- **Daemon lifecycle**: systemd user service (`~/.config/systemd/user/dictawave.service`)
- TODO(LANGUAGE): implementation language (Python 3.10+ vs Rust) confirmed at plan stage
- TODO(STT_BACKEND): default STT backend confirmed at plan stage

## Installation & Distribution

The installer MUST perform these steps in order:

1. Install daemon binary and dependencies.
2. Present an interactive key-detection prompt: "Press the key you want to use for
   dictation." Capture the raw key event.
3. Display the detected key name and ask the user to confirm or retry.
4. Write the confirmed key to `~/.config/dictawave/config.toml`.
5. Enable and start the systemd user service.
6. Print a success message with instructions for changing the key later.

The installer MUST NOT complete successfully without a confirmed trigger key. A
`--key <name>` CLI flag MAY be provided for non-interactive/scripted installs.

## Governance

- This constitution supersedes all other practices and informal agreements.
- All implementation decisions MUST reference at least one principle above.
- Additional complexity (extra dependencies, background threads, new APIs) MUST be
  justified in writing against Principle IV (Minimal Footprint).
- Amendments require: (a) documenting the rationale, (b) incrementing the version
  per semver rules, (c) updating `LAST_AMENDED_DATE`.
- Compliance reviewed at the start of every implementation plan (`/speckit-plan`).

**Version**: 1.0.0 | **Ratified**: 2026-06-13 | **Last Amended**: 2026-06-13
