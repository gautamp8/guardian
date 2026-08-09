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

import json
import os
import stat
from typing import Any, Dict, Optional

CONFIG_DIR = os.path.expanduser(os.environ.get("GUARDIAN_CONFIG_DIR", "~/.guardian"))
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
CREDENTIALS_PATH = os.path.join(CONFIG_DIR, "credentials.json")

# No instance is baked in. A profile carries its own URL once `gdn login --url`
# has been run; before that there is nothing sensible to guess, and guessing
# wrong sends credentials to the wrong host.
DEFAULT_URL = os.environ.get("GUARDIAN_DEFAULT_URL", "")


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
    ):
        self.name = name
        self.url = url.rstrip("/")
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
    username = os.environ.get("GUARDIAN_USERNAME") or stored.get("username") or ""

    # A token in the environment is an identity, not a hint. Falling back to
    # the stored refresh token when it is rejected would quietly run the
    # command as whoever logged in last, which is the wrong account and, for a
    # deliberately scoped token, the wrong permissions.
    env_token = os.environ.get("GUARDIAN_TOKEN")
    if env_token:
        return Profile(chosen, url, username, env_token, os.environ.get("GUARDIAN_REFRESH_TOKEN", ""))

    token = entry.get("token") or ""
    refresh = os.environ.get("GUARDIAN_REFRESH_TOKEN") or entry.get("refreshToken") or ""
    return Profile(chosen, url, username, token, refresh)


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


def list_profiles() -> Dict[str, Any]:
    config = _read(CONFIG_PATH)
    creds = _read(CREDENTIALS_PATH)
    return {
        "current": config.get("current", ""),
        "profiles": {
            name: {**spec, "authenticated": bool((creds.get(name) or {}).get("token"))}
            for name, spec in (config.get("profiles") or {}).items()
        },
        "config_path": CONFIG_PATH,
    }
