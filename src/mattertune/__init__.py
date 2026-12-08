"""Mattertune: sync your Mattermost custom status with Spotify on Linux."""

from mattertune.config import Config, ConfigError
from mattertune.mattermost import MattermostClient

__version__ = "0.2.0"

__all__ = [
    "Config",
    "ConfigError",
    "MattermostClient",
    "__version__",
]
