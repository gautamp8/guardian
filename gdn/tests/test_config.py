"""Offline cases for gdn.config: which profile a command runs as, what the environment
overrides, and what is written to disk.

  resolution     --profile, then GUARDIAN_PROFILE, then the current profile, then "default"
  environment    GUARDIAN_URL and GUARDIAN_USERNAME override the stored profile; a
                 GUARDIAN_TOKEN is an identity, never topped up from the stored session
  storage        the URL loses its trailing slash, credentials.json is owner-only, logout
                 forgets one profile and leaves the others, a corrupt file reads as empty
  sessions       expiry is read from the token itself, in seconds or Guardian's milliseconds

Run: python3 gdn/tests/test_config.py, or pytest gdn/tests
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _support import ROOT, expiring_in, isolated, jwt, read_json  # noqa: E402

from gdn import config  # noqa: E402
from gdn.config import Profile  # noqa: E402


def _store(name: str, url: str, username: str = "", token: str = "", refresh: str = "", current: bool = True):
    config.save_profile(Profile(name, url, username), make_current=current)
    if token or refresh:
        config.save_token(name, token, refresh)


def test_nothing_configured_resolves_to_the_managed_guardian_service():
    """With no config and no environment, the profile is "default", has no token, and points at MGS."""
    with isolated():
        p = config.load_profile()
        assert (p.name, p.url, p.username, p.token, p.refresh_token) == (
            "default", "https://guardianservice.app", "", "", ""), p.__dict__
        assert p.url_source == "default"


def test_url_source_says_where_the_url_came_from():
    """The environment beats the profile, and the profile beats the MGS default."""
    with isolated():
        _store("a", "https://a.example")
        assert (config.load_profile().url, config.load_profile().url_source) == ("https://a.example", "profile")
    with isolated({"GUARDIAN_URL": "https://env.example"}):
        _store("a", "https://a.example")
        assert (config.load_profile().url, config.load_profile().url_source) == ("https://env.example", "env")


def test_saved_profile_round_trips_and_becomes_current():
    """A saved profile is current, keeps its URL without a trailing slash, and finds its tokens."""
    with isolated():
        _store("mgs", "https://guardianservice.app/", "someone@example.com", "access", "refresh")
        stored = read_json(config.CONFIG_PATH)
        assert stored["current"] == "mgs", stored
        assert stored["profiles"]["mgs"] == {"url": "https://guardianservice.app",
                                             "username": "someone@example.com"}, stored
        p = config.load_profile()
        assert (p.name, p.token, p.refresh_token) == ("mgs", "access", "refresh"), p.__dict__


def test_saving_without_make_current_keeps_the_current_profile():
    with isolated():
        _store("a", "https://a.example")
        _store("b", "https://b.example", current=False)
        assert read_json(config.CONFIG_PATH)["current"] == "a"


def test_profile_choice_order():
    """An explicit name beats GUARDIAN_PROFILE, which beats the current profile."""
    with isolated():
        _store("a", "https://a.example")
        _store("b", "https://b.example")
        assert config.load_profile().name == "b"
        os.environ["GUARDIAN_PROFILE"] = "a"
        assert config.load_profile().name == "a"
        assert config.load_profile("b").name == "b"
        assert config.load_profile("b").url == "https://b.example"


def test_unknown_profile_name_gets_the_default_url_not_another_profiles():
    """Naming a profile that was never configured gives the MGS default, never another profile's URL or token."""
    with isolated():
        _store("a", "https://a.example", token="t")
        p = config.load_profile("nope")
        assert (p.name, p.url, p.token, p.url_source) == ("nope", "https://guardianservice.app", "", "default")


def test_environment_overrides_url_and_username():
    with isolated({"GUARDIAN_URL": "https://other.example", "GUARDIAN_USERNAME": "ci-user"}):
        _store("a", "https://a.example", "stored-user", "t")
        p = config.load_profile()
        assert (p.url, p.username, p.token) == ("https://other.example", "ci-user", "t"), p.__dict__


def test_environment_token_is_an_identity():
    """GUARDIAN_TOKEN replaces the stored session, and the stored refresh token is not used."""
    with isolated({"GUARDIAN_TOKEN": "from-env"}):
        _store("a", "https://a.example", "u", "stored-access", "stored-refresh")
        p = config.load_profile()
        assert (p.token, p.refresh_token) == ("from-env", ""), p.__dict__
        os.environ["GUARDIAN_REFRESH_TOKEN"] = "env-refresh"
        assert config.load_profile().refresh_token == "env-refresh"


def test_environment_refresh_token_overrides_the_stored_one():
    with isolated({"GUARDIAN_REFRESH_TOKEN": "env-refresh"}):
        _store("a", "https://a.example", "u", "stored-access", "stored-refresh")
        p = config.load_profile()
        assert (p.token, p.refresh_token) == ("stored-access", "env-refresh"), p.__dict__


def test_default_url_comes_from_the_environment_only_when_nothing_else_names_one():
    with isolated():
        config.DEFAULT_URL = "https://fallback.example"
        assert config.load_profile().url == "https://fallback.example"
        _store("a", "https://a.example")
        assert config.load_profile().url == "https://a.example"


def test_config_dir_follows_guardian_config_dir():
    """GUARDIAN_CONFIG_DIR moves both files; it is read when gdn starts."""
    with isolated() as tmp:
        env = dict(os.environ, GUARDIAN_CONFIG_DIR=os.path.join(tmp, "elsewhere"), PYTHONPATH=ROOT)
        out = subprocess.run(
            [sys.executable, "-c", "from gdn import config; print(config.CONFIG_PATH); print(config.CREDENTIALS_PATH)"],
            env=env, capture_output=True, text=True, check=True,
        ).stdout.split()
        assert out == [os.path.join(tmp, "elsewhere", "config.json"),
                       os.path.join(tmp, "elsewhere", "credentials.json")], out


def test_credentials_file_is_owner_only():
    if os.name != "posix":
        raise unittest.SkipTest("file modes are POSIX-only")
    with isolated():
        config.save_token("a", "t", "r")
        mode = stat.S_IMODE(os.stat(config.CREDENTIALS_PATH).st_mode)
        assert mode == 0o600, oct(mode)


def test_saving_a_new_access_token_keeps_the_refresh_token():
    with isolated():
        config.save_token("a", "t1", "r1")
        config.save_token("a", "t2")
        assert read_json(config.CREDENTIALS_PATH)["a"] == {"token": "t2", "refreshToken": "r1"}


def test_clear_token_forgets_only_that_profile():
    with isolated():
        _store("a", "https://a.example", token="ta", refresh="ra")
        _store("b", "https://b.example", token="tb", refresh="rb")
        config.clear_token("a")
        creds = read_json(config.CREDENTIALS_PATH)
        assert "a" not in creds and creds["b"]["token"] == "tb", creds
        assert set(read_json(config.CONFIG_PATH)["profiles"]) == {"a", "b"}, "logout keeps the profile"


def test_use_profile_switches_and_rejects_an_unknown_name():
    with isolated():
        _store("a", "https://a.example")
        _store("b", "https://b.example")
        assert config.use_profile("a") == {"current": "a", "url": "https://a.example", "username": ""}
        assert read_json(config.CONFIG_PATH)["current"] == "a"
        try:
            config.use_profile("c")
        except KeyError as exc:
            assert exc.args[0] == "a, b", exc.args
        else:
            raise AssertionError("an unknown profile must be refused")


def test_corrupt_files_read_as_empty():
    with isolated():
        with open(config.CONFIG_PATH, "w") as fh:
            fh.write("{not json")
        assert config.load_profile().name == "default"
        assert config.list_profiles()["profiles"] == {}


def test_token_expiry_reads_seconds_milliseconds_and_iso():
    now = time.time()
    assert abs(config.token_expiry(jwt({"exp": int(now) + 60})) - (now + 60)) < 2
    assert abs(config.token_expiry(jwt({"expireAt": int((now + 60) * 1000)})) - (now + 60)) < 2
    assert config.token_expiry(jwt({"expiresAt": "2030-01-01T00:00:00Z"})) == 1893456000.0
    assert config.token_expiry("not-a-jwt") is None
    assert config.token_expiry(jwt({"sub": "no expiry"})) is None
    assert config.token_expiry("a.%%%.c") is None


def test_session_states():
    """valid, refreshable, expired, unknown and none, without asking a server."""
    live, dead = expiring_in(600, millis=True), expiring_in(-600)
    long_lived = expiring_in(86400 * 30)
    assert config.session_state({})["session"] == "none"
    assert config.session_state({"token": live})["session"] == "valid"
    assert config.session_state({"token": dead, "refreshToken": long_lived})["session"] == "refreshable"
    assert config.session_state({"token": dead, "refreshToken": dead})["session"] == "expired"
    assert config.session_state({"token": dead})["session"] == "expired"
    unknown = config.session_state({"token": "opaque"})
    assert unknown["session"] == "unknown" and unknown["authenticated"] is None, unknown
    state = config.session_state({"token": live, "refreshToken": long_lived})
    assert state["authenticated"] is True and state["tokenExpiresAt"].endswith("Z"), state


def test_list_profiles_reports_each_session():
    with isolated():
        secrets = [expiring_in(600), expiring_in(3600), expiring_in(-600), expiring_in(-60)]
        _store("a", "https://a.example", token=secrets[0], refresh=secrets[1])
        _store("b", "https://b.example", token=secrets[2], refresh=secrets[3])
        _store("c", "https://c.example")
        listing = config.list_profiles()
        assert listing["current"] == "c"
        assert {n: p["session"] for n, p in listing["profiles"].items()} == {
            "a": "valid", "b": "expired", "c": "none"}, listing
        assert listing["config_path"] == config.CONFIG_PATH
        assert not any(t in json.dumps(listing) for t in secrets), "no token is listed"


if __name__ == "__main__":
    from _runner import run

    raise SystemExit(run(globals()))
