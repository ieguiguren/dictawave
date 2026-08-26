# Contract: Installer CLI

**Script**: `install.sh` (repo root)

## Usage

```
./install.sh [--key KEY_NAME] [--model MODEL] [--uninstall]
```

## Flags

| Flag | Description | Default |
|---|---|---|
| `--key KEY_NAME` | Non-interactive key selection (e.g. `--key KEY_RIGHTCTRL`) | Interactive prompt |
| `--model MODEL` | Whisper model to use (`tiny`/`base`/`small`/`medium`/`turbo`) | `turbo` |
| `--uninstall` | Remove daemon, service, and udev rule; preserve config | — |

## Interactive Installation Steps (no flags)

1. Check system dependencies; print missing ones with install instructions.
2. Install Python dependencies (`pip install --user sounddevice evdev webrtcvad tomli-w`).
3. Prompt: `"Press the key you want to use for dictation (Ctrl, Fn, etc.)..."`. Capture raw evdev KEY_* name.
4. Display: `"Detected: KEY_RIGHTCTRL — is this correct? [Y/n]"`. Loop on `n`.
5. Write `~/.config/dictawave/config.toml` with detected key and defaults.
6. Add user to `input` group if not already a member (`sudo usermod -aG input $USER`).
7. Install udev rule to `/etc/udev/rules.d/99-dictawave.rules` (grants input group access to uinput).
8. Copy daemon binary to `~/.local/bin/dictawave`.
9. Install and start systemd user service.
10. Print: `"DictaWave installed. Double-tap [KEY] to start dictating. Run 'dictawave --reconfigure' to change the key."`

## Uninstall Steps (`--uninstall`)

1. Stop and disable systemd user service.
2. Remove `~/.local/bin/dictawave`.
3. Remove `/etc/udev/rules.d/99-dictawave.rules`; reload udev.
4. Print: `"DictaWave removed. Config preserved at ~/.config/dictawave/config.toml"`.

## Exit Codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | Dependency check failed |
| 2 | Key detection aborted by user |
| 3 | systemd enable/start failed |
