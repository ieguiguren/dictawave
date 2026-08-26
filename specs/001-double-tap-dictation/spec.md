# Double-Tap Voice Dictation Hotkey

## Overview

A system-wide voice dictation capability that activates on a user-configured double-tap hotkey. When triggered, the system captures audio from the microphone, transcribes it using a local speech-to-text engine, and injects the resulting text in real time into whatever application and text field the user has focused. Dictation stops when the user double-taps the hotkey again, or automatically after a period of silence.

## Clarifications

### Session 2026-06-13

- Q: When no focusable text field is active and the session ends, what happens to the transcript? → A: Copy the complete transcript to the system clipboard and send a desktop notification informing the user the text is there.
- Q: After the STT engine transcribes a chunk of audio, what happens to the raw audio data? → A: Immediately discard; no audio is persisted, buffered beyond the transcription call, or written to disk at any point.
- Q: When the focused field is a password or masked input, what should the system do? → A: Detect masked/password fields, skip text injection, and send a desktop notification informing the user that dictation is not supported in password fields.
- Q: Should the daemon produce a persistent log of its activity for diagnosis? → A: Log to syslog (system log); no separate log file.
- Q: When a cloud STT fallback endpoint is configured, what security requirement applies to the connection? → A: TLS required; the daemon MUST refuse to send audio to a plain HTTP endpoint.

## User Scenarios & Testing *(mandatory)*

### P1: Core Dictation Flow
User wants to dictate text into any application without switching tools or using a mouse.

1. **Given** the daemon is running and the trigger key is configured, **When** the user double-taps the trigger key within 300ms, **Then** dictation mode activates, a floating overlay appears near the text cursor, and audio capture begins immediately.
2. **Given** dictation is active, **When** the user speaks, **Then** transcribed words appear in real time inside the active text field, with each word visible within 250ms of being recognized.
3. **Given** dictation is active, **When** the user double-taps the trigger key again, **Then** audio capture stops, the final transcript is committed to the active field, and the overlay disappears.
4. **Given** dictation is active, **When** no speech is detected for 3.5 continuous seconds, **Then** the session ends automatically, the final transcript is committed, and the overlay disappears.

---

### P2: Single Key Press Pass-Through
User relies on the trigger key for other tasks and must not trigger dictation accidentally.

1. **Given** the daemon is running, **When** the user presses the trigger key once, **Then** the key event passes through to the active application unmodified and dictation does not activate.

---

### P3: Hotkey Configuration at Install
User wants to choose their own trigger key instead of accepting a hardcoded default.

1. **Given** the installer is running, **When** the user is prompted and presses their preferred key, **Then** the installer captures the key, displays its name for confirmation, and saves it to the configuration file before completing.
2. **Given** the trigger key is saved, **When** the daemon starts, **Then** the configured key is used for double-tap detection.

---

### P4: Focus-Aware Text Injection
User switches focus to a different application during an active dictation session.

1. **Given** dictation is active in Application A, **When** the user clicks into Application B, **Then** the overlay repositions to the new cursor location and all subsequent transcribed text is injected into Application B.

---

### Edge Cases

- What happens when the trigger key is double-tapped but no focusable text field exists? The session runs normally; when it ends, the complete transcript is copied to the system clipboard and a desktop notification informs the user that the text is available in their clipboard.
- What happens if the local STT engine is not running when dictation is triggered? The system displays a desktop notification explaining the engine is unavailable, skips audio capture, and returns the trigger key to pass-through mode without crashing.
- What happens if microphone access is denied by the operating system? The system displays a system alert directing the user to grant microphone permissions; dictation mode does not activate.
- What happens during a cloud STT fallback session when the network drops? The system commits any partial transcript already received, switches to a configured local model if available, or notifies the user that dictation is unavailable for the remainder of the session.
- What happens if the focused field is a password or masked input? Dictation is not supported in masked fields; the session ends immediately, no text is injected, and the user receives a notification explaining why.
- What happens if a very long dictation session (10+ minutes) is in progress? The session continues uninterrupted until the user manually stops it or the VAD timeout triggers; partial transcripts are committed progressively so no text is lost.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST activate dictation when the configured trigger key is double-tapped within the configured time window (default: 300ms).
- **FR-002**: A single press of the trigger key MUST be passed through to the active application unmodified; it MUST NOT trigger dictation.
- **FR-003**: The double-tap detection window MUST be user-configurable in the configuration file without reinstalling or recompiling the daemon.
- **FR-004**: The trigger key MUST be selected interactively during first-time installation via a key-detection prompt; no trigger key is hardcoded.
- **FR-005**: Transcribed words MUST appear in the currently focused text field in real time, word by word, as they are decoded.
- **FR-006**: Text injection MUST target the cursor position of the focused application without requiring any application-specific plugin or integration. If the focused field is a password or otherwise masked input, the system MUST skip injection, end the session, and notify the user that dictation is not supported in password fields.
- **FR-007**: A floating, borderless, always-on-top overlay MUST be displayed near the active text cursor while dictation is active; it MUST NOT steal keyboard focus from the target application.
- **FR-008**: The overlay MUST display a live visual indicator reflecting the current microphone input volume (amplitude).
- **FR-009**: Dictation MUST stop and the session MUST be committed when the user double-taps the trigger key a second time.
- **FR-010**: Dictation MUST stop automatically after 3.5 seconds of continuous silence (no detected speech activity).
- **FR-011**: Audio capture MUST begin only after a valid double-tap is detected and MUST stop as soon as the session ends; no background audio recording is permitted at any other time. Raw audio data MUST be discarded immediately after each transcription call; no audio is persisted to disk, retained in memory beyond the transcription call, or logged at any point.
- **FR-012**: The system MUST process audio and perform transcription locally by default using the installed local speech-to-text engine.
- **FR-013**: The STT engine MUST translate spoken punctuation keywords into the corresponding punctuation characters (e.g., "comma" produces ",", "period" produces ".", "question mark" produces "?").
- **FR-014**: If the user moves focus to a different application during an active dictation session, the overlay MUST reposition to the new cursor location and subsequent text MUST be injected into the newly focused application.
- **FR-015**: If the STT engine is unavailable or crashes, the system MUST notify the user via a desktop notification and return to idle state without crashing; the trigger key MUST continue to pass through normally.
- **FR-016**: If microphone access is denied, the system MUST display a system alert guiding the user to grant microphone permissions; the daemon MUST NOT crash.
- **FR-017**: A cloud STT endpoint MAY be configured as an optional fallback; the system MUST use local processing by default even when a cloud endpoint is configured. The daemon MUST refuse to connect to a cloud endpoint that does not use TLS (HTTPS); plain HTTP endpoints MUST be rejected at startup with a clear configuration error.
- **FR-018**: When a cloud STT fallback is active and the network is interrupted, the system MUST commit any partial transcript already received and either switch to a local model or notify the user that dictation is temporarily unavailable.
- **FR-019**: The daemon MUST run as a systemd user service, MUST start automatically every time the user logs in (including after a system reboot), and MUST restart automatically on crash or failure. The user must never need to start it manually after the initial installation.
- **FR-022**: The daemon MUST write operational events (session start, session end, errors, STT failures) to the system log (syslog); no separate log file is required.
- **FR-020**: The trigger key identity and the double-tap time window MUST be persisted in a user-accessible configuration file in the XDG Base Directory.
- **FR-021**: When a dictation session ends and no text field was focused throughout the session, the complete transcript MUST be copied to the system clipboard and a desktop notification MUST inform the user the text is available in their clipboard.

### Key Entities

- **Dictation Session**: A single activation-to-termination cycle; bounded by a double-tap trigger or VAD timeout; produces an incrementally committed transcript.
- **Trigger Configuration**: The user-selected key and the double-tap time window; persisted in the configuration file and loaded at daemon startup.
- **Transcript**: The text output of a dictation session; injected word by word into the target field as words are decoded; punctuation keywords are resolved before injection.
- **Overlay (HUD)**: The floating visual element shown during an active session; displays microphone volume feedback; anchored near the active cursor; dismissed when the session ends.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Transcribed text appears in the active field within 250ms of a word being recognized, measured from word-completion detection to character appearance on screen.
- **SC-002**: The daemon consumes less than 1% CPU and less than 50MB of memory while idle (no active dictation session in progress).
- **SC-003**: Double-tap activation completes (overlay visible, audio capture started) within 100ms of the second key press being detected.
- **SC-004**: Dictation works in any application that accepts keyboard input, with zero application-specific configuration required.
- **SC-005**: At least 95% of spoken punctuation keywords ("comma", "period", "question mark", "exclamation mark", "colon", "new line") are correctly translated to the corresponding characters.
- **SC-006**: The session ends and the overlay closes within 500ms of the 3.5-second VAD silence threshold being reached.
- **SC-007**: The daemon restores normal trigger-key pass-through behavior within 2 seconds of an STT engine failure or a network interruption during a cloud fallback session.
- **SC-008**: A single trigger key press causes zero activation events across 100 consecutive single-press tests (false-activation rate = 0%).
- **SC-009**: After a system reboot and user login, the daemon is active and ready to receive a double-tap without any manual intervention from the user.

## Assumptions

- The target platform is Linux desktop (X11 primary; Wayland support is a future consideration and not in scope for this version).
- A local speech-to-text engine compatible with the system must be installed and running before the first dictation session; the installer does not bundle a specific STT model by default.
- The user's account is a member of the appropriate system group that grants access to input hardware devices; the installer documents how to add the user to this group if needed.
- Only one dictation session may be active at a time; simultaneous multi-session dictation is out of scope.
- Mobile platforms and non-Linux operating systems are out of scope for this version.
- Spoken punctuation keyword support is limited to common English-language punctuation for this version; multi-language punctuation dictation is out of scope.
- The system is designed for single-user desktop use; multi-user or remote desktop session support is out of scope.
