"""Syslog logging setup (FR-022) and desktop notification wrapper (FR-007/015/016/021)."""

from __future__ import annotations

import logging
import logging.handlers
import shutil
import subprocess

_LOG_IDENTIFIER = "dictawave"
_logger: logging.Logger | None = None


def setup_logging(level: str = "INFO") -> logging.Logger:
    """Configure the dictawave logger to write to syslog.

    Falls back to stderr if /dev/log is unavailable (e.g. in containers/tests).
    """
    global _logger
    logger = logging.getLogger(_LOG_IDENTIFIER)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.handlers.clear()

    handler: logging.Handler
    try:
        handler = logging.handlers.SysLogHandler(address="/dev/log")
        formatter = logging.Formatter(f"{_LOG_IDENTIFIER}[%(process)d]: %(levelname)s %(message)s")
    except OSError:
        handler = logging.StreamHandler()
        formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.propagate = False
    _logger = logger
    return logger


def get_logger() -> logging.Logger:
    """Return the configured logger, setting up a default if needed."""
    if _logger is None:
        return setup_logging()
    return _logger


def notify(title: str, body: str = "", urgency: str = "normal") -> None:
    """Show a desktop notification via notify-send.

    Never raises: a missing notify-send is logged and swallowed so the daemon
    keeps running (Graceful Degradation, Principle V).
    """
    log = get_logger()
    if shutil.which("notify-send") is None:
        log.warning("notify-send not found; cannot show notification: %s — %s", title, body)
        return
    try:
        subprocess.run(
            ["notify-send", "--app-name=DictaWave", f"--urgency={urgency}", title, body],
            check=False,
            timeout=5,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        log.warning("notify-send failed: %s", exc)
