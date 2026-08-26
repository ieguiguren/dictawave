# Quickstart & Validation Guide: Double-Tap Voice Dictation Hotkey

**Branch**: `001-double-tap-dictation` | **Date**: 2026-06-13

This guide covers how to install, run, and validate that the daemon works end-to-end. It is not an implementation guide; see `tasks.md` for implementation steps.

---

## Prerequisites

1. Linux with X11 session (Wayland is out of scope for v1)
2. NVIDIA GPU with CUDA drivers (optional but recommended; falls back to CPU)
3. Microphone accessible to the current user
4. Python 3.12 (system), `openai-whisper` and `PyTorch+CUDA` already installed
5. Run `python3 -c "import whisper; whisper.load_model('turbo', device='cuda')"` once to download the turbo model (~1.5GB) — subsequent loads use the cache

---

## Install

```bash
# Install system dependencies
sudo apt install python3-gi gir1.2-gtk-4.0 libgtk-4-dev

# Install Python dependencies
pip install --user sounddevice evdev webrtcvad tomli-w

# Run the installer (interactive key selection)
./install.sh

# After install, log out and back in so the 'input' group takes effect
```

---

## Start the Daemon

```bash
# Daemon runs automatically at login via systemd; to start now:
systemctl --user start dictawave

# Verify it is running:
systemctl --user status dictawave

# Watch live logs:
journalctl --user -t dictawave -f
```

---

## Validation Scenarios

### SC-V1: Core Dictation Flow
**Setup**: Open a text editor (gedit, Kate, VS Code) and place cursor in a text field.
**Steps**:
1. Double-tap the configured trigger key within 300ms.
2. Speak a sentence: "Hello comma this is a test period"
3. Wait for silence (or double-tap again to stop).

**Expected**:
- HUD overlay appears within 100ms of the second key press (SC-003)
- Words appear in the text field in real time; each word visible within 250ms (SC-001)
- "Hello, this is a test." appears (punctuation keywords resolved, SC-005)
- HUD disappears within 500ms of 3.5s silence (SC-006)

**Verify via log**: `journalctl --user -t dictawave | grep "session"` shows session start and end events.

---

### SC-V1b: Auto-Start After Reboot
**Setup**: Daemon has been installed and enabled.
**Steps**:
1. Reboot the machine.
2. Log in as the same user.
3. Without running any manual command, double-tap the trigger key.

**Expected**: Dictation activates immediately — the daemon started automatically at login. Verify with `systemctl --user is-active dictawave` (should print `active`).

---

### SC-V2: Single-Press Pass-Through
**Setup**: Focus a terminal. Configure trigger key as e.g. Right Ctrl.
**Steps**:
1. Press the trigger key once.

**Expected**: Nothing happens (no HUD, no dictation). Keypress reaches the terminal normally (SC-008).

---

### SC-V3: VAD Auto-Stop
**Setup**: Open a text field, activate dictation (double-tap).
**Steps**:
1. Speak one sentence, then stay silent.

**Expected**: Session ends automatically; HUD closes within 500ms of the 3.5s silence threshold (SC-006).

---

### SC-V4: No Text Field Focused (Clipboard Fallback)
**Setup**: Click on the desktop (no focused text field).
**Steps**:
1. Double-tap to start dictation.
2. Speak a sentence.
3. Wait for VAD timeout.

**Expected**:
- HUD appears and dictation runs normally.
- Session ends; a desktop notification appears: "Dictation copied to clipboard."
- `xclip -selection clipboard -o` outputs the spoken text.

---

### SC-V5: Password Field Rejection
**Setup**: Open a login form or `passwd` terminal prompt.
**Steps**:
1. Click into a password field (masked input).
2. Double-tap to start dictation.

**Expected**: Dictation does not activate (or activates and immediately ends); a desktop notification appears: "Dictation not supported in password fields."

---

### SC-V6: Idle Resource Usage
**Setup**: Daemon running, no active session.
**Steps**:
1. `top -p $(systemctl --user show -p MainPID --value dictawave)` for 60 seconds.

**Expected**: CPU usage below 1%, RSS memory below 50MB (SC-002).

---

### SC-V7: STT Engine Unavailable
**Setup**: Temporarily rename the whisper model cache to simulate unavailability.
**Steps**:
1. `mv ~/.cache/whisper ~/.cache/whisper.bak`
2. Restart daemon: `systemctl --user restart dictawave`
3. Double-tap to activate dictation.

**Expected**:
- Desktop notification: "Dictation unavailable: STT engine could not load."
- Trigger key continues to pass through (SC-007).
- Restore: `mv ~/.cache/whisper.bak ~/.cache/whisper`; daemon auto-recovers on next activation.

---

### SC-V8: GPU Acceleration Confirmed
**Steps**:
1. `journalctl --user -t dictawave | grep -i "device"` after first dictation.

**Expected**: Log line shows `device=cuda` (or `device=cpu` if no CUDA available).

---

## Reconfigure Trigger Key

```bash
dictawave --reconfigure     # Interactive key detection; rewrites config; restarts daemon
# OR edit directly:
nano ~/.config/dictawave/config.toml   # Change [hotkey] key = "KEY_RIGHTALT"
systemctl --user restart dictawave
```

---

## Uninstall

```bash
./install.sh --uninstall
# Config preserved at ~/.config/dictawave/config.toml
# Remove manually if desired: rm -rf ~/.config/dictawave/
```
