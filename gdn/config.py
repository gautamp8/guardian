"""Credential and profile store for the Guardian CLI.

Follows the shape `az` and `gcloud` use: named profiles in a config file, one
of them current, tokens cached beside it and never printed. Everything lives
under `~/.guardian/` with owner-only permissions.

    ~/.guardian/config.json       profiles, current profile
    ~/.guardian/credentials.json  access tokens, mode 0600

Environment variables override the stored profile, so a CI job or an agent
sandbox can run without touching the file:

    GUARDIAN_URL, GUARDIAN_USERNAME, GUARDIAN_PASSWORD, GUARDIAN_TOKEN
"""

from __future__ import annotations

import base64
import datetime
import json
import os
import stat
import time
from typing import Any, Dict, Optional

CONFIG_DIR = os.path.expanduser(os.environ.get("GUARDIAN_CONFIG_DIR", "~/.guardian"))
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
CREDENTIALS_PATH = os.path.join(CONFIG_DIR, "credentials.json")

# With no URL from --url, GUARDIAN_URL or the chosen profile, gdn talks to the
# Managed Guardian Service, where most people meet Guardian first. A profile
# carries its own URL once `gdn login` has run, so a self-hosted instance is one
# `--url` away and stays chosen afterwards. GUARDIAN_DEFAULT_URL replaces the
# fallback, for a team whose own instance should be the default.
MGS_URL = "https://guardianservice.app"
DEFAULT_URL = os.environ.get("GUARDIAN_DEFAULT_URL") or MGS_URL


def _ensure_dir() -> None:
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)


def _read(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh) or {}
    except (json.JSONDecodeError, OSError):
        return {}


def _write(path: str, data: Dict[str, Any], private: bool = False) -> None:
    _ensure_dir()
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)
        fh.write("\n")
    if private:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)


class Profile:
    """One Guardian instance and the account used against it.

    Two tokens are held. The access token is short-lived and is what every
    request carries. The refresh token is long-lived and is exchanged for a new
    access token when one expires, so a session survives without the password
    being stored or asked for again.
    """

    def __init__(
        self,
        name: str,
        url: str,
        username: str = "",
        token: str = "",
        refresh_token: str = "",
        url_source: str = "",
    ):
        self.name = name
        self.url = url.rstrip("/")
        # Where the URL came from: "env", "profile" or "default". `gdn login`
        # says so when it falls back to the default, so nobody sends a password
        # to the Managed Guardian Service without knowing.
        self.url_source = url_source
        self.username = username
        self.token = token
        self.refresh_token = refresh_token

    def to_dict(self) -> Dict[str, str]:
        return {"url": self.url, "username": self.username}

    def __repr__(self) -> str:  # pragma: no cover
        return f"Profile({self.name}, {self.url}, {self.username})"


def load_profile(name: Optional[str] = None) -> Profile:
    """Resolve a profile from the environment, then the config file.

    Environment wins so an agent can be handed a scoped token without any
    state on disk.
    """
    config = _read(CONFIG_PATH)
    creds = _read(CREDENTIALS_PATH)
    chosen = name or os.environ.get("GUARDIAN_PROFILE") or config.get("current") or "default"
    stored = (config.get("profiles") or {}).get(chosen) or {}

    entry = creds.get(chosen) or {}
    url = os.environ.get("GUARDIAN_URL") or stored.get("url") or DEFAULT_URL
    url_source = "env" if os.environ.get("GUARDIAN_URL") else "profile" if stored.get("url") else "default"
    username = os.environ.get("GUARDIAN_USERNAME") or stored.get("username") or ""

    # A token in the environment is an identity, not a hint. Falling back to
    # the stored refresh token when it is rejected would quietly run the
    # command as whoever logged in last, which is the wrong account and, for a
    # deliberately scoped token, the wrong permissions.
    env_token = os.environ.get("GUARDIAN_TOKEN")
    if env_token:
        return Profile(chosen, url, username, env_token, os.environ.get("GUARDIAN_REFRESH_TOKEN", ""), url_source)

    token = entry.get("token") or ""
    refresh = os.environ.get("GUARDIAN_REFRESH_TOKEN") or entry.get("refreshToken") or ""
    return Profile(chosen, url, username, token, refresh, url_source)


def save_profile(profile: Profile, make_current: bool = True) -> None:
    config = _read(CONFIG_PATH)
    config.setdefault("profiles", {})[profile.name] = profile.to_dict()
    if make_current or not config.get("current"):
        config["current"] = profile.name
    _write(CONFIG_PATH, config)


def save_token(profile_name: str, token: str, refresh_token: str = "") -> None:
    """Persist the session. The password is never written to disk."""
    creds = _read(CREDENTIALS_PATH)
    entry = creds.get(profile_name) or {}
    entry["token"] = token
    if refresh_token:
        entry["refreshToken"] = refresh_token
    creds[profile_name] = entry
    _write(CREDENTIALS_PATH, creds, private=True)


def clear_token(profile_name: str) -> None:
    creds = _read(CREDENTIALS_PATH)
    if profile_name in creds:
        del creds[profile_name]
        _write(CREDENTIALS_PATH, creds, private=True)


def use_profile(name: str) -> Dict[str, Any]:
    """Make a configured profile the current one.

    Logging in switches instances as a side effect. Without a way to switch
    back, the next command runs against whichever instance was authenticated
    last, and the identifiers from the previous one all come back as
    "Policy does not exist".
    """
    config = _read(CONFIG_PATH)
    profiles = config.get("profiles") or {}
    if name not in profiles:
        known = ", ".join(sorted(profiles)) or "none"
        raise KeyError(known)
    config["current"] = name
    _write(CONFIG_PATH, config)
    return {"current": name, **profiles[name]}


def token_expiry(token: str) -> Optional[float]:
    """Expiry of a JWT as epoch seconds, read locally; None when it cannot be read.

    The signature is not checked -- this answers "is it worth sending", not "is it
    genuine". Guardian's tokens carry `expireAt` in milliseconds rather than the
    standard `exp` in seconds; both are accepted, and an ISO string too.
    """
    parts = (token or "").split(".")
    if len(parts) != 3:
        return None
    try:
        pad = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(pad.encode()).decode())
    except (ValueError, UnicodeDecodeError):
        return None
    for key in ("exp", "expireAt", "expiresAt", "expiresOn"):
        value = claims.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return value / 1000.0 if value > 1e11 else float(value)
        if isinstance(value, str):
            try:
                return datetime.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
            except ValueError:
                continue
    return None


def session_state(entry: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
    """What a stored session is good for, without asking the server.

    `valid`        the access token is unexpired
    `refreshable`  it has expired, but the refresh token has not; the next call renews it
    `expired`      both have expired (or nothing usable is stored): `gdn login`
    `unknown`      a token is stored but is not a JWT; only the server can say
    `none`         no token stored

    A token that is present but long expired used to be reported as
    `authenticated: true`, and the first command then failed with "not
    authenticated" -- the profile listing said one thing and the instance another.
    """
    now = time.time() if now is None else now
    token = entry.get("token") or ""
    refresh = entry.get("refreshToken") or ""
    if not token and not refresh:
        return {"session": "none", "authenticated": False}
    t_exp, r_exp = token_expiry(token), token_expiry(refresh)
    out: Dict[str, Any] = {}
    if t_exp is not None:
        out["tokenExpiresAt"] = _iso(t_exp)
    if r_exp is not None:
        out["refreshExpiresAt"] = _iso(r_exp)
    if token and t_exp is None and r_exp is None:
        # not a readable JWT: an unknown expiry is neither a pass nor a fail
        out.update(session="unknown", authenticated=None)
        return out
    if token and t_exp is not None and t_exp > now:
        state = "valid"
    elif refresh and (r_exp is None or r_exp > now):
        state = "refreshable"
    else:
        state = "expired"
    out["session"] = state
    out["authenticated"] = state in ("valid", "refreshable")
    return out


def _iso(epoch: float) -> str:
    return datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def list_profiles(now: Optional[float] = None) -> Dict[str, Any]:
    config = _read(CONFIG_PATH)
    creds = _read(CREDENTIALS_PATH)
    return {
        "current": config.get("current", ""),
        "profiles": {
            name: {**spec, **session_state(creds.get(name) or {}, now)}
            for name, spec in (config.get("profiles") or {}).items()
        },
        "config_path": CONFIG_PATH,
    }
