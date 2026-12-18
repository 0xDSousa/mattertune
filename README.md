<p align="center">
  <img src="assets/banner.svg" alt="Mattertune — Live Spotify &amp; MPRIS now-playing status for Mattermost on Linux" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/0xDSousa/mattertune/actions/workflows/ci.yml"><img src="https://github.com/0xDSousa/mattertune/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/platform-Linux%20(MPRIS%20D--Bus)-FCC624?style=flat-square&logo=linux&logoColor=black" alt="Linux MPRIS D-Bus" />
  <img src="https://img.shields.io/badge/license-MIT-1DB954?style=flat-square" alt="MIT License" />
  <img src="https://img.shields.io/badge/code%20style-ruff-D7FF64?style=flat-square&logo=ruff&logoColor=black" alt="Ruff" />
</p>

<p align="center">
  <a href="#features">Features</a> &bull;
  <a href="#how-it-works">How It Works</a> &bull;
  <a href="#quick-start">Quick Start</a> &bull;
  <a href="#configuration">Configuration</a> &bull;
  <a href="#systemd-user-service">Systemd</a> &bull;
  <a href="#troubleshooting">Troubleshooting</a> &bull;
  <a href="#development">Development</a>
</p>

---

**Mattertune** listens to your Linux desktop session D-Bus and keeps your Mattermost custom status effortlessly in sync with whatever is playing in Spotify (or any MPRIS-compatible media player).

## Features

- **Signal-driven, zero polling** — reacts immediately to MPRIS `PropertiesChanged` and `NameOwnerChanged` signals over session D-Bus instead of spawning `playerctl` in a loop.
- **Built for real-world Spotify quirks** — debounces bursty metadata changes, confirms transient startup service switches before clearing status, and reconciles periodically while playing.
- **Smart emoji fallback** — tries your preferred workspace emoji (e.g. `spotify`) and automatically falls back to a built-in emoji (`musical_note`) if Mattermost rejects it.
- **Fully configurable** — customize your Mattermost URL, MPRIS player (`spotify`, `vlc`, `ncspot`, etc.), status format template, album visibility, max length, timeouts, and exit cleanup behavior.
- **Desktop & `systemd --user` ready** — zero-dependency `.env` loading, `--check-config` validation, and clean `SIGINT`/`SIGTERM` shutdown that clears your status when you log out or stop the service.

## How It Works

```mermaid
flowchart LR
    A["Spotify / MPRIS Player"] -- "D-Bus Signals" --> B["Mattertune Watcher"]
    B -- "Debounce &amp; Format" --> C["MattermostClient"]
    C -- "PUT / DELETE status/custom" --> D["Mattermost Server"]
```

## Requirements

- Linux desktop with session D-Bus and MPRIS (tested on Ubuntu)
- Spotify desktop app (or another MPRIS-capable player) — **avoid the Spotify Snap package**; use the official `.deb` (`spotify-client`) or Flatpak (`com.spotify.Client`) instead (see [Troubleshooting](#troubleshooting))
- Python 3.10+
- A Mattermost personal access token and your Mattermost user ID

Install the system D-Bus and GLib bindings on Ubuntu/Debian:

```bash
sudo apt update
sudo apt install python3-requests python3-dbus python3-gi
```

## Quick Start

1. **Clone and configure:**

   ```bash
   git clone https://github.com/0xDSousa/mattertune.git
   cd mattertune
   cp .env.example .env
   chmod 600 .env
   ```

   Edit `.env` with your Mattermost server URL, token, and user ID:

   ```dotenv
   MM_URL=https://mattermost.example.com
   MM_TOKEN=your_personal_access_token_here
   MM_USER_ID=your_mattermost_user_id_here
   MM_STATUS_EMOJI=musical_note
   MM_FALLBACK_EMOJI=musical_note
   ```

2. **Validate your configuration:**

   ```bash
   ./scripts/mattertune.sh --check-config
   ```

3. **Start syncing:**

   ```bash
   ./scripts/mattertune.sh
   ```

   Useful CLI flags:

   ```bash
   ./scripts/mattertune.sh --debug                         # verbose D-Bus & sync logs
   ./scripts/mattertune.sh --player vlc                    # watch another MPRIS player
   ./scripts/mattertune.sh --env-file ~/.config/mattertune/env
   ```

### Optional: Install as a CLI Command

Install `mattertune` into `~/.local/bin` while reusing your system `python3-dbus` and `python3-gi` packages:

```bash
pip install --user --no-build-isolation --no-deps -e .
mattertune --version
```

Or add a shell alias to `~/.bashrc` / `~/.zshrc`:

```bash
alias mattertune='/path/to/mattertune/scripts/mattertune.sh'
```

## Configuration

All settings can be configured via environment variables or a `.env` file (shell environment variables always take precedence over `.env`).

| Variable | Required | Default | Description |
| --- | :---: | --- | --- |
| `MM_URL` | **Yes** | — | Mattermost server base URL (e.g. `https://mattermost.example.com`) |
| `MM_TOKEN` | **Yes** | — | Mattermost personal access token |
| `MM_USER_ID` | **Yes** | — | Mattermost user ID |
| `MM_STATUS_EMOJI` | No | `musical_note` | Preferred custom status emoji name |
| `MM_FALLBACK_EMOJI` | No | `musical_note` | Fallback emoji if Mattermost rejects `MM_STATUS_EMOJI` |
| `MATTERTUNE_PLAYER` | No | `spotify` | MPRIS player name (e.g. `spotify`, `vlc`, `ncspot`) or full `org.mpris.MediaPlayer2.*` bus name |
| `MATTERTUNE_INCLUDE_ALBUM` | No | `true` | Include `[Album]` in the default status format |
| `MATTERTUNE_STATUS_FORMAT` | No | *(auto)* | Custom format template using `{artist}`, `{title}`, and `{album}` placeholders |
| `MATTERTUNE_MAX_STATUS_LENGTH` | No | `100` | Maximum status text length before truncating with `...` |
| `MATTERTUNE_CLEAR_ON_EXIT` | No | `true` | Clear custom status when Mattertune exits |
| `MATTERTUNE_DEBOUNCE_SECONDS` | No | `0.25` | Delay to coalesce rapid D-Bus signal bursts |
| `MATTERTUNE_RECONCILE_SECONDS` | No | `2.0` | Periodic reconciliation interval while the player is active |
| `MATTERTUNE_DISAPPEAR_SECONDS` | No | `1.5` | Confirmation delay before clearing status after player disappears |
| `MATTERTUNE_REQUEST_TIMEOUT` | No | `10.0` | HTTP timeout (seconds) for Mattermost API calls |
| `MATTERTUNE_DEBUG` | No | `false` | Enable verbose debug logging (`1`, `true`, `yes`, `on`) |

> **Upgrading from `spotimost-matterfy`?** Legacy `.spotimost.env`, `SPOTIMOST_RECONCILE_SECONDS`, and `SPOTIMOST_DEBUG` remain supported as fallbacks, though `MM_URL` must now be explicitly set.

## Systemd User Service

Run Mattertune automatically in the background with your graphical desktop session:

1. Install the CLI command (above), or edit `ExecStart` in [contrib/systemd/mattertune.service](contrib/systemd/mattertune.service) to point to `/path/to/mattertune/scripts/mattertune.sh`.
2. Create a private env file:

   ```bash
   mkdir -p ~/.config/mattertune
   cp .env.example ~/.config/mattertune/env
   chmod 600 ~/.config/mattertune/env
   ```

3. Enable and start the user service:

   ```bash
   mkdir -p ~/.config/systemd/user
   cp contrib/systemd/mattertune.service ~/.config/systemd/user/
   systemctl --user daemon-reload
   systemctl --user enable --now mattertune.service
   ```

4. Follow logs anytime with:

   ```bash
   journalctl --user -u mattertune.service -f
   ```

## Project Layout

```text
.
├── assets/
│   ├── banner.svg                      # README hero banner
│   └── logo.svg                        # Square Mattertune emblem
├── contrib/systemd/
│   └── mattertune.service              # User systemd unit template
├── scripts/
│   └── mattertune.sh                   # On-demand launcher script
├── src/mattertune/
│   ├── cli.py                          # CLI parser, logging, and signal handling
│   ├── config.py                       # Environment & .env configuration loader
│   ├── formatting.py                   # Track formatting and D-Bus conversion
│   ├── mattermost.py                   # Mattermost v4 custom status REST client
│   └── watcher.py                      # MPRIS D-Bus signal watcher
├── tests/                              # Unit test suite (pytest)
├── .env.example                        # Example configuration template
└── pyproject.toml                      # Packaging, pytest, and ruff configuration
```

## Troubleshooting

<details>
<summary><strong>Avoid the Spotify Snap package (MPRIS signals blocked by AppArmor)</strong></summary>

The Spotify Snap runs under strict AppArmor confinement whose `mpris` profile restricts outgoing `PropertiesChanged` signals to `peer=(name=org.freedesktop.DBus, ...)`. On systems running `dbus-broker`, those signals are silently dropped (`apparmor="DENIED" ... interface="org.freedesktop.DBus.Properties" method="PropertiesChanged" mask="send"`), which breaks signal-driven MPRIS listeners like Mattertune and GNOME Shell's media controls.

You can check if you are hitting this with:

```bash
journalctl --since "5 minutes ago" --no-pager | grep -iE 'apparmor.*mpris|mpris.*DENIED'
```

**Recommended fix:** Replace the Snap with Spotify's official `.deb` package (`spotify-client`) or the Flatpak (`com.spotify.Client`):

```bash
sudo snap remove spotify
# Then install via Spotify's official APT repo (https://www.spotify.com/download/linux/):
sudo apt update && sudo apt install -y spotify-client
# Or via Flatpak:
flatpak install flathub com.spotify.Client
```

</details>

<details>
<summary><strong>Player is not detected on session D-Bus</strong></summary>

List active MPRIS players on your session bus:

```bash
busctl --user list | grep org.mpris.MediaPlayer2
```

If Spotify does not appear, open it and start playing a track. If your player uses a different bus name (for example `org.mpris.MediaPlayer2.ncspot`), set `MATTERTUNE_PLAYER=ncspot` or pass `--player ncspot`.

</details>

<details>
<summary><strong>Inspect live MPRIS metadata and signals</strong></summary>

```bash
busctl --user --no-pager get-property org.mpris.MediaPlayer2.spotify /org/mpris/MediaPlayer2 org.mpris.MediaPlayer2.Player Metadata
busctl --user --no-pager get-property org.mpris.MediaPlayer2.spotify /org/mpris/MediaPlayer2 org.mpris.MediaPlayer2.Player PlaybackStatus
dbus-monitor --session "type='signal',interface='org.freedesktop.DBus.Properties'"
```

</details>

<details>
<summary><strong>Dependency import errors (<code>dbus</code> / <code>gi</code>)</strong></summary>

```bash
sudo apt update
sudo apt install --reinstall python3-requests python3-dbus python3-gi
```

</details>

<details>
<summary><strong>Status is not updating in Mattermost</strong></summary>

1. Run `./scripts/mattertune.sh --check-config` to verify your configuration.
2. Run with `--debug` to inspect D-Bus signals and Mattermost API responses.
3. Confirm `MM_URL`, `MM_TOKEN`, and `MM_USER_ID` are correct and that personal access tokens are enabled on your Mattermost server.
4. Ensure Mattertune is launched inside your desktop user session (where `DBUS_SESSION_BUS_ADDRESS` is set).

</details>

## Development

Run the test suite and Ruff checks:

```bash
pytest -v
ruff check .
ruff format --check .
```

## License

Licensed under the [MIT License](LICENSE).
