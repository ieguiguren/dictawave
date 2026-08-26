# Contract: systemd User Service

**File**: `~/.config/systemd/user/dictawave.service`

## Unit Definition

```ini
[Unit]
Description=DictaWave voice dictation daemon
After=graphical-session.target
Wants=graphical-session.target

[Service]
Type=simple
ExecStart=%h/.local/bin/dictawave
Restart=on-failure
RestartSec=3
StandardOutput=null
StandardError=journal
SyslogIdentifier=dictawave

[Install]
WantedBy=default.target
```

## Lifecycle Contract

| Command | Effect |
|---|---|
| `systemctl --user enable --now dictawave` | Enable auto-start at every login (including after reboot) and start now |
| `systemctl --user stop dictawave` | Stop daemon; trigger key resumes pass-through |
| `systemctl --user restart dictawave` | Pick up config changes |
| `journalctl --user -t dictawave -f` | Live log tail |
| `systemctl --user disable dictawave` | Remove from login autostart |

## Restart Behaviour

- `Restart=on-failure`: daemon restarts automatically on crash (non-zero exit)
- `RestartSec=3`: 3-second cooldown between restarts
- Clean exit (`sys.exit(0)`) is used for intentional shutdown (config validation failure, uninstall); clean exits do NOT trigger restart

## Exit Codes

| Code | Meaning |
|---|---|
| 0 | Clean shutdown (uninstall, SIGTERM) |
| 1 | Configuration error (missing key, invalid endpoint) |
| 2 | Hardware access error (cannot open /dev/input, no microphone) |
