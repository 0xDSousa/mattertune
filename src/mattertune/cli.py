"""Command-line entrypoint for Mattertune."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
from collections.abc import Sequence
from pathlib import Path

import requests

from mattertune import __version__
from mattertune.config import Config, ConfigError
from mattertune.mattermost import MattermostClient
from mattertune.watcher import DependencyError, SpotifyMprisWatcher, load_dbus_glib

logger = logging.getLogger(__name__)


def _discover_default_env_file(cwd: Path | None = None) -> Path | None:
    base = Path.cwd() if cwd is None else cwd
    for candidate in (".env", ".spotimost.env"):
        path = base / candidate
        if path.is_file():
            return path
    return None


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="mattertune",
        description=(
            "Sync your Mattermost custom status with Spotify (or any MPRIS player) "
            "on Linux using D-Bus signals."
        ),
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Path to a .env file to load (defaults to ./.env if present).",
    )
    parser.add_argument(
        "--no-env-file",
        action="store_true",
        help="Do not auto-load .env from the current working directory.",
    )
    parser.add_argument(
        "--player",
        default=None,
        help="MPRIS player name or service prefix (default: spotify).",
    )
    parser.add_argument(
        "--check-config",
        action="store_true",
        help="Validate configuration and exit without connecting to D-Bus.",
    )
    parser.add_argument(
        "-d",
        "--debug",
        action="store_true",
        help="Enable verbose debug logging.",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def configure_logging(*, debug: bool) -> None:
    """Configure root logging formatting and verbosity."""
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )


def run_watcher(config: Config) -> None:
    """Run the MPRIS watcher until interrupted or terminated."""
    _, _, glib = load_dbus_glib()

    with MattermostClient(config) as client:
        watcher = SpotifyMprisWatcher(config=config, client=client)
        loop = glib.MainLoop()
        watcher.main_loop = loop

        def _handle_shutdown_signal() -> bool:
            logger.info("Shutting down...")
            watcher.stop()
            return False

        if hasattr(glib, "unix_signal_add"):
            glib.unix_signal_add(glib.PRIORITY_DEFAULT, signal.SIGINT, _handle_shutdown_signal)
            glib.unix_signal_add(glib.PRIORITY_DEFAULT, signal.SIGTERM, _handle_shutdown_signal)

        try:
            watcher.start()
            loop.run()
        except KeyboardInterrupt:
            logger.info("Shutting down...")
        finally:
            watcher.stop()
            if config.clear_on_exit:
                try:
                    client.clear_status()
                except requests.RequestException as err:
                    logger.debug("Ignoring status cleanup failure during shutdown: %s", err)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    env_file = args.env_file
    if env_file is None and not args.no_env_file:
        env_file = _discover_default_env_file()

    try:
        config = Config.from_env(
            env_file=env_file,
            debug_override=True if args.debug else None,
            player_override=args.player,
        )
    except ConfigError as err:
        print(f"Configuration error: {err}", file=sys.stderr)
        return 1

    if args.check_config:
        print(
            f"Configuration valid: url={config.mm_url} "
            f"player={config.mpris_service_prefix} "
            f"emoji={config.status_emoji} (fallback={config.fallback_emoji})"
        )
        return 0

    configure_logging(debug=config.debug)
    logger.debug(
        "Starting mattertune %s against %s (player=%s)",
        __version__,
        config.mm_url,
        config.mpris_service_prefix,
    )

    try:
        run_watcher(config)
    except DependencyError as err:
        logger.error("%s", err)
        return 1

    return 0
