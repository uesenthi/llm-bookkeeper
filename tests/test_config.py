"""Tests for configuration loading and validation."""

import textwrap
from pathlib import Path

import pytest

from llm_bookkeeper.config import (
    Config,
    ConfigError,
    Endpoints,
    Thresholds,
    check_directories,
    load_config,
)
from llm_bookkeeper.cli import main


VALID_TOML = textwrap.dedent(
    """\
    [app]
    staging_dir = "./staging"
    target_dir = "./target"
    db_path = "./llm_bookkeeper.db"

    [thresholds]
    poll_interval_seconds = 5
    size_stability_polls = 2
    burst_window_seconds = 3
    max_read_chars = 8192

    [endpoints]
    embedding = "https://api.openai.com/v1/embeddings"
    vision = "https://api.openai.com/v1/chat/completions"
    """
)


def _make_config(
    staging_dir: Path, target_dir: Path, db_path: Path, config_path: Path
) -> Config:
    return Config(
        staging_dir=staging_dir,
        target_dir=target_dir,
        db_path=db_path,
        thresholds=Thresholds(
            poll_interval_seconds=5.0,
            size_stability_polls=2,
            burst_window_seconds=3.0,
            max_read_chars=8192,
        ),
        endpoints=Endpoints(
            embedding="https://api.openai.com/v1/embeddings",
            vision="https://api.openai.com/v1/chat/completions",
        ),
        config_path=config_path,
    )


@pytest.fixture
def config_file(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(VALID_TOML)
    return path


def test_load_config(config_file):
    config = load_config(config_file)
    assert config.staging_dir == Path("./staging")
    assert config.target_dir == Path("./target")
    assert config.db_path == Path("./llm_bookkeeper.db")
    assert config.thresholds.poll_interval_seconds == 5.0
    assert config.thresholds.size_stability_polls == 2
    assert config.thresholds.burst_window_seconds == 3.0
    assert config.thresholds.max_read_chars == 8192
    assert config.endpoints.embedding == "https://api.openai.com/v1/embeddings"
    assert config.endpoints.vision == "https://api.openai.com/v1/chat/completions"
    assert config.config_path == config_file


def test_load_config_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="Config file not found"):
        load_config(tmp_path / "does-not-exist.toml")


def test_load_config_invalid_toml(tmp_path):
    path = tmp_path / "bad.toml"
    path.write_text("[app]\n  staging_dir = \n")
    with pytest.raises(ConfigError, match="Invalid TOML"):
        load_config(path)


def test_load_config_missing_section(config_file):
    path = config_file.parent / "no-app.toml"
    path.write_text(VALID_TOML.replace("[app]\n", ""))
    with pytest.raises(ConfigError, match=r"Missing required config value: \[app\] staging_dir"):
        load_config(path)


def test_load_config_missing_key(config_file):
    path = config_file.parent / "no-key.toml"
    path.write_text(VALID_TOML.replace('target_dir = "./target"\n', ""))
    with pytest.raises(ConfigError, match=r"Missing required config value: \[app\] target_dir"):
        load_config(path)


def test_load_config_missing_db_path(config_file):
    path = config_file.parent / "no-db.toml"
    path.write_text(VALID_TOML.replace('db_path = "./llm_bookkeeper.db"\n', ""))
    with pytest.raises(ConfigError, match=r"Missing required config value: \[app\] db_path"):
        load_config(path)


def test_load_config_invalid_path_type(config_file):
    path = config_file.parent / "bad-path.toml"
    path.write_text(VALID_TOML.replace('staging_dir = "./staging"', "staging_dir = 42"))
    with pytest.raises(ConfigError, match=r"must be a non-empty string: \[app\] staging_dir"):
        load_config(path)


def test_load_config_non_positive_threshold(config_file):
    path = config_file.parent / "bad-threshold.toml"
    path.write_text(VALID_TOML.replace("poll_interval_seconds = 5", "poll_interval_seconds = 0"))
    with pytest.raises(ConfigError, match=r"must be positive: \[thresholds\] poll_interval_seconds"):
        load_config(path)


def test_load_config_non_integer_polls(config_file):
    path = config_file.parent / "bad-polls.toml"
    path.write_text(VALID_TOML.replace("size_stability_polls = 2", "size_stability_polls = 2.5"))
    with pytest.raises(ConfigError, match=r"must be an integer: \[thresholds\] size_stability_polls"):
        load_config(path)


def test_load_config_invalid_url(config_file):
    path = config_file.parent / "bad-url.toml"
    path.write_text(
        VALID_TOML.replace(
            'embedding = "https://api.openai.com/v1/embeddings"',
            'embedding = "ftp://not-a-url"',
        )
    )
    with pytest.raises(ConfigError, match=r"must be an http\(s\) URL: \[endpoints\] embedding"):
        load_config(path)


def test_env_var_override(config_file, monkeypatch):
    monkeypatch.setenv("LLMBK_STAGING_DIR", "./staging-override")
    monkeypatch.setenv("LLMBK_EMBEDDING_ENDPOINT", "http://localhost:11434/v1/embeddings")
    monkeypatch.setenv("LLMBK_DB_PATH", "./override.db")
    config = load_config(config_file)
    assert config.staging_dir == Path("./staging-override")
    assert config.endpoints.embedding == "http://localhost:11434/v1/embeddings"
    assert config.db_path == Path("./override.db")
    assert config.target_dir == Path("./target")
    assert config.endpoints.vision == "https://api.openai.com/v1/chat/completions"


def test_check_directories_passes_when_present(tmp_path):
    staging = tmp_path / "staging"
    target = tmp_path / "target"
    staging.mkdir()
    target.mkdir()
    config = _make_config(staging, target, tmp_path / "llm_bookkeeper.db", tmp_path / "config.toml")
    check_directories(config)


def test_check_directories_fails_when_missing(tmp_path):
    config = _make_config(
        tmp_path / "staging", tmp_path / "target", tmp_path / "llm_bookkeeper.db", tmp_path / "config.toml"
    )
    with pytest.raises(ConfigError, match="Required directories are missing"):
        check_directories(config)


def test_main_check_passes(config_file, tmp_path, monkeypatch):
    monkeypatch.chdir(config_file.parent)
    (config_file.parent / "staging").mkdir()
    (config_file.parent / "target").mkdir()
    assert main(["--config", str(config_file), "--check"]) == 0


def test_main_check_fails_on_missing_dirs(config_file, tmp_path, monkeypatch):
    monkeypatch.chdir(config_file.parent)
    assert main(["--config", str(config_file), "--check"]) == 1


def test_main_check_fails_on_bad_config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["--config", str(tmp_path / "nope.toml"), "--check"]) == 1
