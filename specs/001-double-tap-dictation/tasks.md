---
description: "Task list for Double-Tap Voice Dictation Hotkey"
---

# Tasks: Double-Tap Voice Dictation Hotkey

**Input**: Design documents from `/specs/001-double-tap-dictation/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/

**Tests**: Included — plan.md specifies pytest unit tests and an integration test for the session flow.

**Organization**: Tasks are grouped by user story (P1–P4) to enable independent implementation and testing.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1–US4)
- Exact file paths included in each description

## Path Conventions

Single project at repository root: `dictawave/` for source, `tests/` for tests, per plan.md.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Project initialization and dependency setup

- [X] T001 Create source layout: `dictawave/__init__.py`, `dictawave/__main__.py`, and `tests/unit/`, `tests/integration/` directories per plan.md
- [X] T002 Create `pyproject.toml` at repo root declaring Python 3.12, console entry point `dictawave = "dictawave.__main__:main"`, and runtime deps (sounddevice, evdev, webrtcvad, tomli-w, PyGObject) and dev deps (pytest)
- [X] T003 [P] Verify and document system prerequisites in `README.md`: confirm `openai-whisper`, `torch+cuda`, `pyatspi`, `xdotool`, `xclip`, `notify-send` are present; list apt packages `python3-gi gir1.2-gtk-4.0`
- [X] T004 [P] Configure linting/formatting: add `ruff` config to `pyproject.toml`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core infrastructure required by ALL user stories — config, logging, notifications, daemon state machine skeleton

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T005 [P] Implement config loader and validator in `dictawave/config.py`: load `~/.config/dictawave/config.toml` via `tomllib`, apply defaults, enforce validation rules from `contracts/config-schema.md` (non-empty key, double_tap_ms 50–2000, https-only endpoint, vad_silence_seconds 0.5–30.0, vad_aggressiveness 0–3); raise/exit code 1 on invalid config
- [X] T006 [P] Implement syslog logging setup in `dictawave/notify.py` or `dictawave/logging_setup.py`: configure `logging` with `SysLogHandler`, identifier `dictawave`, level from config (FR-022)
- [X] T007 [P] Implement desktop notification wrapper in `dictawave/notify.py`: `notify(title, body)` shelling out to `notify-send` (used by FR-015, FR-016, FR-021, password-field guard)
- [X] T008 Define in-memory data structures in `dictawave/types.py`: `DictationSession`, `AudioChunk`, `TranscriptChunk`, `TriggerConfiguration`, and `DaemonState` enum (IDLE/DICTATING/COMMITTING) per data-model.md
- [X] T009 Implement daemon skeleton and state machine in `dictawave/daemon.py`: IDLE↔DICTATING↔COMMITTING transitions, thread-safe `queue.Queue` wiring between audio/STT/inject threads, clean shutdown on SIGTERM (exit 0), config-error exit (1), hardware-error exit (2) per contracts/systemd-service.md
- [X] T010 Implement entry point in `dictawave/__main__.py`: parse `--reconfigure` flag, load config (T005), set up logging (T006), instantiate and run daemon (T009)

**Checkpoint**: Foundation ready — config, logging, notifications, and daemon shell exist. User stories can now begin.

---

## Phase 3: User Story 1 - Core Dictation Flow (Priority: P1) 🎯 MVP

**Goal**: Double-tap activates dictation; audio is captured, transcribed locally on GPU, and injected word-by-word into the focused field; session ends on second double-tap or 3.5s silence; HUD shows live volume.

**Independent Test**: Open a text editor, double-tap the trigger key, speak "hello comma this is a test period", confirm "hello, this is a test." appears in real time and the HUD shows/hides correctly (quickstart SC-V1, SC-V3).

### Tests for User Story 1

- [X] T011 [P] [US1] Unit test double-tap detection in `tests/unit/test_hotkey.py`: two KEY_DOWN within window → trigger; key-repeat (value=2) filtered; single press → no trigger
- [X] T012 [P] [US1] Unit test VAD silence counting in `tests/unit/test_vad.py`: 3.5s of silent frames → timeout signal; speech resets counter
- [X] T013 [P] [US1] Unit test punctuation keyword resolution in `tests/unit/test_stt.py`: "comma"→",", "period"→".", "question mark"→"?", "new line"→"\n"
- [X] T014 [US1] Integration test full session flow in `tests/integration/test_session_flow.py`: mock audio + mocked whisper → assert IDLE→DICTATING→COMMITTING→IDLE and injected text ordering

### Implementation for User Story 1

- [X] T015 [P] [US1] Implement evdev key capture and double-tap state machine in `dictawave/hotkey.py`: enumerate `/dev/input/event*`, filter to devices reporting the configured key, emit activate/deactivate events; handle EACCES with hardware-error path (FR-001, FR-009)
- [X] T016 [P] [US1] Implement audio capture in `dictawave/audio.py`: sounddevice input stream 16kHz/int16/mono, 100ms (1600-frame) callback → `AudioChunk` queue; start on session begin, stop+close on session end; immediate buffer discard (FR-011); handle no-mic with system alert (FR-016)
- [X] T017 [P] [US1] Implement VAD wrapper in `dictawave/vad.py`: webrtcvad at configured aggressiveness, frame the PCM, count consecutive silent frames, raise timeout at `vad_silence_seconds` (FR-010)
- [X] T018 [US1] Implement STT engine in `dictawave/stt.py`: load `openai-whisper` model from config, auto-select `device="cuda"` with CPU fallback, log selected device (SC-V8); overlapping-chunk transcription with `word_timestamps=True`; resolve punctuation keywords (FR-005, FR-012, FR-013); discard audio after each call (FR-011); raise on model-load failure for graceful-degradation handling (FR-015)
- [X] T019 [US1] Implement text injection in `dictawave/injection.py`: `xdotool type --clearmodifiers --delay 0 -- <text>` via subprocess at cursor; handle Unicode via stdin (FR-005, FR-006)
- [X] T020 [US1] Implement GTK4 HUD in `dictawave/hud.py`: borderless always-on-top non-focus-stealing window (TOOLTIP/POPUP hint), GTK loop on daemon thread, `GLib.idle_add` updates; live amplitude (RMS) animation from audio thread; anchor near cursor; show on activate, hide on commit (FR-007, FR-008)
- [X] T021 [US1] Wire US1 pipeline in `dictawave/daemon.py`: connect hotkey→audio start→STT→injection→HUD; second double-tap and VAD timeout both route to COMMITTING; STT-unavailable returns to IDLE with notification + pass-through (FR-015, SC-V7)

**Checkpoint**: Core dictation works end-to-end — this is the MVP.

---

## Phase 4: User Story 2 - Single Key Press Pass-Through (Priority: P2)

**Goal**: A single press of the trigger key reaches the underlying application unmodified; only a double-tap activates dictation.

**Independent Test**: Focus a terminal, press the trigger key once, confirm the keypress reaches the terminal and no HUD/dictation occurs (quickstart SC-V2).

### Tests for User Story 2

- [X] T022 [P] [US2] Unit test pass-through in `tests/unit/test_hotkey.py`: single press emits no activate event and is not swallowed; 100 consecutive single presses → 0 activations (SC-008)

### Implementation for User Story 2

- [X] T023 [US2] Ensure non-grabbing key capture in `dictawave/hotkey.py`: read events without `device.grab()` so single presses pass through to applications; only the activation logic consumes the double-tap timing (FR-002)

**Checkpoint**: Single-press pass-through verified alongside US1.

---

## Phase 5: User Story 3 - Hotkey Configuration at Install (Priority: P3)

**Goal**: First-time installation interactively detects the user's chosen trigger key, confirms it, persists it to config, and sets up auto-start so dictation is ready after every reboot.

**Independent Test**: Run `./install.sh`, press a key when prompted, confirm it; verify `~/.config/dictawave/config.toml` contains the key and `systemctl --user is-enabled dictawave` reports enabled (quickstart SC-V1b, P3 scenario).

### Tests for User Story 3

- [X] T024 [P] [US3] Unit test config write in `tests/unit/test_config.py`: writing detected key via `tomli-w` round-trips through the loader; defaults populated; atomic temp-then-rename
- [X] T025 [P] [US3] Unit test key-name detection helper in `tests/unit/test_hotkey.py`: raw evdev event → KEY_* name string

### Implementation for User Story 3

- [X] T026 [US3] Implement config writer in `dictawave/config.py`: `write_config(path, trigger_config)` using `tomli-w`, atomic write, no overwrite without confirmation (contracts/config-schema.md installer write contract)
- [X] T027 [US3] Implement `--reconfigure` flow in `dictawave/__main__.py`: interactive key detection (reuse hotkey reader), confirm prompt, write config, restart service (FR-004, FR-003)
- [X] T028 [US3] Write `install.sh` at repo root per contracts/installer-cli.md: dependency check, `pip install --user` deps, interactive key detection + confirm loop, write config, add user to `input` group, install `/etc/udev/rules.d/99-dictawave.rules`, copy daemon to `~/.local/bin/dictawave`, support `--key` and `--model` flags; exit codes 0–3
- [X] T029 [US3] Create systemd unit and enable auto-start in `install.sh`: write `~/.config/systemd/user/dictawave.service` per contracts/systemd-service.md, run `systemctl --user enable --now dictawave` so the daemon auto-starts at every login/reboot and restarts on failure (FR-019, SC-009)
- [X] T030 [US3] Implement `--uninstall` in `install.sh`: stop+disable service, remove binary, remove udev rule + reload, preserve config (contracts/installer-cli.md)

**Checkpoint**: Installer configures the key and guarantees the daemon is always waiting after reboot.

---

## Phase 6: User Story 4 - Focus-Aware Text Injection (Priority: P4)

**Goal**: Mid-session focus changes re-anchor the HUD and redirect injection to the newly focused application; password/masked fields are detected and skipped; if no field is focused, the transcript goes to the clipboard with a notification.

**Independent Test**: Start dictation in app A, click into app B, confirm subsequent text lands in B and HUD repositions; click a password field and confirm rejection notification; dictate with desktop focused and confirm clipboard fallback (quickstart SC-V4, SC-V5, P4 scenario).

### Tests for User Story 4

- [X] T031 [P] [US4] Unit test focus/role detection in `tests/unit/test_injection.py`: ROLE_PASSWORD_TEXT → skip+notify; normal role → inject; AT-SPI query failure/timeout → default to allow with warning
- [X] T032 [P] [US4] Unit test clipboard fallback in `tests/unit/test_injection.py`: no focused field → transcript routed to clipboard writer, not xdotool

### Implementation for User Story 4

- [X] T033 [US4] Implement focused-field inspection in `dictawave/injection.py`: pyatspi query of focused widget role with ≤50ms timeout; detect `ROLE_PASSWORD_TEXT` → skip injection, end session, notify (FR-006, SC-V5)
- [X] T034 [US4] Implement focus-tracking re-anchor in `dictawave/daemon.py` + `dictawave/hud.py`: on focus change during session, update target window/cursor and reposition HUD; redirect injection target (FR-014)
- [X] T035 [US4] Implement clipboard fallback in `dictawave/clipboard.py`: when no text field was focused at session end, write full transcript via `xclip -selection clipboard` and notify "Dictation copied to clipboard" (FR-021, SC-V4)

**Checkpoint**: All four user stories independently functional.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Cloud fallback, hardening, docs, and full validation

- [X] T036 [P] Implement optional cloud STT fallback in `dictawave/stt.py`: only when `cloud_fallback.enabled`; reject non-https endpoint at startup (FR-017); on network drop commit partial transcript and switch to local or notify (FR-018)
- [X] T037 [P] Update `README.md` with install, reconfigure, uninstall, and troubleshooting (input group, AT-SPI availability)
- [X] T038 [P] Add idle resource guard verification notes and ensure audio stream is fully closed when IDLE (SC-002, SC-V6)
- [X] T039 Run full `quickstart.md` validation pass (SC-V1 through SC-V8) and record results
- [X] T040 Security/privacy review: confirm no audio persisted anywhere, syslog contains no transcript content, https enforced (FR-011, FR-017)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — start immediately
- **Foundational (Phase 2)**: Depends on Setup — BLOCKS all user stories
- **User Stories (Phase 3–6)**: All depend on Foundational completion
  - US1 (P1) is the MVP and should be built first
  - US2 (P2) is a small refinement of the hotkey module (depends on US1's hotkey.py existing)
  - US3 (P3) is the installer/service — independent of US1/US2 internals, can proceed in parallel after Foundational
  - US4 (P4) extends injection + daemon — depends on US1's injection.py and daemon pipeline
- **Polish (Phase 7)**: Depends on all targeted user stories

### User Story Dependencies

- **US1 (P1)**: Foundational only
- **US2 (P2)**: Touches `hotkey.py` (created in US1) — sequence after T015
- **US3 (P3)**: Foundational only; reuses hotkey reader for key detection but installer/service files are independent
- **US4 (P4)**: Touches `injection.py` (created in US1, T019) and daemon pipeline (T021) — sequence after US1

### Within Each User Story

- Tests written first and expected to FAIL before implementation
- Models/types before services; services before pipeline wiring
- Story complete before moving to next priority

### Parallel Opportunities

- Setup: T003, T004 in parallel
- Foundational: T005, T006, T007 in parallel (different files); T008→T009→T010 sequential
- US1: T011–T013 tests in parallel; T015, T016, T017 implementations in parallel (separate files), then T018→T019→T020→T021
- US3 installer work can run concurrently with US1 if a second developer is available

---

## Parallel Example: User Story 1

```bash
# Tests first (parallel):
Task: "Unit test double-tap detection in tests/unit/test_hotkey.py"
Task: "Unit test VAD silence counting in tests/unit/test_vad.py"
Task: "Unit test punctuation keyword resolution in tests/unit/test_stt.py"

# Then independent modules (parallel):
Task: "Implement evdev key capture in dictawave/hotkey.py"
Task: "Implement audio capture in dictawave/audio.py"
Task: "Implement VAD wrapper in dictawave/vad.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup
2. Complete Phase 2: Foundational (CRITICAL — blocks all stories)
3. Complete Phase 3: User Story 1
4. **STOP and VALIDATE**: dictate into a text editor end-to-end (SC-V1)
5. Demo the MVP

### Incremental Delivery

1. Setup + Foundational → foundation ready
2. US1 → test → MVP dictation working
3. US2 → test → single-press pass-through confirmed
4. US3 → test → installer + always-on auto-start after reboot
5. US4 → test → focus-aware injection, password guard, clipboard fallback
6. Polish → cloud fallback, hardening, full quickstart validation

---

## Notes

- [P] tasks = different files, no dependencies
- [Story] label maps each task to its user story for traceability
- Audio must never be persisted — verify in T040
- Daemon must always be waiting after reboot — guaranteed by T029 (systemd enable), validated by SC-V1b
- Commit after each task or logical group
- Stop at any checkpoint to validate a story independently
