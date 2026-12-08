"""Signal-driven MPRIS media player watcher over Linux session D-Bus."""

from __future__ import annotations

import logging
from typing import Any

import requests

from mattertune.config import Config
from mattertune.formatting import format_track, to_plain
from mattertune.mattermost import MattermostClient

logger = logging.getLogger(__name__)

SPOTIFY_SERVICE_PREFIX = "org.mpris.MediaPlayer2.spotify"
MPRIS_PATH = "/org/mpris/MediaPlayer2"
PLAYER_INTERFACE = "org.mpris.MediaPlayer2.Player"
PROPERTIES_INTERFACE = "org.freedesktop.DBus.Properties"
DBUS_INTERFACE = "org.freedesktop.DBus"
DBUS_PATH = "/org/freedesktop/DBus"


class DependencyError(RuntimeError):
    """Raised when required Linux D-Bus / GLib bindings are unavailable."""


def load_dbus_glib() -> tuple[Any, Any, Any]:
    """Import and return ``(dbus, dbus.mainloop.glib, GLib)``."""
    try:
        import dbus
        import dbus.mainloop.glib
        from gi.repository import GLib  # pyright: ignore[reportAttributeAccessIssue]
    except ImportError as err:
        raise DependencyError(
            "Missing Linux desktop D-Bus/GLib dependencies. "
            "On Ubuntu/Debian, install them with:\n"
            "  sudo apt install python3-dbus python3-gi python3-requests"
        ) from err

    return dbus, dbus.mainloop.glib, GLib


def is_matching_service_name(name: str, service_prefix: str = SPOTIFY_SERVICE_PREFIX) -> bool:
    """Return True when the D-Bus service name matches the configured MPRIS prefix."""
    return name == service_prefix or name.startswith(f"{service_prefix}.")


class SpotifyMprisWatcher:
    """Watch MPRIS D-Bus signals (Spotify by default) and sync Mattermost status."""

    def __init__(
        self,
        config: Config,
        client: MattermostClient,
        *,
        dbus_module: Any | None = None,
        dbus_glib_module: Any | None = None,
        glib_module: Any | None = None,
    ) -> None:
        self.config = config
        self.client = client
        self._service_prefix = config.mpris_service_prefix
        self._dbus = dbus_module
        self._dbus_glib = dbus_glib_module
        self._glib = glib_module

        self.bus: Any = None
        self.main_loop: Any = None
        self.spotify_properties: Any = None
        self.spotify_service_name: str | None = None
        self.spotify_owner: str | None = None
        self.pending_sync_source_id: int | None = None
        self.pending_disappear_source_id: int | None = None
        self.pending_reconcile_source_id: int | None = None
        self.last_status_text: str | None = None
        self.last_emoji_used: str | None = None
        self.properties_receiver_added = False

    def _ensure_runtime_modules(self) -> tuple[Any, Any, Any]:
        if self._dbus is None or self._dbus_glib is None or self._glib is None:
            dbus_mod, dbus_glib_mod, glib_mod = load_dbus_glib()
            if self._dbus is None:
                self._dbus = dbus_mod
            if self._dbus_glib is None:
                self._dbus_glib = dbus_glib_mod
            if self._glib is None:
                self._glib = glib_mod
        return self._dbus, self._dbus_glib, self._glib

    def connect(self) -> None:
        """Connect to the session D-Bus and register MPRIS signal receivers."""
        dbus_mod, dbus_glib_mod, _ = self._ensure_runtime_modules()
        dbus_glib_mod.DBusGMainLoop(set_as_default=True)
        self.bus = dbus_mod.SessionBus()

        self.bus.add_signal_receiver(
            self.on_name_owner_changed,
            signal_name="NameOwnerChanged",
            dbus_interface=DBUS_INTERFACE,
            bus_name="org.freedesktop.DBus",
            path=DBUS_PATH,
        )

        if not self.properties_receiver_added:
            self.bus.add_signal_receiver(
                self.on_properties_changed,
                signal_name="PropertiesChanged",
                dbus_interface=PROPERTIES_INTERFACE,
                path=MPRIS_PATH,
                sender_keyword="sender",
            )
            self.properties_receiver_added = True

    def discover_spotify_service(self) -> str | None:
        """Find the first matching MPRIS service currently present on the bus."""
        if self.bus is None:
            return None

        names = self.bus.list_names() or []
        for name in names:
            name_str = str(name)
            if is_matching_service_name(name_str, self._service_prefix):
                return name_str
        return None

    def bind_spotify(self, service_name: str | None = None) -> bool:
        """Bind to the target MPRIS properties interface."""
        if self.bus is None:
            return False

        dbus_mod, _, _ = self._ensure_runtime_modules()

        target_service = service_name or self.spotify_service_name
        if target_service is None:
            target_service = self.discover_spotify_service()
        if target_service is None:
            self.spotify_properties = None
            self.spotify_service_name = None
            self.spotify_owner = None
            return False

        try:
            player_obj = self.bus.get_object(target_service, MPRIS_PATH)
            self.spotify_properties = dbus_mod.Interface(player_obj, PROPERTIES_INTERFACE)
            self.spotify_service_name = target_service
            self.spotify_owner = str(self.bus.get_name_owner(target_service))
            self.start_reconcile_timer()
            logger.debug(
                "Bound MPRIS service=%s owner=%s",
                self.spotify_service_name,
                self.spotify_owner,
            )
            return True
        except dbus_mod.DBusException:
            self.spotify_properties = None
            logger.debug("bind_spotify failed for service=%s", target_service)
            return False

    def start(self) -> None:
        """Connect to D-Bus and trigger the initial sync attempt."""
        self.connect()
        if self.bind_spotify():
            self.schedule_sync()
        else:
            logger.info(
                "Waiting for MPRIS player (%s) on session D-Bus...",
                self._service_prefix,
            )

    def stop(self) -> None:
        """Cancel active GLib timers and quit the main loop."""
        glib_mod = self._glib
        if glib_mod is not None:
            if self.pending_sync_source_id is not None:
                glib_mod.source_remove(self.pending_sync_source_id)
                self.pending_sync_source_id = None

            if self.pending_disappear_source_id is not None:
                glib_mod.source_remove(self.pending_disappear_source_id)
                self.pending_disappear_source_id = None

        self.stop_reconcile_timer()

        if self.main_loop is not None and self.main_loop.is_running():
            self.main_loop.quit()

    def on_name_owner_changed(self, name: str, old_owner: str, new_owner: str) -> None:
        """Handle MPRIS service appearance and disappearance events."""
        if not is_matching_service_name(name, self._service_prefix):
            return

        _, _, glib_mod = self._ensure_runtime_modules()

        if new_owner and not old_owner:
            logger.info("Player appeared on D-Bus: %s", name)
            if self.pending_disappear_source_id is not None:
                glib_mod.source_remove(self.pending_disappear_source_id)
                self.pending_disappear_source_id = None
            self.spotify_service_name = name
            self.spotify_owner = new_owner
            self.bind_spotify(name)
            self.schedule_sync()
        elif old_owner and not new_owner:
            logger.info("Player disappeared from D-Bus: %s", name)
            if self.spotify_service_name == name:
                self.spotify_properties = None
                self.spotify_owner = None
                self.spotify_service_name = None

                # Players like Spotify can switch service names during startup; confirm exit.
                if self.pending_disappear_source_id is not None:
                    glib_mod.source_remove(self.pending_disappear_source_id)
                delay_ms = max(0, int(self.config.disappear_seconds * 1000))
                self.pending_disappear_source_id = glib_mod.timeout_add(
                    delay_ms, self.handle_disappear_confirmed
                )

    def handle_disappear_confirmed(self) -> bool:
        """Confirm player disappearance before clearing the Mattermost status."""
        self.pending_disappear_source_id = None

        if self.bind_spotify():
            self.schedule_sync()
            return False

        self.stop_reconcile_timer()
        self.clear_status_if_needed(force=True)
        return False

    def start_reconcile_timer(self) -> None:
        """Start periodic reconciliation while the player is active."""
        if self.pending_reconcile_source_id is not None:
            return

        _, _, glib_mod = self._ensure_runtime_modules()
        interval_ms = max(250, int(self.config.reconcile_seconds * 1000))
        self.pending_reconcile_source_id = glib_mod.timeout_add(interval_ms, self.reconcile_tick)
        logger.debug("Started reconcile timer every %dms", interval_ms)

    def stop_reconcile_timer(self) -> None:
        """Stop the periodic reconciliation timer if active."""
        if self.pending_reconcile_source_id is not None and self._glib is not None:
            self._glib.source_remove(self.pending_reconcile_source_id)
            self.pending_reconcile_source_id = None
            logger.debug("Stopped reconcile timer")

    def reconcile_tick(self) -> bool:
        """Run a periodic sync tick; return True to keep the timer running."""
        if self.spotify_service_name is None and self.discover_spotify_service() is None:
            self.pending_reconcile_source_id = None
            logger.debug("Reconcile timer ended (no matching MPRIS service)")
            return False

        logger.debug("Periodic reconcile tick")
        self.schedule_sync()
        return True

    def on_properties_changed(
        self,
        interface_name: str,
        changed_properties: dict[str, Any],
        invalidated_properties: list[str],
        sender: str | None = None,
    ) -> None:
        """Handle relevant MPRIS property changes and schedule a sync."""
        if interface_name != PLAYER_INTERFACE:
            return

        if self.spotify_owner is not None and sender is not None and sender != self.spotify_owner:
            return

        changed_keys = {str(key) for key in changed_properties}
        invalidated_keys = {str(key) for key in invalidated_properties}
        relevant_keys = changed_keys | invalidated_keys

        if "Metadata" in relevant_keys or "PlaybackStatus" in relevant_keys:
            logger.debug(
                "Properties changed sender=%s changed=%s invalidated=%s",
                sender,
                sorted(changed_keys),
                sorted(invalidated_keys),
            )
            self.schedule_sync()

    def schedule_sync(self) -> None:
        """Debounce and schedule a near-term synchronization run."""
        _, _, glib_mod = self._ensure_runtime_modules()
        if self.pending_sync_source_id is not None:
            glib_mod.source_remove(self.pending_sync_source_id)

        delay_ms = max(0, int(self.config.debounce_seconds * 1000))
        self.pending_sync_source_id = glib_mod.timeout_add(delay_ms, self.debounced_sync)

    def debounced_sync(self) -> bool:
        """Execute the queued sync and stop this one-shot timer."""
        self.pending_sync_source_id = None
        self.sync_status()
        return False

    def sync_status(self) -> None:
        """Read player state and update or clear the Mattermost status."""
        dbus_mod, _, _ = self._ensure_runtime_modules()

        # Players can appear on D-Bus before MPRIS properties are ready.
        if self.spotify_properties is None and not self.bind_spotify():
            self.clear_status_if_needed(force=False)
            if self.spotify_service_name is not None or self.discover_spotify_service() is not None:
                logger.debug("Retrying sync after bind failure")
                self.schedule_sync()
            return

        properties = self.spotify_properties
        if properties is None:
            return

        try:
            player_state = properties.GetAll(PLAYER_INTERFACE)
        except dbus_mod.DBusException as err:
            logger.warning("D-Bus read failed: %s", err)
            self.spotify_properties = None
            self.clear_status_if_needed(force=False)
            if self.spotify_service_name is not None or self.discover_spotify_service() is not None:
                logger.debug("Retrying sync after GetAll failure")
                self.schedule_sync()
            return

        state = to_plain(player_state)
        playback_status = str(state.get("PlaybackStatus", ""))
        metadata = state.get("Metadata", {})
        if not isinstance(metadata, dict):
            metadata = {}

        track_text = format_track(
            metadata,
            max_length=self.config.max_status_length,
            include_album=self.config.include_album,
            status_format=self.config.status_format,
        )
        logger.debug("playback_status=%r track_text=%r", playback_status, track_text)

        if playback_status != "Playing" or not track_text:
            self.clear_status_if_needed(force=False)
            return

        if track_text == self.last_status_text:
            return

        try:
            emoji_used = self.client.update_status(track_text)
        except requests.RequestException as err:
            logger.warning("Status update failed: %s", err)
            return

        self.last_status_text = track_text
        self.last_emoji_used = emoji_used
        logger.info("Updated status: %s (%s)", track_text, emoji_used)

    def clear_status_if_needed(self, *, force: bool) -> None:
        """Clear Mattermost status when forced or when a status is currently set."""
        if not force and self.last_status_text is None:
            return

        try:
            self.client.clear_status()
        except requests.RequestException as err:
            logger.warning("Failed to clear custom status: %s", err)
            return

        self.last_status_text = None
        self.last_emoji_used = None
        logger.info("Cleared custom status")
