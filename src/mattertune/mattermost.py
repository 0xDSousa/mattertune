"""HTTP client for updating and clearing Mattermost custom status."""

from __future__ import annotations

from types import TracebackType

import requests

from mattertune.config import Config


def is_invalid_emoji_response(response: requests.Response) -> bool:
    """Return True when Mattermost rejected the requested emoji name."""
    if response.status_code != 400:
        return False

    try:
        payload = response.json()
        message = str(payload.get("message", "")).lower()
        details = str(payload.get("detailed_error", "")).lower()
    except ValueError:
        return False

    return "emoji" in message or "emoji" in details


class MattermostClient:
    """Manage Mattermost custom status updates over the v4 REST API."""

    def __init__(
        self,
        config: Config,
        session: requests.Session | None = None,
    ) -> None:
        self._config = config
        self._owns_session = session is None
        self._session = session if session is not None else requests.Session()
        self._headers = {
            "Authorization": f"Bearer {config.mm_token}",
            "Content-Type": "application/json",
        }

    def close(self) -> None:
        """Close the underlying HTTP session if owned by this client."""
        if self._owns_session:
            self._session.close()

    def __enter__(self) -> MattermostClient:
        return self

    def __exit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc_val: BaseException | None,
        _exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    def _put_status(self, emoji: str, text: str) -> requests.Response:
        return self._session.put(
            self._config.status_api_url,
            headers=self._headers,
            json={"emoji": emoji, "text": text},
            timeout=self._config.request_timeout,
        )

    def update_status(self, text: str) -> str:
        """Set custom status using preferred emoji, falling back if rejected.

        Returns the emoji name that succeeded.
        """
        primary_emoji = self._config.status_emoji
        fallback_emoji = self._config.fallback_emoji

        primary = self._put_status(primary_emoji, text)
        if primary.ok:
            return primary_emoji

        if primary_emoji != fallback_emoji and is_invalid_emoji_response(primary):
            fallback = self._put_status(fallback_emoji, text)
            fallback.raise_for_status()
            return fallback_emoji

        primary.raise_for_status()
        return primary_emoji

    def clear_status(self) -> None:
        """Delete the active Mattermost custom status."""
        response = self._session.delete(
            self._config.status_api_url,
            headers=self._headers,
            timeout=self._config.request_timeout,
        )
        response.raise_for_status()
