"""Keep the test suite from reaching into the developer's live desktop session.

Several tests deliberately drive failure paths (STT down, cloud down, no xclip).
Unmocked, those do two things to the machine running pytest:

* call notify() for real, so notify-send puts a popup on screen — and the
  urgency="critical" ones never auto-dismiss, so they sit there until clicked;
* log through SysLogHandler under the "dictawave" identifier, so test output
  lands in the user's journal where `journalctl -t dictawave` cannot tell it
  apart from the actual running daemon.

Both are patched out here for every test. Tests that want to assert on notify()
still patch it themselves; re-patching over these is harmless.
"""

import logging
from unittest import mock

import pytest

from dictawave import audio, clipboard, daemon, injection
from dictawave import notify as notify_module


@pytest.fixture(autouse=True, scope="session")
def _no_syslog():
    """Install a null logger so get_logger() never opens /dev/log."""
    log = logging.getLogger("dictawave-tests")
    log.handlers.clear()
    log.addHandler(logging.NullHandler())
    log.propagate = False
    original = notify_module._logger
    notify_module._logger = log
    yield
    notify_module._logger = original


@pytest.fixture(autouse=True)
def _no_desktop_notifications():
    """notify() is bound into each module at import, so patch every binding."""
    with (
        mock.patch.object(daemon, "notify"),
        mock.patch.object(audio, "notify"),
        mock.patch.object(clipboard, "notify"),
        mock.patch.object(injection, "notify"),
    ):
        yield
