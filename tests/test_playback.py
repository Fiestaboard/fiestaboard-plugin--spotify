"""Tests for playing and pausing on behalf of another plugin."""

import pytest
from plugins.spotify import NOT_CONNECTED_ERROR, SpotifyError

from .conftest import TEST_TOKEN, FakeResponse

PLAY, PAUSE = "/me/player/play", "/me/player/pause"


def state(plugin):
    return plugin.fetch_data().data["state"]


def test_pauses_what_is_playing(plugin, spotify_api):
    assert plugin.toggle_playback() is False
    url, sent = spotify_api.calls[-1]
    assert url.endswith(PAUSE) and sent["headers"]["Authorization"] == f"Bearer {TEST_TOKEN}"
    assert spotify_api.player["is_playing"] is False


def test_resumes_what_is_paused(plugin, spotify_api):
    spotify_api.player["is_playing"] = False
    assert plugin.toggle_playback() is True
    assert spotify_api.paths()[-1] == PLAY


def test_the_board_knows_at_once_even_if_spotify_lags(plugin, spotify_api):
    assert state(plugin) == "PLAYING"
    plugin.toggle_playback()
    spotify_api.player["is_playing"] = True  # still the old answer
    assert state(plugin) == "PAUSED"


def test_a_second_press_undoes_the_first_even_if_spotify_lags(plugin, spotify_api):
    plugin.fetch_data()
    assert plugin.toggle_playback() is False
    spotify_api.player["is_playing"] = True
    assert plugin.toggle_playback() is True
    assert spotify_api.paths()[-2:] == [PAUSE, PLAY]


def test_goes_by_what_spotify_says_now_not_by_old_data(plugin, spotify_api, clock):
    plugin.fetch_data()
    clock.advance(10)
    spotify_api.player["is_playing"] = False  # paused on the phone
    assert plugin.toggle_playback() is True


def test_nothing_playing_anywhere(plugin, spotify_api):
    spotify_api.player = None
    with pytest.raises(SpotifyError, match="start something in Spotify"):
        plugin.toggle_playback()


def test_a_sign_in_from_before_this_permission_says_to_reconnect(plugin, spotify_api):
    plugin.fetch_data()
    refused = FakeResponse({"error": {"status": 401, "message": "Permissions missing"}}, 401)
    spotify_api.fail(PAUSE, refused)
    with pytest.raises(SpotifyError, match="Reconnect.*Permissions missing"):
        plugin.toggle_playback()


def test_a_403_mentions_premium(plugin, spotify_api):
    spotify_api.fail(PAUSE, FakeResponse({"error": {"status": 403, "message": "Premium required"}}, 403))
    with pytest.raises(SpotifyError, match="Spotify Premium.*Premium required"):
        plugin.toggle_playback()


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500])
def test_a_failure_does_not_blank_the_board(plugin, spotify_api, clock, status):
    spotify_api.fail(PAUSE, FakeResponse(None, status))
    with pytest.raises(SpotifyError):
        plugin.toggle_playback()
    clock.advance(10)
    assert state(plugin) == "PLAYING"


def test_spotify_unreachable(plugin, spotify_api, timeout_error):
    spotify_api.fail(PAUSE, timeout_error)
    with pytest.raises(SpotifyError, match="Could not reach"):
        plugin.toggle_playback()


def test_a_rate_limit_is_respected(plugin, spotify_api):
    spotify_api.fail("/me/player", status=429, headers={"Retry-After": "30"})
    plugin.fetch_data()
    asked = len(spotify_api.calls)
    with pytest.raises(SpotifyError, match="rate limit"):
        plugin.toggle_playback()
    assert len(spotify_api.calls) == asked


def test_not_signed_in(plugin, spotify_api, token):
    token.value = None
    with pytest.raises(SpotifyError) as failure:
        plugin.toggle_playback()
    assert str(failure.value) == NOT_CONNECTED_ERROR and spotify_api.calls == []
