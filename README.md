# DictaWave

***English** · [Español](README.es.md)*

**macOS has had system-wide dictation built in for over a decade — double-tap a key
anywhere and talk. Linux never got the equivalent. So I built it.**

DictaWave is that missing feature: system-wide double-tap voice dictation for Linux,
powered by a local Whisper model (GPU-accelerated when an NVIDIA card is present).
Double-tap your chosen key in *any* app, speak, and the transcribed text is typed
right where your cursor is. No cloud round-trip required — audio is processed
entirely on-device and discarded immediately after transcription.

![License: MIT](https://img.shields.io/badge/license-MIT-blue)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Platform: Linux X11](https://img.shields.io/badge/platform-Linux%20(X11)-lightgrey)

## How it works

```
double-tap key (evdev) → audio capture (16kHz mono) → VAD phrase segmentation
   → local Whisper (CUDA) → xdotool text injection at the cursor
```

A short beep marks the start and end of dictation, so you always know when it's
listening — no window to look at, no cursor to babysit. Just double-tap, talk, and
the text lands in whatever field is focused. Dictation ends on a second double-tap
or after 3.5s of silence.

(If GTK4 is installed, an optional floating HUD with a live volume bar is also
available — see [Requirements](#requirements) — but it's entirely optional; the
daemon runs the same without it.)

The daemon sits idle at near-zero GPU cost: the Whisper model is not loaded into
GPU memory until your first double-tap, and is unloaded again (freeing VRAM) after
2 minutes of inactivity — configurable via `idle_unload_seconds` in
[the config](#configuration) (`0` keeps it resident once loaded). Each dictation
after an unload has a one-time reload delay while the model loads back in.

## Requirements

| Component | Provided by | Notes |
|---|---|---|
| Python 3.12 | system | |
| openai-whisper + PyTorch (CUDA) | already installed | `pip show openai-whisper` |
| `xdotool`, `xclip`, `notify-send` | `sudo apt install xdotool xclip libnotify-bin` | |
| `pyatspi` | system (`python3-pyatspi`) | password-field detection |
| GTK 4 typelib | `sudo apt install gir1.2-gtk-4.0 libgtk-4-dev` | optional; HUD degrades gracefully if absent |
| `sounddevice`, `evdev`, `webrtcvad`, `tomli-w` | installed by `install.sh` (pip) | |
| `input` group membership | `sudo usermod -aG input $USER` | required for global key capture |

Target platform: Linux desktop on **X11**. Wayland is out of scope for this version
(key capture via evdev is Wayland-compatible, but text injection uses xdotool).

## Install

```bash
sudo apt install xdotool xclip libnotify-bin gir1.2-gtk-4.0 libgtk-4-dev
./install.sh                 # interactive: press your trigger key when prompted
# Log out and back in if you were just added to the 'input' group.
```

Non-interactive:

```bash
./install.sh --key KEY_RIGHTCTRL --model turbo
```

The first run downloads the Whisper `turbo` model (~1.5GB) into `~/.cache/whisper`.

## Usage

The daemon starts automatically at every login (including after reboot) via a systemd
user service, so it is always waiting for your double-tap.

```bash
systemctl --user status dictawave      # check it's running
journalctl --user -t dictawave -f      # live logs
```

Double-tap your trigger key, speak, then double-tap again (or pause) to finish.
Spoken punctuation is supported: say "comma", "period", "question mark", "new line", etc.

If no text field is focused, the transcript is copied to your clipboard with a
notification. Dictation is intentionally blocked in password fields.

## Detecting / changing the trigger key

```bash
python3 scripts/detect_key.py          # print the evdev name + code of a pressed key
python3 scripts/detect_key.py --write   # detect and save it into the config
dictawave --reconfigure                  # same, then prompts to restart the daemon
```

Or edit `~/.config/dictawave/config.toml` directly and run
`systemctl --user restart dictawave`.

## Configuration

`~/.config/dictawave/config.toml` — see
[contracts/config-schema.md](specs/001-double-tap-dictation/contracts/config-schema.md)
for the full schema and validation rules.

### Using a remote Whisper instead of local

Set `[cloud_fallback]` to point at any server implementing
`POST /v1/audio/transcriptions` (OpenAI's API, or a self-hosted whisper.cpp /
faster-whisper server):

```toml
[cloud_fallback]
enabled = true
endpoint = "https://api.openai.com/v1/audio/transcriptions"
api_key = "sk-..."
model = "whisper-1"
```

It is used automatically whenever the local model fails to load or transcribe — which
also covers machines with no GPU or no `openai-whisper` installed, effectively making
the remote endpoint the only backend in practice.

Endpoints must use TLS: plain HTTP is rejected at config validation time.

## Uninstall

```bash
./install.sh --uninstall    # config preserved at ~/.config/dictawave/
```

## Development

```bash
pip install --user --break-system-packages pytest ruff
python3 -m pytest tests/ -q
ruff check dictawave/
```

## Troubleshooting

- **Double-tap does nothing**: confirm `input` group membership (`groups | grep input`)
  and that you logged out/in after install. Check `journalctl --user -t dictawave`.
- **No HUD overlay**: install `gir1.2-gtk-4.0`. The daemon runs fine without it.
- **No text appears but logs show transcription**: ensure `xdotool` is installed and
  you are on an X11 session (`echo $XDG_SESSION_TYPE`).
- **AT-SPI warnings**: some apps (Electron, terminals) expose no accessibility tree;
  dictation still works, but password-field detection cannot run for those apps.
