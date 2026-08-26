"""Configuration loading, validation, and writing.

Schema and validation rules: specs/001-double-tap-dictation/contracts/config-schema.md
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

import tomli_w

CONFIG_PATH = (
    Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    / "dictawave"
    / "config.toml"
)


class ConfigError(Exception):
    """Raised when the configuration is missing or invalid. Maps to exit code 1."""


@dataclass
class Config:
    """Parsed and validated daemon configuration."""

    # [hotkey]
    key: str
    double_tap_ms: int = 300
    # [stt]
    model: str = "turbo"
    device: str = "auto"
    language: str = "en"
    # [cloud_fallback]
    cloud_enabled: bool = False
    cloud_endpoint: str = ""
    cloud_api_key: str = ""
    cloud_model: str = "whisper-1"
    # [daemon]
    vad_silence_seconds: float = 3.5
    vad_aggressiveness: int = 2
    log_level: str = "INFO"
    idle_unload_seconds: float = (
        120.0  # 0 disables unload (model stays resident once loaded)
    )
    # [injection]
    injection_method: str = "paste"  # "paste" (clipboard, best for accents) | "type"
    type_delay_ms: int = 12  # per-char delay for "type" method; 0 mangles accents

    _VALID_DEVICES = ("auto", "cuda", "cpu")
    _VALID_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
    _VALID_INJECTION = ("paste", "type")

    def validate(self) -> None:
        """Validate all fields per the config-schema contract; raise ConfigError on failure."""
        if not self.key or not isinstance(self.key, str):
            raise ConfigError("[hotkey] key must be a non-empty evdev KEY_* name")
        if not self.key.startswith("KEY_"):
            raise ConfigError(
                f"[hotkey] key must be an evdev KEY_* constant, got {self.key!r}"
            )
        if not (50 <= self.double_tap_ms <= 2000):
            raise ConfigError("[hotkey] double_tap_ms must be between 50 and 2000")
        if self.device not in self._VALID_DEVICES:
            raise ConfigError(f"[stt] device must be one of {self._VALID_DEVICES}")
        if self.cloud_endpoint and not self.cloud_endpoint.startswith("https://"):
            raise ConfigError(
                "[cloud_fallback] endpoint must use https:// (plain HTTP is rejected)"
            )
        if self.cloud_enabled and not self.cloud_endpoint:
            raise ConfigError("[cloud_fallback] enabled is true but endpoint is empty")
        if self.cloud_enabled and not self.cloud_model:
            raise ConfigError("[cloud_fallback] enabled is true but model is empty")
        if not (0.5 <= self.vad_silence_seconds <= 30.0):
            raise ConfigError(
                "[daemon] vad_silence_seconds must be between 0.5 and 30.0"
            )
        if not (0 <= self.vad_aggressiveness <= 3):
            raise ConfigError("[daemon] vad_aggressiveness must be between 0 and 3")
        if self.log_level not in self._VALID_LOG_LEVELS:
            raise ConfigError(
                f"[daemon] log_level must be one of {self._VALID_LOG_LEVELS}"
            )
        if not (0 <= self.idle_unload_seconds <= 3600):
            raise ConfigError("[daemon] idle_unload_seconds must be between 0 and 3600")
        if self.injection_method not in self._VALID_INJECTION:
            raise ConfigError(
                f"[injection] method must be one of {self._VALID_INJECTION}"
            )
        if not (0 <= self.type_delay_ms <= 200):
            raise ConfigError("[injection] type_delay_ms must be between 0 and 200")


def _from_dict(raw: dict) -> Config:
    hotkey = raw.get("hotkey", {})
    stt = raw.get("stt", {})
    cloud = raw.get("cloud_fallback", {})
    daemon = raw.get("daemon", {})
    injection = raw.get("injection", {})
    return Config(
        key=hotkey.get("key", ""),
        double_tap_ms=hotkey.get("double_tap_ms", 300),
        model=stt.get("model", "turbo"),
        device=stt.get("device", "auto"),
        language=stt.get("language", "en"),
        cloud_enabled=cloud.get("enabled", False),
        cloud_endpoint=cloud.get("endpoint", ""),
        cloud_api_key=cloud.get("api_key", ""),
        cloud_model=cloud.get("model", "whisper-1"),
        vad_silence_seconds=daemon.get("vad_silence_seconds", 3.5),
        vad_aggressiveness=daemon.get("vad_aggressiveness", 2),
        log_level=daemon.get("log_level", "INFO"),
        idle_unload_seconds=daemon.get("idle_unload_seconds", 120.0),
        injection_method=injection.get("method", "paste"),
        type_delay_ms=injection.get("type_delay_ms", 12),
    )


def load_config(path: Path = CONFIG_PATH) -> Config:
    """Load and validate config from disk. Raises ConfigError if missing or invalid."""
    if not path.exists():
        raise ConfigError(
            f"Config file not found at {path}. Run ./install.sh or 'dictawave --reconfigure'."
        )
    try:
        with open(path, "rb") as fh:
            raw = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"Failed to parse {path}: {exc}") from exc
    config = _from_dict(raw)
    config.validate()
    return config


def _to_dict(config: Config) -> dict:
    return {
        "hotkey": {"key": config.key, "double_tap_ms": config.double_tap_ms},
        "stt": {
            "model": config.model,
            "device": config.device,
            "language": config.language,
        },
        "cloud_fallback": {
            "enabled": config.cloud_enabled,
            "endpoint": config.cloud_endpoint,
            "api_key": config.cloud_api_key,
            "model": config.cloud_model,
        },
        "daemon": {
            "vad_silence_seconds": config.vad_silence_seconds,
            "vad_aggressiveness": config.vad_aggressiveness,
            "log_level": config.log_level,
            "idle_unload_seconds": config.idle_unload_seconds,
        },
        "injection": {
            "method": config.injection_method,
            "type_delay_ms": config.type_delay_ms,
        },
    }


def write_config(
    config: Config, path: Path = CONFIG_PATH, *, overwrite: bool = False
) -> None:
    """Atomically write config to disk (temp file + rename).

    Refuses to overwrite an existing file unless overwrite=True (installer write contract).
    """
    config.validate()
    if path.exists() and not overwrite:
        raise ConfigError(
            f"Config already exists at {path}; pass overwrite=True to replace it"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".toml.tmp")
    with open(tmp, "wb") as fh:
        tomli_w.dump(_to_dict(config), fh)
    os.replace(tmp, path)
