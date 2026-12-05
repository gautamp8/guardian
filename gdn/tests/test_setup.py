"""Offline cases for the Managed Guardian Service default and `gdn setup`.

  MGS default   `gdn login` with no --url, GUARDIAN_URL or profile URL logs in to
                https://guardianservice.app by email and says so on stderr; a
                profile's URL, GUARDIAN_URL and GUARDIAN_DEFAULT_URL each still win;
                in a terminal it asks for the email
  setup         with no terminal it asks nothing: a working session is kept, no
                credentials means the login is skipped with a hint, the skills go to
                the agent asked for, and Guardian's source is fetched only with --source

Run: python3 gdn/tests/test_setup.py, or pytest gdn/tests
"""
from __future__ import annotations

import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _support import FakeOpener, expiring_in, isolated, read_json, run_main  # noqa: E402
from test_cli import fake_http  # noqa: E402
from test_skills import bundle, workdir  # noqa: E402
from test_source import FakeGit, fake_git  # noqa: E402

from gdn import config  # noqa: E402

MGS = "https://guardianservice.app"
EMAIL_LOGIN = [
    (200, {"success": True, "login": {"username": "Registry", "role": "STANDARD_REGISTRY", "refreshToken": "r"}}, {}),
    (200, {"accessToken": "a"}, {}),
    (200, {"role": "STANDARD_REGISTRY", "did": "did:x"}, {}),
]


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_login_with_no_url_goes_to_mgs_by_email_and_says_so():
    with isolated({"GUARDIAN_PASSWORD": "pw"}), fake_http(list(EMAIL_LOGIN)) as opener:
        code, out, err = run_main(["login", "--username", "me@example.com"])
        assert code == 0, err
        assert opener.requests[0][1] == MGS + "/api/v1/accounts/loginByEmail"
        assert json.loads(opener.requests[0][3])["email"] == "me@example.com"
        assert "Managed Guardian Service" in err and "--url" in err, err
        assert json.loads(out)["url"] == MGS
        assert read_json(config.CONFIG_PATH)["profiles"]["default"]["url"] == MGS


def test_a_profile_url_and_the_environment_still_win_without_the_note():
    classic = [(200, {"refreshToken": "r"}, {}), (200, {"accessToken": "a"}, {}), (200, {"role": "USER"}, {})]
    with isolated({"GUARDIAN_PASSWORD": "pw"}), fake_http(list(classic) * 2) as opener:
        config.save_profile(config.Profile("own", "https://own.example", "sr"))
        code, _, err = run_main(["--profile", "own", "login"])
        assert code == 0, err
        assert opener.requests[0][1] == "https://own.example/api/v1/accounts/login"
        assert "Managed Guardian Service" not in err, err
    with isolated({"GUARDIAN_PASSWORD": "pw", "GUARDIAN_URL": "https://env.example"}), fake_http(classic) as opener:
        code, _, err = run_main(["login", "--username", "sr"])
        assert code == 0 and opener.requests[0][1] == "https://env.example/api/v1/accounts/login", err
        assert "Managed Guardian Service" not in err, err


def test_guardian_default_url_replaces_the_mgs_fallback():
    classic = [(200, {"refreshToken": "r"}, {}), (200, {"accessToken": "a"}, {}), (200, {"role": "USER"}, {})]
    with isolated({"GUARDIAN_PASSWORD": "pw"}), fake_http(classic) as opener:
        config.DEFAULT_URL = "https://team.example"
        code, _, err = run_main(["login", "--username", "sr"])
        assert code == 0 and opener.requests[0][1] == "https://team.example/api/v1/accounts/login", err
        assert "Managed Guardian Service" not in err


def test_login_in_a_terminal_asks_for_the_email():
    with isolated({"GUARDIAN_PASSWORD": "pw"}), fake_http(list(EMAIL_LOGIN)) as opener:
        code, out, err = run_main(["login"], stdin=Terminal("me@example.com\n"))
        assert code == 0, err
        assert "Email: " in err and json.loads(opener.requests[0][3])["email"] == "me@example.com"


def test_setup_without_a_terminal_skips_login_and_installs_skills():
    with isolated(), bundle("alpha"), workdir() as tmp, fake_http([]) as opener:
        code, out, err = run_main(["setup", "--agent", "codex"])
        assert code == 0, err
        steps = json.loads(out)
        assert steps["login"]["status"] == "skipped" and "gdn login" in steps["login"]["hint"], steps
        assert steps["skills"]["status"] == "done" and steps["skills"]["agent"] == "codex", steps
        assert os.path.isfile(os.path.join(tmp, "project", ".agents", "skills", "alpha", "SKILL.md"))
        assert steps["source"]["status"] == "skipped", "no source without --source"
        assert opener.requests == []


def test_setup_keeps_a_working_session_and_fetches_source_when_asked():
    with isolated() as home, bundle("alpha"), workdir(), fake_git(FakeGit()) as git, \
            fake_http([(200, {"role": "STANDARD_REGISTRY", "did": "did:x"}, {})]) as opener:
        config.save_profile(config.Profile("default", MGS, "Registry"))
        config.save_token("default", expiring_in(3600), "r")
        code, out, err = run_main(["setup", "--source", "--agent", "none"])
        assert code == 0, err
        steps = json.loads(out)
        assert steps["login"] == {"status": "already logged in", "profile": "default", "url": MGS,
                                  "username": "Registry"}, steps
        assert steps["skills"] == {"status": "skipped"}
        assert steps["source"]["status"] == "done" and steps["source"]["path"] == os.path.join(home, "source")
        assert git.calls[0][0] == "clone" and opener.requests[0][1] == MGS + "/api/v1/profiles/Registry"


def test_setup_logs_in_without_a_terminal_when_given_credentials():
    with isolated({"GUARDIAN_PASSWORD": "pw"}), bundle("alpha"), workdir(), fake_http(list(EMAIL_LOGIN)):
        code, out, err = run_main(["setup", "--username", "me@example.com", "--no-source", "--yes"])
        assert code == 0, err
        steps = json.loads(out)
        assert steps["login"] == {"status": "logged in", "profile": "default", "url": MGS, "username": "Registry"}
        assert steps["skills"]["agent"] == "claude-code"


def test_setup_reports_a_gdn_without_skills_and_carries_on():
    from gdn import skills
    saved = skills.source_dir
    skills.source_dir = lambda: None
    try:
        with isolated(), workdir():
            code, out, err = run_main(["setup", "--skip-login", "--no-source"])
            assert code == 0, err
            steps = json.loads(out)
            assert steps["skills"]["status"] == "skipped" and "no agent skills" in steps["skills"]["reason"]
    finally:
        skills.source_dir = saved


if __name__ == "__main__":
    from _runner import run

    raise SystemExit(run(globals()))
