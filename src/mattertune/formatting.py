"""Track metadata formatting and D-Bus value conversion helpers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

try:
    import dbus
except ImportError:  # pragma: no cover - allows non-Linux/minimal unit test runs
    dbus = None  # type: ignore[assignment]

MAX_STATUS_TEXT_LENGTH = 100


def _extract_artist(artist_values: Any) -> str:
    if isinstance(artist_values, str):
        return artist_values.strip()
    if isinstance(artist_values, (list, tuple)):
        for item in artist_values:
            candidate = str(item).strip()
            if candidate:
                return candidate
    return ""


def _truncate(text: str, max_length: int) -> str:
    if max_length <= 0 or len(text) <= max_length:
        return text
    if max_length <= 3:
        return text[:max_length]
    return f"{text[: max_length - 3].rstrip()}..."


def format_track(
    metadata: Mapping[str, Any],
    *,
    max_length: int = MAX_STATUS_TEXT_LENGTH,
    include_album: bool = True,
    status_format: str | None = None,
) -> str | None:
    """Format MPRIS metadata into a Mattermost status line.

    By default returns ``Artist - Title [Album]`` (omitting empty artist or
    album parts, or omitting the album when ``include_album=False``). When
    ``status_format`` is provided, formats using ``{artist}``, ``{title}``, and
    ``{album}`` placeholders. Truncates to ``max_length`` characters if needed,
    or returns ``None`` when no title is available.
    """
    title = str(metadata.get("xesam:title", "")).strip()
    if not title:
        return None

    artist = _extract_artist(metadata.get("xesam:artist", []))
    album = str(metadata.get("xesam:album", "")).strip()

    if status_format:
        rendered = status_format.format(
            artist=artist,
            title=title,
            album=album if include_album else "",
        )
        status = " ".join(rendered.split())
        if not status:
            return None
        return _truncate(status, max_length)

    status = f"{artist} - {title}" if artist else title
    if include_album and album:
        status = f"{status} [{album}]"

    return _truncate(status, max_length)


def to_plain(value: Any) -> Any:
    """Recursively convert dbus-python types into plain Python primitives."""
    if dbus is not None:
        if isinstance(value, (dbus.String, dbus.ObjectPath, dbus.Signature)):
            return str(value)
        if isinstance(value, dbus.Boolean):
            return bool(value)
        if isinstance(
            value,
            (
                dbus.Int16,
                dbus.Int32,
                dbus.Int64,
                dbus.UInt16,
                dbus.UInt32,
                dbus.UInt64,
                dbus.Byte,
            ),
        ):
            return int(value)
        if isinstance(value, dbus.Double):
            return float(value)
        if isinstance(value, dbus.Array):
            return [to_plain(item) for item in value]
        if isinstance(value, dbus.Dictionary):
            return {str(to_plain(key)): to_plain(item) for key, item in value.items()}
        if isinstance(value, dbus.Struct):
            return tuple(to_plain(item) for item in value)

    if isinstance(value, dict):
        return {str(to_plain(key)): to_plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [to_plain(item) for item in value]
    if isinstance(value, tuple):
        return tuple(to_plain(item) for item in value)
    return value
