"""Unit tests for the single-instance lock (ensure only one daemon runs)."""

import pytest

from dictawave.singleton import AlreadyRunning, SingleInstanceLock


def test_single_lock_acquires(tmp_path):
    lock = SingleInstanceLock(path=tmp_path / "dictawave.lock")
    lock.acquire()
    lock.release()


def test_second_lock_is_refused(tmp_path):
    path = tmp_path / "dictawave.lock"
    first = SingleInstanceLock(path=path)
    first.acquire()
    second = SingleInstanceLock(path=path)
    with pytest.raises(AlreadyRunning):
        second.acquire()
    first.release()


def test_lock_reusable_after_release(tmp_path):
    path = tmp_path / "dictawave.lock"
    first = SingleInstanceLock(path=path)
    first.acquire()
    first.release()
    # After release, a new instance can acquire it.
    second = SingleInstanceLock(path=path)
    second.acquire()
    second.release()


def test_lock_writes_pid(tmp_path):
    path = tmp_path / "dictawave.lock"
    lock = SingleInstanceLock(path=path)
    lock.acquire()
    content = path.read_text().strip()
    assert content.isdigit()
    lock.release()
