"""Tests for the MPRIS watcher state machine and CLI helpers."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from mattertune.cli import build_parser
from mattertune.config import Config
from mattertune.mattermost import MattermostClient
from mattertune.watcher import (
    PLAYER_INTERFACE,
    SpotifyMprisWatcher,
    is_matching_service_name,
)


class FakeDBusError(Exception):
    """Test double for dbus.DBusException."""


class FakeGLib:
    """Minimal GLib timer test double."""

    def __init__(self) -> None:
        self._next_id = 1
        self.timers: dict[int, tuple[int, Any]] = {}
        self.removed: list[int] = []

    def timeout_add(self, interval_ms: int, callback: Any) -> int:
        source_id = self._next_id
        self._next_id += 1
        self.timers[source_id] = (interval_ms, callback)
        return source_id

    def source_remove(self, source_id: int) -> bool:
        self.removed.append(source_id)
        self.timers.pop(source_id, None)
        return True


class FakeDBusModule:
    """Minimal dbus module test double."""

    DBusException = FakeDBusError

    def __init__(self, bus: Any, properties: Any) -> None:
        self._bus = bus
        self._properties = properties

    def SessionBus(self) -> Any:  # noqa: N802
        return self._bus

    def Interface(self, _obj: Any, _iface: str) -> Any:  # noqa: N802
        return self._properties


class FakeDBusGLibModule:
    def DBusGMainLoop(self, *, set_as_default: bool = True) -> None:  # noqa: N802
        self.set_as_default = set_as_default


def _make_watcher(
    *,
    player_state: dict[str, Any] | None = None,
    names: list[str] | None = None,
    player: str = "spotify",
) -> tuple[SpotifyMprisWatcher, MagicMock, FakeGLib, MagicMock]:
    config = Config(
        mm_url="https://chat.example.com",
        mm_token="tok",
        mm_user_id="uid",
        player=player,
        debounce_seconds=0.25,
        reconcile_seconds=2.0,
    )
    client = MagicMock(spec=MattermostClient)
    client.update_status.return_value = "musical_note"

    bus = MagicMock()
    bus.list_names.return_value = ["org.mpris.MediaPlayer2.spotify"] if names is None else names
    bus.get_name_owner.return_value = ":1.42"
    bus.get_object.return_value = object()

    properties = MagicMock()
    properties.GetAll.return_value = player_state or {
        "PlaybackStatus": "Playing",
        "Metadata": {
            "xesam:artist": ["Radiohead"],
            "xesam:title": "Weird Fishes/Arpeggi",
            "xesam:album": "In Rainbows",
        },
    }

    glib = FakeGLib()
    watcher = SpotifyMprisWatcher(
        config=config,
        client=client,
        dbus_module=FakeDBusModule(bus, properties),
        dbus_glib_module=FakeDBusGLibModule(),
        glib_module=glib,
    )
    return watcher, client, glib, properties


def test_is_matching_service_name() -> None:
    assert is_matching_service_name("org.mpris.MediaPlayer2.spotify")
    assert is_matching_service_name("org.mpris.MediaPlayer2.spotify.instance123")
    assert not is_matching_service_name("org.mpris.MediaPlayer2.vlc")
    assert not is_matching_service_name("org.mpris.MediaPlayer2.spotifyd")
    assert is_matching_service_name("org.mpris.MediaPlayer2.vlc", "org.mpris.MediaPlayer2.vlc")


def test_sync_status_updates_once_and_clears_on_pause() -> None:
    watcher, client, _glib, properties = _make_watcher()
    watcher.start()

    watcher.sync_status()
    watcher.sync_status()  # identical track should not re-PUT

    client.update_status.assert_called_once_with("Radiohead - Weird Fishes/Arpeggi [In Rainbows]")
    assert watcher.last_status_text == "Radiohead - Weird Fishes/Arpeggi [In Rainbows]"

    properties.GetAll.return_value = {"PlaybackStatus": "Paused", "Metadata": {}}
    watcher.sync_status()

    client.clear_status.assert_called_once()
    assert watcher.last_status_text is None


def test_on_properties_changed_accepts_sender_and_filters_other_players() -> None:
    watcher, _client, _glib, _properties = _make_watcher()
    watcher.start()
    watcher.debounced_sync()
    assert watcher.pending_sync_source_id is None

    # Signal from another MPRIS player (different sender) is ignored.
    watcher.on_properties_changed(
        PLAYER_INTERFACE,
        {"PlaybackStatus": "Playing"},
        [],
        sender=":1.999",
    )
    assert watcher.pending_sync_source_id is None

    # Signal from Spotify's owner schedules a debounced sync.
    watcher.on_properties_changed(
        PLAYER_INTERFACE,
        {"Metadata": {}},
        [],
        sender=":1.42",
    )
    assert watcher.pending_sync_source_id is not None


def test_disappear_confirmed_clears_status_when_player_is_gone() -> None:
    watcher, client, _glib, _properties = _make_watcher()
    watcher.start()
    watcher.sync_status()

    watcher.bus.list_names.return_value = []
    watcher.on_name_owner_changed("org.mpris.MediaPlayer2.spotify", ":1.42", "")
    assert watcher.pending_disappear_source_id is not None

    watcher.handle_disappear_confirmed()
    client.clear_status.assert_called_once()
    assert watcher.pending_reconcile_source_id is None


def test_cli_parser_flags() -> None:
    args = build_parser().parse_args(
        ["--debug", "--no-env-file", "--player", "vlc", "--check-config"]
    )
    assert args.debug is True
    assert args.no_env_file is True
    assert args.player == "vlc"
    assert args.check_config is True
    assert args.env_file is None
