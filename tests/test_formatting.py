"""Tests for track formatting and D-Bus value conversion."""

from mattertune.formatting import format_track, to_plain


def test_format_track_full_metadata() -> None:
    metadata = {
        "xesam:artist": ["Daft Punk"],
        "xesam:title": "Harder, Better, Faster, Stronger",
        "xesam:album": "Discovery",
    }
    assert format_track(metadata) == "Daft Punk - Harder, Better, Faster, Stronger [Discovery]"


def test_format_track_without_album_option() -> None:
    metadata = {
        "xesam:artist": ["Daft Punk"],
        "xesam:title": "Instant Crush",
        "xesam:album": "Random Access Memories",
    }
    assert format_track(metadata, include_album=False) == "Daft Punk - Instant Crush"


def test_format_track_custom_template() -> None:
    metadata = {
        "xesam:artist": ["Boards of Canada"],
        "xesam:title": "Roygbiv",
        "xesam:album": "Music Has the Right to Children",
    }
    assert (
        format_track(metadata, status_format="Listening to {title} by {artist}")
        == "Listening to Roygbiv by Boards of Canada"
    )


def test_format_track_without_album_or_artist() -> None:
    assert (
        format_track({"xesam:artist": ["Boards of Canada"], "xesam:title": "Roygbiv"})
        == "Boards of Canada - Roygbiv"
    )
    assert (
        format_track({"xesam:title": "Untitled Track", "xesam:album": "Demos"})
        == "Untitled Track [Demos]"
    )
    assert format_track({"xesam:title": "Solo Track"}) == "Solo Track"


def test_format_track_missing_title_returns_none() -> None:
    assert format_track({}) is None
    assert format_track({"xesam:artist": ["Artist"], "xesam:title": "   "}) is None


def test_format_track_truncates_long_status() -> None:
    metadata = {
        "xesam:artist": ["An Unusually Long Artist Collective Name"],
        "xesam:title": "An Exceptionally Verbose Song Title That Goes On And On",
        "xesam:album": "Deluxe Anniversary Remastered Edition",
    }
    result = format_track(metadata, max_length=100)
    assert result is not None
    assert len(result) <= 100
    assert result.endswith("...")


def test_to_plain_nested_structures() -> None:
    raw = {"a": [1, ("x", {"y": True})]}
    assert to_plain(raw) == {"a": [1, ("x", {"y": True})]}
