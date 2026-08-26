"""Single-instance lock so only one daemon ever runs (prevents GPU OOM from duplicates)."""

from __future__ import annotations

import fcntl
import os
from pathlib import Path

_LOCK_PATH = Path(
    os.environ.get("XDG_RUNTIME_DIR", os.environ.get("TMPDIR", "/tmp"))
) / "dictawave.lock"


class AlreadyRunning(Exception):
    """Raised when another dictawave instance already holds the lock."""


class SingleInstanceLock:
    """An advisory file lock held for the lifetime of the process.

    Uses flock(LOCK_EX | LOCK_NB): if a second process tries to acquire it, the call
    fails immediately and we refuse to start. The lock is released automatically when
    the process exits (the fd closes), so a crashed daemon never leaves a stale lock.
    """

    def __init__(self, path: Path = _LOCK_PATH) -> None:
        self.path = path
        self._fd: int | None = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            os.close(fd)
            raise AlreadyRunning(
                f"Another dictawave instance is already running (lock: {self.path})"
            ) from exc
        os.ftruncate(fd, 0)
        os.write(fd, f"{os.getpid()}\n".encode())
        self._fd = fd

    def release(self) -> None:
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None
