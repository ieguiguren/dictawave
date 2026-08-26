"""Clipboard fallback when no text field is focused at session end (FR-021)."""

from __future__ import annotations

import shutil
import subprocess

from .notify import get_logger, notify


def copy_to_clipboard(text: str) -> bool:
    """Copy text to the X11 clipboard via xclip and notify the user (FR-021, SC-V4).

    Returns True on success.
    """
    log = get_logger()
    xclip = shutil.which("xclip")
    if xclip is None:
        log.error("xclip not found; cannot use clipboard fallback")
        notify("Dictation failed", "No text field focused and xclip is unavailable.", "critical")
        return False
    try:
        subprocess.run(
            [xclip, "-selection", "clipboard"],
            input=text.encode("utf-8"),
            check=True,
            timeout=5,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        log.error("xclip clipboard write failed: %s", exc)
        return False
    log.info("Transcript copied to clipboard (%d chars)", len(text))
    notify("Dictation copied to clipboard", "No text field was focused; text is on your clipboard.")
    return True
