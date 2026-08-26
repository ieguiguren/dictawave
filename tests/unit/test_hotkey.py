"""Unit tests for double-tap detection and key-name resolution (T011, T022, T025)."""

from evdev import ecodes

from dictawave.hotkey import DoubleTapDetector, key_name_from_event

KEY_DOWN = 1
KEY_UP = 0
KEY_REPEAT = 2


class FakeEvent:
    """Minimal stand-in for evdev.InputEvent."""

    def __init__(self, code, value, ts, etype=ecodes.EV_KEY):
        self.type = etype
        self.code = code
        self.value = value
        self._ts = ts

    def timestamp(self):
        return self._ts


def test_double_tap_within_window_fires():
    det = DoubleTapDetector(double_tap_ms=300)
    assert det.is_double_tap(1.000) is False
    assert det.is_double_tap(1.200) is True  # 200ms < 300ms


def test_double_tap_outside_window_does_not_fire():
    det = DoubleTapDetector(double_tap_ms=300)
    assert det.is_double_tap(1.000) is False
    assert det.is_double_tap(1.400) is False  # 400ms > 300ms


def test_single_press_does_not_fire():
    """A lone press never completes a double-tap (FR-002, SC-008)."""
    det = DoubleTapDetector(double_tap_ms=300)
    assert det.is_double_tap(1.000) is False


def test_100_single_presses_zero_activations():
    """100 presses spaced beyond the window -> never a double-tap (SC-008)."""
    det = DoubleTapDetector(double_tap_ms=300)
    fires = [det.is_double_tap(float(i)) for i in range(100)]  # 1s apart
    assert not any(fires)


def test_three_taps_fire_once():
    """Two taps fire; the third starts a fresh sequence (consume-on-fire)."""
    det = DoubleTapDetector(double_tap_ms=300)
    assert det.is_double_tap(1.000) is False
    assert det.is_double_tap(1.100) is True  # fires
    assert det.is_double_tap(1.150) is False  # new sequence, no fire yet


def test_reset_clears_pending_tap():
    det = DoubleTapDetector(double_tap_ms=300)
    det.is_double_tap(1.000)
    det.reset()
    # After reset, the next press is treated as a fresh first tap.
    assert det.is_double_tap(1.100) is False


def test_key_name_from_down_event():
    ev = FakeEvent(ecodes.KEY_RIGHTCTRL, KEY_DOWN, 1.0)
    assert key_name_from_event(ev) == "KEY_RIGHTCTRL"


def test_key_name_from_non_down_event_is_none():
    assert key_name_from_event(FakeEvent(ecodes.KEY_A, KEY_UP, 1.0)) is None
    assert key_name_from_event(FakeEvent(ecodes.KEY_A, KEY_REPEAT, 1.0)) is None
