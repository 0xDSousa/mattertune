"""Configuration loading and validation for Mattertune."""

from __future__ import annotations

import os
import string
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

DEFAULT_STATUS_EMOJI = "musical_note"
DEFAULT_FALLBACK_EMOJI = "musical_note"
DEFAULT_PLAYER = "spotify"
DEFAULT_DEBOUNCE_SECONDS = 0.25
DEFAULT_RECONCILE_SECONDS = 2.0
DEFAULT_DISAPPEAR_SECONDS = 1.5
DEFAULT_REQUEST_TIMEOUT = 10.0
DEFAULT_MAX_STATUS_LENGTH = 100
DEFAULT_INCLUDE_ALBUM = True
DEFAULT_CLEAR_ON_EXIT = True

TRUTHY_VALUES = frozenset({"1", "true", "yes", "on"})
FALSY_VALUES = frozenset({"0", "false", "no", "off"})
ALLOWED_FORMAT_FIELDS = frozenset({"artist", "title", "album"})
MPRIS_PREFIX = "org.mpris.MediaPlayer2."


class ConfigError(ValueError):
    """Raised when required configuration is missing or invalid."""


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE .env file without external dependencies."""
    values: dict[str, str] = {}
    content = path.read_text(encoding="utf-8")

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue

        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        values[key] = value

    return values


def _parse_float(name: str, raw: str, *, allow_zero: bool = False) -> float:
    try:
        parsed = float(raw)
    except ValueError as err:
        raise ConfigError(f"{name} must be a number, got {raw!r}.") from err

    if allow_zero:
        if parsed < 0:
            raise ConfigError(f"{name} must be >= 0, got {parsed}.")
    elif parsed <= 0:
        raise ConfigError(f"{name} must be > 0, got {parsed}.")

    return parsed


def _parse_int(name: str, raw: str, *, minimum: int = 1) -> int:
    try:
        parsed = int(raw)
    except ValueError as err:
        raise ConfigError(f"{name} must be an integer, got {raw!r}.") from err

    if parsed < minimum:
        raise ConfigError(f"{name} must be >= {minimum}, got {parsed}.")

    return parsed


def _parse_bool(name: str, raw: str, *, default: bool) -> bool:
    normalized = raw.strip().lower()
    if not normalized:
        return default
    if normalized in TRUTHY_VALUES:
        return True
    if normalized in FALSY_VALUES:
        return False
    raise ConfigError(f"{name} must be a boolean (true/false), got {raw!r}.")


def _validate_status_format(template: str) -> str:
    formatter = string.Formatter()
    try:
        fields = [
            field_name
            for _, field_name, _, _ in formatter.parse(template)
            if field_name is not None
        ]
    except ValueError as err:
        raise ConfigError(f"Invalid MATTERTUNE_STATUS_FORMAT: {err}") from err

    unknown = sorted({field for field in fields if field not in ALLOWED_FORMAT_FIELDS})
    if unknown:
        allowed = ", ".join(sorted(ALLOWED_FORMAT_FIELDS))
        raise ConfigError(
            f"Unsupported placeholder(s) in MATTERTUNE_STATUS_FORMAT: {', '.join(unknown)}. "
            f"Allowed placeholders: {allowed}."
        )
    return template


def _normalize_player_prefix(player: str) -> str:
    cleaned = player.strip()
    if not cleaned:
        raise ConfigError("MATTERTUNE_PLAYER must not be empty.")
    if cleaned.startswith(MPRIS_PREFIX):
        return cleaned
    return f"{MPRIS_PREFIX}{cleaned}"


def _get_first(env: Mapping[str, str], *keys: str, default: str = "") -> str:
    for key in keys:
        value = env.get(key)
        if value is not None and value != "":
            return value
    return default


@dataclass(frozen=True, slots=True)
class Config:
    """Runtime settings for Mattertune."""

    mm_url: str
    mm_token: str
    mm_user_id: str
    status_emoji: str = DEFAULT_STATUS_EMOJI
    fallback_emoji: str = DEFAULT_FALLBACK_EMOJI
    player: str = DEFAULT_PLAYER
    status_format: str | None = None
    include_album: bool = DEFAULT_INCLUDE_ALBUM
    max_status_length: int = DEFAULT_MAX_STATUS_LENGTH
    clear_on_exit: bool = DEFAULT_CLEAR_ON_EXIT
    debounce_seconds: float = DEFAULT_DEBOUNCE_SECONDS
    reconcile_seconds: float = DEFAULT_RECONCILE_SECONDS
    disappear_seconds: float = DEFAULT_DISAPPEAR_SECONDS
    request_timeout: float = DEFAULT_REQUEST_TIMEOUT
    debug: bool = False

    @property
    def status_api_url(self) -> str:
        """Return the Mattermost custom status API endpoint URL."""
        return f"{self.mm_url}/api/v4/users/{self.mm_user_id}/status/custom"

    @property
    def mpris_service_prefix(self) -> str:
        """Return the D-Bus MPRIS service name prefix for the configured player."""
        return _normalize_player_prefix(self.player)

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        *,
        env_file: Path | None = None,
        debug_override: bool | None = None,
        player_override: str | None = None,
    ) -> Config:
        """Build and validate a Config instance from environment variables."""
        merged: dict[str, str] = {}
        if env_file is not None:
            if not env_file.is_file():
                raise ConfigError(f"Environment file not found: {env_file}")
            merged.update(parse_env_file(env_file))

        source_env = os.environ if environ is None else environ
        merged.update(source_env)

        mm_url = merged.get("MM_URL", "").strip().rstrip("/")
        token = merged.get("MM_TOKEN", "").strip()
        user_id = merged.get("MM_USER_ID", "").strip()

        missing = [
            name
            for name, value in (
                ("MM_URL", mm_url),
                ("MM_TOKEN", token),
                ("MM_USER_ID", user_id),
            )
            if not value
        ]
        if missing:
            raise ConfigError(f"Missing required environment variable(s): {', '.join(missing)}.")

        if not mm_url.startswith(("https://", "http://")):
            raise ConfigError(f"MM_URL must start with https:// or http://, got {mm_url!r}.")

        status_emoji = (
            merged.get("MM_STATUS_EMOJI", DEFAULT_STATUS_EMOJI).strip() or DEFAULT_STATUS_EMOJI
        )
        fallback_emoji = (
            merged.get("MM_FALLBACK_EMOJI", DEFAULT_FALLBACK_EMOJI).strip()
            or DEFAULT_FALLBACK_EMOJI
        )

        raw_player = (
            player_override
            if player_override is not None
            else merged.get("MATTERTUNE_PLAYER", DEFAULT_PLAYER)
        )
        _normalize_player_prefix(raw_player)
        player = raw_player.strip()

        raw_format = merged.get("MATTERTUNE_STATUS_FORMAT", "").strip()
        status_format = _validate_status_format(raw_format) if raw_format else None

        include_album = _parse_bool(
            "MATTERTUNE_INCLUDE_ALBUM",
            merged.get("MATTERTUNE_INCLUDE_ALBUM", ""),
            default=DEFAULT_INCLUDE_ALBUM,
        )
        max_status_length = _parse_int(
            "MATTERTUNE_MAX_STATUS_LENGTH",
            merged.get("MATTERTUNE_MAX_STATUS_LENGTH", str(DEFAULT_MAX_STATUS_LENGTH)),
            minimum=1,
        )
        clear_on_exit = _parse_bool(
            "MATTERTUNE_CLEAR_ON_EXIT",
            merged.get("MATTERTUNE_CLEAR_ON_EXIT", ""),
            default=DEFAULT_CLEAR_ON_EXIT,
        )

        debounce_raw = _get_first(
            merged,
            "MATTERTUNE_DEBOUNCE_SECONDS",
            default=str(DEFAULT_DEBOUNCE_SECONDS),
        )
        debounce_seconds = _parse_float(
            "MATTERTUNE_DEBOUNCE_SECONDS", debounce_raw, allow_zero=True
        )

        reconcile_raw = _get_first(
            merged,
            "MATTERTUNE_RECONCILE_SECONDS",
            "SPOTIMOST_RECONCILE_SECONDS",
            default=str(DEFAULT_RECONCILE_SECONDS),
        )
        reconcile_seconds = _parse_float("MATTERTUNE_RECONCILE_SECONDS", reconcile_raw)

        disappear_raw = _get_first(
            merged,
            "MATTERTUNE_DISAPPEAR_SECONDS",
            default=str(DEFAULT_DISAPPEAR_SECONDS),
        )
        disappear_seconds = _parse_float(
            "MATTERTUNE_DISAPPEAR_SECONDS", disappear_raw, allow_zero=True
        )

        timeout_raw = _get_first(
            merged,
            "MATTERTUNE_REQUEST_TIMEOUT",
            default=str(DEFAULT_REQUEST_TIMEOUT),
        )
        request_timeout = _parse_float("MATTERTUNE_REQUEST_TIMEOUT", timeout_raw)

        if debug_override is not None:
            debug = debug_override
        else:
            debug_raw = _get_first(merged, "MATTERTUNE_DEBUG", "SPOTIMOST_DEBUG", default="")
            debug = _parse_bool("MATTERTUNE_DEBUG", debug_raw, default=False)

        return cls(
            mm_url=mm_url,
            mm_token=token,
            mm_user_id=user_id,
            status_emoji=status_emoji,
            fallback_emoji=fallback_emoji,
            player=player,
            status_format=status_format,
            include_album=include_album,
            max_status_length=max_status_length,
            clear_on_exit=clear_on_exit,
            debounce_seconds=debounce_seconds,
            reconcile_seconds=reconcile_seconds,
            disappear_seconds=disappear_seconds,
            request_timeout=request_timeout,
            debug=debug,
        )
