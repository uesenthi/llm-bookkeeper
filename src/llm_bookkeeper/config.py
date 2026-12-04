"""Configuration loading and validation for llm-bookkeeper."""

from __future__ import annotations

import logging
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = Path("config") / "default.toml"
CONFIG_ENV_VAR = "LLMBK_CONFIG"

# Environment variable that overrides each config value.
ENV_OVERRIDES = {
    ("app", "staging_dir"): "LLMBK_STAGING_DIR",
    ("app", "target_dir"): "LLMBK_TARGET_DIR",
    ("app", "db_path"): "LLMBK_DB_PATH",
    ("thresholds", "poll_interval_seconds"): "LLMBK_POLL_INTERVAL_SECONDS",
    ("thresholds", "size_stability_polls"): "LLMBK_SIZE_STABILITY_POLLS",
    ("thresholds", "burst_window_seconds"): "LLMBK_BURST_WINDOW_SECONDS",
    ("thresholds", "max_read_chars"): "LLMBK_MAX_READ_CHARS",
    ("endpoints", "embedding"): "LLMBK_EMBEDDING_ENDPOINT",
    ("endpoints", "vision"): "LLMBK_VISION_ENDPOINT",
}


class ConfigError(Exception):
    """Raised when the configuration is missing, invalid, or incomplete."""


@dataclass(frozen=True)
class Thresholds:
    poll_interval_seconds: float
    size_stability_polls: int
    burst_window_seconds: float
    max_read_chars: int


@dataclass(frozen=True)
class Endpoints:
    embedding: str
    vision: str


@dataclass(frozen=True)
class Config:
    staging_dir: Path
    target_dir: Path
    db_path: Path
    thresholds: Thresholds
    endpoints: Endpoints
    config_path: Path


def _require(raw: dict[str, Any], section: str, key: str) -> Any:
    try:
        value = raw[section][key]
    except (KeyError, TypeError) as exc:
        raise ConfigError(f"Missing required config value: [{section}] {key}") from exc
    if value is None:
        raise ConfigError(f"Config value is null: [{section}] {key}")
    return value


def _as_str(value: Any, section: str, key: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(
            f"Config value must be a non-empty string: [{section}] {key} (got {value!r})"
        )
    return value


def _as_path(value: Any, section: str, key: str) -> Path:
    return Path(_as_str(value, section, key))


def _as_positive_number(value: Any, section: str, key: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"Config value must be a number: [{section}] {key} (got {value!r})")
    if value <= 0:
        raise ConfigError(f"Config value must be positive: [{section}] {key} (got {value})")
    return float(value)


def _as_positive_int(value: Any, section: str, key: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"Config value must be an integer: [{section}] {key} (got {value!r})")
    if value <= 0:
        raise ConfigError(f"Config value must be positive: [{section}] {key} (got {value})")
    return value


def _as_url(value: Any, section: str, key: str) -> str:
    if not isinstance(value, str) or not value.startswith(("http://", "https://")):
        raise ConfigError(
            f"Config value must be an http(s) URL: [{section}] {key} (got {value!r})"
        )
    return value


def _apply_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    for (section, key), env_var in ENV_OVERRIDES.items():
        override = os.environ.get(env_var)
        if override is None or override == "":
            continue
        raw = dict(raw)
        raw[section] = dict(raw.get(section, {}))
        raw[section][key] = override
        logger.debug("Overrode [%s] %s from environment variable %s", section, key, env_var)
    return raw


def load_config(config_path: str | Path | None = None) -> Config:
    """Load and validate the configuration from a TOML file.

    The file defaults to $LLMBK_CONFIG or config/default.toml. Every value
    can be overridden via the LLMBK_* environment variables listed in
    ENV_OVERRIDES.
    """
    path = Path(config_path or os.environ.get(CONFIG_ENV_VAR) or DEFAULT_CONFIG_PATH)
    if not path.is_file():
        raise ConfigError(f"Config file not found: {path}")
    try:
        with path.open("rb") as fh:
            raw = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Invalid TOML in {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"Config file must contain a table at the top level: {path}")

    raw = _apply_env_overrides(raw)

    staging_dir = _as_path(_require(raw, "app", "staging_dir"), "app", "staging_dir")
    target_dir = _as_path(_require(raw, "app", "target_dir"), "app", "target_dir")
    db_path = _as_path(_require(raw, "app", "db_path"), "app", "db_path")

    poll_interval_seconds = _as_positive_number(
        _require(raw, "thresholds", "poll_interval_seconds"),
        "thresholds",
        "poll_interval_seconds",
    )
    size_stability_polls = _as_positive_int(
        _require(raw, "thresholds", "size_stability_polls"),
        "thresholds",
        "size_stability_polls",
    )
    burst_window_seconds = _as_positive_number(
        _require(raw, "thresholds", "burst_window_seconds"),
        "thresholds",
        "burst_window_seconds",
    )
    max_read_chars = _as_positive_int(
        _require(raw, "thresholds", "max_read_chars"),
        "thresholds",
        "max_read_chars",
    )

    embedding = _as_url(_require(raw, "endpoints", "embedding"), "endpoints", "embedding")
    vision = _as_url(_require(raw, "endpoints", "vision"), "endpoints", "vision")

    config = Config(
        staging_dir=staging_dir,
        target_dir=target_dir,
        db_path=db_path,
        thresholds=Thresholds(
            poll_interval_seconds=poll_interval_seconds,
            size_stability_polls=size_stability_polls,
            burst_window_seconds=burst_window_seconds,
            max_read_chars=max_read_chars,
        ),
        endpoints=Endpoints(embedding=embedding, vision=vision),
        config_path=path,
    )
    logger.info("Loaded config from %s", path)
    return config


def check_directories(config: Config) -> None:
    """Fail fast if the staging or target directories do not exist."""
    missing = [str(d) for d in (config.staging_dir, config.target_dir) if not d.is_dir()]
    if missing:
        raise ConfigError(f"Required directories are missing: {', '.join(missing)}")
