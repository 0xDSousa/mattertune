"""Tests for configuration loading and validation."""

from pathlib import Path

import pytest

from mattertune.config import (
    DEFAULT_CLEAR_ON_EXIT,
    DEFAULT_DEBOUNCE_SECONDS,
    DEFAULT_DISAPPEAR_SECONDS,
    DEFAULT_FALLBACK_EMOJI,
    DEFAULT_INCLUDE_ALBUM,
    DEFAULT_MAX_STATUS_LENGTH,
    DEFAULT_PLAYER,
    DEFAULT_RECONCILE_SECONDS,
    DEFAULT_REQUEST_TIMEOUT,
    DEFAULT_STATUS_EMOJI,
    Config,
    ConfigError,
    parse_env_file,
)

BASE_ENV = {
    "MM_URL": "https://mattermost.example.com",
    "MM_TOKEN": "tok",
    "MM_USER_ID": "uid",
}


def test_config_from_env_defaults() -> None:
    cfg = Config.from_env(BASE_ENV)

    assert cfg.mm_url == "https://mattermost.example.com"
    assert cfg.mm_token == "tok"
    assert cfg.mm_user_id == "uid"
    assert cfg.status_emoji == DEFAULT_STATUS_EMOJI
    assert cfg.fallback_emoji == DEFAULT_FALLBACK_EMOJI
    assert cfg.player == DEFAULT_PLAYER
    assert cfg.mpris_service_prefix == "org.mpris.MediaPlayer2.spotify"
    assert cfg.status_format is None
    assert cfg.include_album is DEFAULT_INCLUDE_ALBUM
    assert cfg.max_status_length == DEFAULT_MAX_STATUS_LENGTH
    assert cfg.clear_on_exit is DEFAULT_CLEAR_ON_EXIT
    assert cfg.debounce_seconds == DEFAULT_DEBOUNCE_SECONDS
    assert cfg.reconcile_seconds == DEFAULT_RECONCILE_SECONDS
    assert cfg.disappear_seconds == DEFAULT_DISAPPEAR_SECONDS
    assert cfg.request_timeout == DEFAULT_REQUEST_TIMEOUT
    assert cfg.debug is False
    assert cfg.status_api_url == "https://mattermost.example.com/api/v4/users/uid/status/custom"


def test_config_from_env_custom_values_and_trailing_slash() -> None:
    cfg = Config.from_env(
        {
            "MM_URL": "https://mm.example.org///",
            "MM_TOKEN": "tok",
            "MM_USER_ID": "uid",
            "MM_STATUS_EMOJI": "headphones",
            "MM_FALLBACK_EMOJI": "notes",
            "MATTERTUNE_PLAYER": "ncspot",
            "MATTERTUNE_STATUS_FORMAT": "{artist} — {title}",
            "MATTERTUNE_INCLUDE_ALBUM": "false",
            "MATTERTUNE_MAX_STATUS_LENGTH": "80",
            "MATTERTUNE_CLEAR_ON_EXIT": "no",
            "MATTERTUNE_DEBOUNCE_SECONDS": "0.5",
            "MATTERTUNE_RECONCILE_SECONDS": "5",
            "MATTERTUNE_DISAPPEAR_SECONDS": "2.5",
            "MATTERTUNE_REQUEST_TIMEOUT": "15",
            "MATTERTUNE_DEBUG": "true",
        }
    )

    assert cfg.mm_url == "https://mm.example.org"
    assert cfg.status_emoji == "headphones"
    assert cfg.fallback_emoji == "notes"
    assert cfg.player == "ncspot"
    assert cfg.mpris_service_prefix == "org.mpris.MediaPlayer2.ncspot"
    assert cfg.status_format == "{artist} — {title}"
    assert cfg.include_album is False
    assert cfg.max_status_length == 80
    assert cfg.clear_on_exit is False
    assert cfg.debounce_seconds == 0.5
    assert cfg.reconcile_seconds == 5.0
    assert cfg.disappear_seconds == 2.5
    assert cfg.request_timeout == 15.0
    assert cfg.debug is True


def test_config_full_mpris_prefix_preserved() -> None:
    cfg = Config.from_env({**BASE_ENV, "MATTERTUNE_PLAYER": "org.mpris.MediaPlayer2.vlc"})
    assert cfg.mpris_service_prefix == "org.mpris.MediaPlayer2.vlc"


def test_config_legacy_spotimost_env_vars_supported() -> None:
    cfg = Config.from_env(
        {
            **BASE_ENV,
            "SPOTIMOST_RECONCILE_SECONDS": "3.5",
            "SPOTIMOST_DEBUG": "1",
        }
    )

    assert cfg.reconcile_seconds == 3.5
    assert cfg.debug is True


def test_config_missing_required_vars_raises() -> None:
    with pytest.raises(ConfigError, match="MM_URL"):
        Config.from_env({"MM_TOKEN": "tok", "MM_USER_ID": "uid"})

    with pytest.raises(ConfigError, match="MM_TOKEN"):
        Config.from_env({"MM_URL": "https://mm.example.org", "MM_USER_ID": "uid"})

    with pytest.raises(ConfigError, match="MM_USER_ID"):
        Config.from_env({"MM_URL": "https://mm.example.org", "MM_TOKEN": "tok"})


def test_config_invalid_url_and_format_and_numbers_raise() -> None:
    with pytest.raises(ConfigError, match="MM_URL"):
        Config.from_env({**BASE_ENV, "MM_URL": "chat.example.com"})

    with pytest.raises(ConfigError, match="MATTERTUNE_STATUS_FORMAT"):
        Config.from_env({**BASE_ENV, "MATTERTUNE_STATUS_FORMAT": "{artist} - {unknown}"})

    with pytest.raises(ConfigError, match="MATTERTUNE_RECONCILE_SECONDS"):
        Config.from_env({**BASE_ENV, "MATTERTUNE_RECONCILE_SECONDS": "abc"})

    with pytest.raises(ConfigError, match="MATTERTUNE_RECONCILE_SECONDS"):
        Config.from_env({**BASE_ENV, "MATTERTUNE_RECONCILE_SECONDS": "0"})

    with pytest.raises(ConfigError, match="MATTERTUNE_DEBOUNCE_SECONDS"):
        Config.from_env({**BASE_ENV, "MATTERTUNE_DEBOUNCE_SECONDS": "-1"})

    with pytest.raises(ConfigError, match="MATTERTUNE_MAX_STATUS_LENGTH"):
        Config.from_env({**BASE_ENV, "MATTERTUNE_MAX_STATUS_LENGTH": "0"})

    with pytest.raises(ConfigError, match="MATTERTUNE_INCLUDE_ALBUM"):
        Config.from_env({**BASE_ENV, "MATTERTUNE_INCLUDE_ALBUM": "maybe"})


def test_parse_env_file_and_precedence(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# Comment line\n"
        "export MM_TOKEN='file-token'\n"
        'MM_USER_ID="file-user"\n'
        "MM_URL=https://chat.example.com\n"
        "MM_STATUS_EMOJI=cd\n",
        encoding="utf-8",
    )

    parsed = parse_env_file(env_file)
    assert parsed == {
        "MM_TOKEN": "file-token",
        "MM_USER_ID": "file-user",
        "MM_URL": "https://chat.example.com",
        "MM_STATUS_EMOJI": "cd",
    }

    # Explicit environment overrides values from the .env file.
    cfg = Config.from_env(
        {"MM_TOKEN": "shell-token"},
        env_file=env_file,
        debug_override=True,
        player_override="vlc",
    )
    assert cfg.mm_token == "shell-token"
    assert cfg.mm_user_id == "file-user"
    assert cfg.mm_url == "https://chat.example.com"
    assert cfg.status_emoji == "cd"
    assert cfg.player == "vlc"
    assert cfg.debug is True


def test_missing_env_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        Config.from_env({}, env_file=tmp_path / "does-not-exist.env")
