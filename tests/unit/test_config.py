"""Unit tests for config validation, load, and atomic write (T024)."""

import pytest

from dictawave.config import Config, ConfigError, load_config, write_config


def valid_config(**overrides) -> Config:
    base = dict(key="KEY_RIGHTCTRL")
    base.update(overrides)
    return Config(**base)


def test_valid_config_passes():
    valid_config().validate()  # should not raise


def test_empty_key_rejected():
    with pytest.raises(ConfigError):
        valid_config(key="").validate()


def test_non_key_prefix_rejected():
    with pytest.raises(ConfigError):
        valid_config(key="rightctrl").validate()


@pytest.mark.parametrize("ms", [49, 2001, 0])
def test_double_tap_out_of_range(ms):
    with pytest.raises(ConfigError):
        valid_config(double_tap_ms=ms).validate()


def test_http_endpoint_rejected():
    with pytest.raises(ConfigError):
        valid_config(cloud_endpoint="http://example.com").validate()


def test_https_endpoint_accepted():
    valid_config(cloud_endpoint="https://example.com").validate()


def test_cloud_enabled_without_endpoint_rejected():
    with pytest.raises(ConfigError):
        valid_config(cloud_enabled=True, cloud_endpoint="").validate()


def test_cloud_enabled_without_model_rejected():
    with pytest.raises(ConfigError):
        valid_config(
            cloud_enabled=True, cloud_endpoint="https://example.com", cloud_model=""
        ).validate()


def test_cloud_fallback_roundtrip(tmp_path):
    path = tmp_path / "config.toml"
    original = valid_config(
        cloud_enabled=True,
        cloud_endpoint="https://example.com/v1/audio/transcriptions",
        cloud_api_key="sk-test",
        cloud_model="whisper-1",
    )
    write_config(original, path=path)
    loaded = load_config(path=path)
    assert loaded.cloud_enabled is True
    assert loaded.cloud_endpoint == "https://example.com/v1/audio/transcriptions"
    assert loaded.cloud_api_key == "sk-test"
    assert loaded.cloud_model == "whisper-1"


@pytest.mark.parametrize("secs", [0.4, 30.1])
def test_vad_seconds_out_of_range(secs):
    with pytest.raises(ConfigError):
        valid_config(vad_silence_seconds=secs).validate()


@pytest.mark.parametrize("agg", [-1, 4])
def test_vad_aggressiveness_out_of_range(agg):
    with pytest.raises(ConfigError):
        valid_config(vad_aggressiveness=agg).validate()


def test_write_then_load_roundtrip(tmp_path):
    path = tmp_path / "config.toml"
    original = valid_config(key="KEY_RIGHTALT", double_tap_ms=250, model="small")
    write_config(original, path=path)
    loaded = load_config(path=path)
    assert loaded.key == "KEY_RIGHTALT"
    assert loaded.double_tap_ms == 250
    assert loaded.model == "small"
    # Defaults populated
    assert loaded.vad_silence_seconds == 3.5
    assert loaded.device == "auto"


def test_write_refuses_overwrite_without_flag(tmp_path):
    path = tmp_path / "config.toml"
    write_config(valid_config(), path=path)
    with pytest.raises(ConfigError):
        write_config(valid_config(), path=path)
    # overwrite=True succeeds
    write_config(valid_config(key="KEY_F12"), path=path, overwrite=True)
    assert load_config(path=path).key == "KEY_F12"


def test_load_missing_file_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_config(path=tmp_path / "nope.toml")


def test_invalid_injection_method_rejected():
    with pytest.raises(ConfigError):
        valid_config(injection_method="robot").validate()


@pytest.mark.parametrize("delay", [-1, 201])
def test_type_delay_out_of_range(delay):
    with pytest.raises(ConfigError):
        valid_config(type_delay_ms=delay).validate()


def test_injection_defaults_and_roundtrip(tmp_path):
    path = tmp_path / "config.toml"
    write_config(valid_config(injection_method="type", type_delay_ms=20), path=path)
    loaded = load_config(path=path)
    assert loaded.injection_method == "type"
    assert loaded.type_delay_ms == 20
