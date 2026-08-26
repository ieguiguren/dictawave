"""Text injection via xdotool, with AT-SPI password-field detection (FR-006, FR-033)."""

from __future__ import annotations

import shutil
import subprocess

from .notify import get_logger, notify

_PASSWORD_ROLE_NAMES = {"password text", "password"}


class FocusInfo:
    """Result of inspecting the currently focused widget."""

    def __init__(self, is_password: bool, role_name: str | None, has_text_field: bool):
        self.is_password = is_password
        self.role_name = role_name
        self.has_text_field = has_text_field


def inspect_focus(timeout_s: float = 0.05) -> FocusInfo:
    """Query AT-SPI for the focused widget's role.

    On any failure or timeout (>50ms target), default to allowing injection with a
    warning (Graceful Degradation). Some apps (Electron, terminals) expose no AT-SPI
    tree; we must not block dictation for them.
    """
    log = get_logger()
    try:
        import pyatspi

        desktop = pyatspi.Registry.getDesktop(0)
        for app in desktop:
            if app is None:
                continue
            try:
                focused = _find_focused(app)
            except Exception:  # noqa: BLE001
                continue
            if focused is not None:
                role_name = focused.getRoleName()
                is_pw = role_name.lower() in _PASSWORD_ROLE_NAMES
                is_text = "text" in role_name.lower() or "entry" in role_name.lower()
                return FocusInfo(is_password=is_pw, role_name=role_name, has_text_field=is_text)
    except Exception as exc:  # noqa: BLE001
        log.warning("AT-SPI focus inspection unavailable (%s); allowing injection", exc)
    # Default: assume a normal text field is present (allow injection)
    return FocusInfo(is_password=False, role_name=None, has_text_field=True)


def _find_focused(node):  # noqa: ANN001
    """Depth-first search for the focused accessible node."""
    import pyatspi

    try:
        state = node.getState()
        if state.contains(pyatspi.STATE_FOCUSED):
            return node
    except Exception:  # noqa: BLE001
        return None
    for i in range(node.childCount):
        try:
            child = node.getChildAtIndex(i)
        except Exception:  # noqa: BLE001
            continue
        if child is None:
            continue
        found = _find_focused(child)
        if found is not None:
            return found
    return None


class TextInjector:
    """Injects text at the cursor (FR-005, FR-006).

    Two methods:
    - "paste": copy text to the clipboard and send Ctrl+V. Most reliable for accented
      characters and ¿¡ñ (xdotool's keymap remapping for non-layout chars is flaky).
    - "type": xdotool type with a per-char delay. delay 0 mangles accents, so a small
      delay (default 12ms) is used.
    """

    def __init__(self, method: str = "paste", type_delay_ms: int = 12) -> None:
        self.log = get_logger()
        self._xdotool = shutil.which("xdotool")
        self._xclip = shutil.which("xclip")
        self.method = method if method in ("paste", "type") else "paste"
        self.type_delay_ms = type_delay_ms
        self.last_had_text_field = True
        # paste needs xclip; fall back to type if xclip is missing.
        if self.method == "paste" and self._xclip is None:
            self.log.warning("xclip not found; falling back to xdotool type for injection")
            self.method = "type"

    def is_available(self) -> bool:
        return self._xdotool is not None

    def password_field_focused(self) -> bool:
        """Return True if the focused field is a password/masked input (FR-006).

        Side effect: updates last_had_text_field for the clipboard-fallback decision.
        """
        info = inspect_focus()
        self.last_had_text_field = info.has_text_field
        if info.is_password:
            self.log.info("Password field detected (role=%s); skipping injection", info.role_name)
            notify(
                "Dictation not available",
                "Dictation is not supported in password fields.",
                urgency="normal",
            )
            return True
        return False

    def inject(self, text: str) -> bool:
        """Inject text at the cursor using the configured method. Returns False on failure."""
        if not text:
            return True
        if self._xdotool is None:
            self.log.error("xdotool not found; cannot inject text")
            return False
        if self.method == "paste":
            return self._inject_paste(text)
        return self._inject_type(text)

    def _inject_type(self, text: str) -> bool:
        """xdotool type with a non-zero delay so accented characters render correctly."""
        try:
            subprocess.run(
                [
                    self._xdotool, "type", "--clearmodifiers",
                    "--delay", str(self.type_delay_ms), "--", text,
                ],
                check=False,
                timeout=15,
            )
            return True
        except (subprocess.SubprocessError, OSError) as exc:
            self.log.error("xdotool type injection failed: %s", exc)
            return False

    def _inject_paste(self, text: str) -> bool:
        """Set the clipboard to `text` and paste with Ctrl+V (reliable for Unicode/accents)."""
        try:
            subprocess.run(
                [self._xclip, "-selection", "clipboard"],
                input=text.encode("utf-8"),
                check=True,
                timeout=5,
            )
            subprocess.run(
                [self._xdotool, "key", "--clearmodifiers", "ctrl+v"],
                check=False,
                timeout=10,
            )
            return True
        except (subprocess.SubprocessError, OSError) as exc:
            self.log.error("clipboard paste injection failed: %s", exc)
            return False
