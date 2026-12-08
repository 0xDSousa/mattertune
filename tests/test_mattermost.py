"""Tests for the Mattermost custom status HTTP client."""

from typing import Any
from unittest.mock import MagicMock

import pytest
import requests

from mattertune.config import Config
from mattertune.mattermost import MattermostClient, is_invalid_emoji_response


def _make_response(status_code: int, payload: dict[str, Any] | None = None) -> requests.Response:
    response = requests.Response()
    response.status_code = status_code
    if payload is not None:
        import json

        response._content = json.dumps(payload).encode("utf-8")
        response.headers["Content-Type"] = "application/json"
    else:
        response._content = b""
    response.url = "https://chat.example.com/api/v4/users/u1/status/custom"
    return response


def _make_config() -> Config:
    return Config(
        mm_url="https://chat.example.com",
        mm_token="secret-token",
        mm_user_id="u1",
        status_emoji="spotify+",
        fallback_emoji="musical_note",
        request_timeout=7.5,
    )


def test_is_invalid_emoji_response() -> None:
    assert is_invalid_emoji_response(_make_response(400, {"message": "Invalid emoji name"}))
    assert is_invalid_emoji_response(_make_response(400, {"detailed_error": "emoji is not valid"}))
    assert not is_invalid_emoji_response(_make_response(400, {"message": "Other error"}))
    assert not is_invalid_emoji_response(_make_response(500, {"message": "Invalid emoji"}))


def test_update_status_uses_primary_emoji() -> None:
    session = MagicMock(spec=requests.Session)
    session.put.return_value = _make_response(200, {"emoji": "spotify+", "text": "Song"})

    client = MattermostClient(_make_config(), session=session)
    used = client.update_status("Artist - Song")

    assert used == "spotify+"
    session.put.assert_called_once_with(
        "https://chat.example.com/api/v4/users/u1/status/custom",
        headers={
            "Authorization": "Bearer secret-token",
            "Content-Type": "application/json",
        },
        json={"emoji": "spotify+", "text": "Artist - Song"},
        timeout=7.5,
    )


def test_update_status_falls_back_on_invalid_emoji() -> None:
    session = MagicMock(spec=requests.Session)
    session.put.side_effect = [
        _make_response(400, {"message": "Invalid emoji"}),
        _make_response(200, {"emoji": "musical_note", "text": "Song"}),
    ]

    client = MattermostClient(_make_config(), session=session)
    used = client.update_status("Artist - Song")

    assert used == "musical_note"
    assert session.put.call_count == 2
    assert session.put.call_args_list[1].kwargs["json"] == {
        "emoji": "musical_note",
        "text": "Artist - Song",
    }


def test_update_status_raises_on_non_emoji_http_error() -> None:
    session = MagicMock(spec=requests.Session)
    session.put.return_value = _make_response(401, {"message": "Unauthorized"})

    client = MattermostClient(_make_config(), session=session)
    with pytest.raises(requests.HTTPError):
        client.update_status("Artist - Song")


def test_clear_status_sends_delete() -> None:
    session = MagicMock(spec=requests.Session)
    session.delete.return_value = _make_response(200)

    client = MattermostClient(_make_config(), session=session)
    client.clear_status()

    session.delete.assert_called_once_with(
        "https://chat.example.com/api/v4/users/u1/status/custom",
        headers={
            "Authorization": "Bearer secret-token",
            "Content-Type": "application/json",
        },
        timeout=7.5,
    )
