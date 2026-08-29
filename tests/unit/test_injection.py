"""Unit tests for password-field detection and clipboard fallback (T031, T032)."""

from unittest import mock

from dictawave import clipboard, injection
from dictawave.injection import FocusInfo, TextInjector


def test_password_field_detected_blocks_injection():
    info = FocusInfo(is_password=True, role_name="password text", has_text_field=True)
    with mock.patch.object(injection, "inspect_focus", return_value=info), mock.patch.object(
        injection, "notify"
    ) as notify:
        inj = TextInjector()
        assert inj.password_field_focused() is True
        notify.assert_called_once()


def test_normal_field_allows_injection():
    info = FocusInfo(is_password=False, role_name="text", has_text_field=True)
    with mock.patch.object(injection, "inspect_focus", return_value=info):
        inj = TextInjector()
        assert inj.password_field_focused() is False
        assert inj.last_had_text_field is True


def test_no_text_field_recorded():
    info = FocusInfo(is_password=False, role_name="push button", has_text_field=False)
    with mock.patch.object(injection, "inspect_focus", return_value=info):
        inj = TextInjector()
        inj.password_field_focused()
        assert inj.last_had_text_field is False


def test_type_method_uses_nonzero_delay():
    """The 'type' method must not use delay 0 (delay 0 mangles accented characters)."""
    inj = TextInjector(method="type", type_delay_ms=12)
    inj._xdotool = "/usr/bin/xdotool"
    with mock.patch.object(injection.subprocess, "run") as run:
        assert inj.inject("más rápido ñ") is True
        args = run.call_args[0][0]
        assert args[0] == "/usr/bin/xdotool"
        assert args[1] == "type"
        assert "--delay" in args
        delay = args[args.index("--delay") + 1]
        assert int(delay) > 0
        assert "más rápido ñ" in args


def test_paste_method_sets_clipboard_and_pastes():
    """The 'paste' method copies via xclip (UTF-8) then sends Ctrl+V (accent-safe)."""
    # Resolve both binaries at construction: a real which() on a host without xclip
    # would silently downgrade method to "type" before inject() is ever called.
    with mock.patch.object(injection.shutil, "which", side_effect=lambda n: f"/usr/bin/{n}"):
        inj = TextInjector(method="paste")
    assert inj.method == "paste"
    with mock.patch.object(injection.subprocess, "run") as run:
        assert inj.inject("¿qué tal? más café") is True
        # First call: xclip receives the UTF-8 text on stdin.
        first = run.call_args_list[0]
        assert first[0][0][0] == "/usr/bin/xclip"
        assert first.kwargs["input"] == "¿qué tal? más café".encode()
        # Second call: xdotool sends ctrl+v.
        second = run.call_args_list[1]
        assert second[0][0][1] == "key"
        assert "ctrl+v" in second[0][0]


def test_paste_falls_back_to_type_without_xclip():
    def which(name):
        return None if name == "xclip" else f"/usr/bin/{name}"

    with mock.patch.object(injection.shutil, "which", side_effect=which):
        inj = TextInjector(method="paste")
    assert inj.method == "type"  # auto-downgraded because xclip is missing


def test_inject_missing_xdotool_returns_false():
    inj = TextInjector(method="type")
    inj._xdotool = None
    assert inj.inject("hello") is False


def test_inject_empty_text_is_noop():
    inj = TextInjector(method="type")
    inj._xdotool = None
    assert inj.inject("") is True


def test_clipboard_fallback_writes_and_notifies():
    with mock.patch.object(
        clipboard.shutil, "which", return_value="/usr/bin/xclip"
    ), mock.patch.object(clipboard.subprocess, "run") as run, mock.patch.object(
        clipboard, "notify"
    ) as notify:
        assert clipboard.copy_to_clipboard("buffered text") is True
        run.assert_called_once()
        assert run.call_args.kwargs["input"] == b"buffered text"
        notify.assert_called_once()


def test_clipboard_missing_xclip_returns_false():
    with mock.patch.object(clipboard.shutil, "which", return_value=None), mock.patch.object(
        clipboard, "notify"
    ):
        assert clipboard.copy_to_clipboard("text") is False
