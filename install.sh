#!/usr/bin/env bash
# DictaWave installer — see specs/001-double-tap-dictation/contracts/installer-cli.md
set -euo pipefail

CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/dictawave"
CONFIG_FILE="$CONFIG_DIR/config.toml"
SERVICE_DIR="$HOME/.config/systemd/user"
SERVICE_FILE="$SERVICE_DIR/dictawave.service"
BIN_DIR="$HOME/.local/bin"
BIN_FILE="$BIN_DIR/dictawave"
UDEV_RULE="/etc/udev/rules.d/99-dictawave.rules"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

KEY_NAME=""
MODEL="turbo"
LANGUAGE="es"
DO_UNINSTALL=0

usage() {
  sed -n '2,4p' "$0"
  echo "Usage: ./install.sh [--key KEY_NAME] [--model MODEL] [--language LANG] [--uninstall]"
}

# Preserve an already-configured language across reinstalls unless --language overrides it.
if [[ -f "$CONFIG_FILE" ]]; then
  EXISTING_LANG="$(grep -E '^language[[:space:]]*=' "$CONFIG_FILE" | head -1 | sed -E 's/.*=[[:space:]]*"([^"]*)".*/\1/')"
  [[ -n "$EXISTING_LANG" ]] && LANGUAGE="$EXISTING_LANG"
fi

while [[ $# -gt 0 ]]; do
  case "$1" in
    --key) KEY_NAME="$2"; shift 2 ;;
    --model) MODEL="$2"; shift 2 ;;
    --language) LANGUAGE="$2"; shift 2 ;;
    --uninstall) DO_UNINSTALL=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage; exit 1 ;;
  esac
done

uninstall() {
  echo "Uninstalling DictaWave..."
  systemctl --user stop dictawave 2>/dev/null || true
  systemctl --user disable dictawave 2>/dev/null || true
  rm -f "$SERVICE_FILE" "$BIN_FILE"
  systemctl --user daemon-reload 2>/dev/null || true
  if [[ -f "$UDEV_RULE" ]]; then
    sudo rm -f "$UDEV_RULE" && sudo udevadm control --reload-rules || true
  fi
  echo "DictaWave removed. Config preserved at $CONFIG_FILE"
  exit 0
}

[[ "$DO_UNINSTALL" -eq 1 ]] && uninstall

# --- Step 1: dependency check ---
echo "==> Checking dependencies..."
MISSING=()
command -v xdotool >/dev/null   || MISSING+=("xdotool")
command -v xclip >/dev/null     || MISSING+=("xclip")
command -v notify-send >/dev/null || MISSING+=("libnotify-bin (notify-send)")
python3 -c "import whisper" 2>/dev/null || MISSING+=("openai-whisper (pip)")
python3 -c "import gi; gi.require_version('Gtk','4.0')" 2>/dev/null \
  || echo "   note: GTK4 typelib missing — HUD disabled until: sudo apt install gir1.2-gtk-4.0"
if [[ ${#MISSING[@]} -gt 0 ]]; then
  echo "Missing required dependencies: ${MISSING[*]}" >&2
  echo "Install system packages: sudo apt install xdotool xclip libnotify-bin" >&2
  exit 1
fi

# --- Step 2: Python dependencies ---
echo "==> Installing Python dependencies..."
pip install --user --break-system-packages -q sounddevice evdev webrtcvad tomli-w numpy

# --- Step 3 & 4: key detection + confirm ---
if [[ -z "$KEY_NAME" ]]; then
  echo "==> Detecting trigger key..."
  KEY_NAME="$(python3 "$REPO_DIR/scripts/detect_key.py" --export | cut -d= -f2)"
  read -r -p "Detected: $KEY_NAME — use this key? [Y/n] " ans
  if [[ "$ans" =~ ^[Nn] ]]; then echo "Aborted."; exit 2; fi
fi

# --- Step 5: write config ---
echo "==> Writing config to $CONFIG_FILE..."
mkdir -p "$CONFIG_DIR"
cat > "$CONFIG_FILE" <<EOF
[hotkey]
key = "$KEY_NAME"
double_tap_ms = 300

[stt]
model = "$MODEL"
device = "auto"
language = "$LANGUAGE"

[cloud_fallback]
enabled = false
endpoint = ""
api_key = ""
model = "whisper-1"

[daemon]
vad_silence_seconds = 3.5
vad_aggressiveness = 2
log_level = "INFO"
EOF

# --- Step 6: input group ---
if ! groups | tr ' ' '\n' | grep -qx input; then
  echo "==> Adding $USER to 'input' group (requires sudo)..."
  sudo usermod -aG input "$USER"
  echo "   NOTE: log out and back in for group membership to take effect."
fi

# --- Step 7: udev rule for uinput access ---
if [[ ! -f "$UDEV_RULE" ]]; then
  echo "==> Installing udev rule (requires sudo)..."
  echo 'KERNEL=="uinput", GROUP="input", MODE="0660"' | sudo tee "$UDEV_RULE" >/dev/null
  sudo udevadm control --reload-rules || true
fi

# --- Step 8: install daemon launcher ---
echo "==> Installing daemon launcher to $BIN_FILE..."
mkdir -p "$BIN_DIR"
cat > "$BIN_FILE" <<EOF
#!/usr/bin/env bash
exec python3 -m dictawave "\$@"
EOF
chmod +x "$BIN_FILE"

# --- Step 9: systemd user service (auto-start at every login / reboot, FR-019) ---
echo "==> Installing systemd user service..."
mkdir -p "$SERVICE_DIR"
cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=DictaWave voice dictation daemon
After=graphical-session.target
Wants=graphical-session.target

[Service]
Type=simple
Environment=PYTHONPATH=$REPO_DIR
Environment=DISPLAY=${DISPLAY:-:0}
Environment=XAUTHORITY=${XAUTHORITY:-$HOME/.Xauthority}
ExecStart=$BIN_FILE
Restart=on-failure
RestartSec=3
StandardOutput=null
StandardError=journal
SyslogIdentifier=dictawave

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now dictawave

# --- Step 10: success ---
echo ""
echo "DictaWave installed. Double-tap $KEY_NAME to start dictating."
echo "Change the key later with: dictawave --reconfigure"
echo "Watch logs with:           journalctl --user -t dictawave -f"
