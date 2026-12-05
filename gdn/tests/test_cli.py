"""Offline cases for gdn.cli: the command tree, the exit codes, and the session commands,
driven through `main()` exactly as a shell would. HTTP goes to a fake opener.

  parser         every command has a handler; shared flags work before or after the
                 command; --version exits 0; a bad command exits 2
  guards         destructive commands refuse without --yes, malformed ids and missing
                 sessions are refused before any request, all with exit 2
  login          a username logs in through /accounts/login, an email through
                 /accounts/loginByEmail; several accounts behind one email are listed
                 and one is chosen with --user-id; the password never reaches the disk
  profiles       named profiles, `gdn use`, `gdn logout`
  payload keys   the local preflight reports ragged rows, and regressions only with --reference
  schema preview a workbook with errors exits 1, one with only warnings exits 0
  ping           a token every route refuses is reported as not authenticated

Run: python3 gdn/tests/test_cli.py, or pytest gdn/tests
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
from typing import Iterator

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _support import FakeOpener, expiring_in, isolated, read_json, run_main  # noqa: E402

from gdn import cli, config, transport  # noqa: E402

PID = "0123456789abcdef01234567"
URL = "https://guardian.example.org"


def _leaves(parser: argparse.ArgumentParser, prefix=()):
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                yield from _leaves(sub, prefix + (name,))
            return
    yield prefix, parser


@contextlib.contextmanager
def fake_http(answers) -> Iterator[FakeOpener]:
    """Every Transport built inside the block talks to one FakeOpener."""
    opener = FakeOpener(answers)
    saved = transport.urllib.request.build_opener
    transport.urllib.request.build_opener = lambda *handlers: opener
    try:
        yield opener
    finally:
        transport.urllib.request.build_opener = saved


def test_every_command_has_a_handler():
    leaves = list(_leaves(cli.build_parser()))
    assert len(leaves) > 80, len(leaves)
    for path, parser in leaves:
        assert callable(parser.get_default("func")), " ".join(path)


def test_shared_flags_work_before_or_after_the_command():
    parse = cli.build_parser().parse_args
    assert parse(["--timeout", "8", "policy", "show", PID]).timeout == 8
    assert parse(["policy", "show", PID, "--timeout", "9"]).timeout == 9
    assert parse(["--table", "policy", "list"]).table is True
    assert parse(["policy", "list", "--table"]).table is True
    assert parse(["--profile", "mgs", "whoami"]).profile == "mgs"
    assert parse(["whoami", "--profile", "mgs"]).profile == "mgs"
    assert not hasattr(parse(["whoami"]), "profile"), "an unset shared flag stays unset"


def test_version_and_usage_exit_codes():
    code, out, _ = run_main(["--version"])
    assert code == 0 and out.startswith("gdn "), (code, out)
    assert run_main([])[0] == 2
    assert run_main(["no-such-group"])[0] == 2
    assert run_main(["policy", "no-such-command"])[0] == 2


def test_no_session_is_exit_2_before_any_request():
    with isolated({"GUARDIAN_URL": URL}), fake_http([]) as opener:
        code, _, err = run_main(["whoami"])
        assert code == 2 and "no session for profile 'default'" in err and "gdn login" in err, err
        assert opener.requests == []


def test_malformed_policy_id_is_refused_before_any_request():
    with isolated({"GUARDIAN_URL": URL, "GUARDIAN_TOKEN": "t"}), fake_http([]) as opener:
        code, _, err = run_main(["policy", "show", "not-an-id"])
        assert code == 2 and "is not a policy id" in err, err
        assert opener.requests == []


def test_token_only_environment_needs_a_username_for_whoami():
    with isolated({"GUARDIAN_URL": URL, "GUARDIAN_TOKEN": "t"}), fake_http([]) as opener:
        code, _, err = run_main(["whoami"])
        assert code == 2 and "GUARDIAN_USERNAME" in err, err
        assert opener.requests == []


def test_destructive_commands_need_yes():
    with isolated({"GUARDIAN_URL": URL, "GUARDIAN_TOKEN": "t"}), fake_http([]) as opener:
        for argv in (["policy", "delete", PID], ["schema", "delete", "#iri"],
                     ["policy", "publish", PID, "--version", "1.0.0"],
                     ["policy", "discontinue", PID], ["artifact", "delete", PID],
                     ["savepoint", "delete", PID, "sp"], ["test", "delete", PID, "t"]):
            code, _, err = run_main(argv)
            assert code == 2 and "without --yes" in err, (argv, err)
        assert opener.requests == []


def test_raw_rejects_a_malformed_param_before_sending():
    with isolated({"GUARDIAN_URL": URL}), fake_http([]) as opener:
        code, _, err = run_main(["raw", "GET", "/policies", "--param", "pageSize"])
        assert code == 2 and "key=value" in err, err
        assert opener.requests == []


def test_login_with_a_username_stores_a_renewable_session():
    password = "correct horse battery staple"
    answers = [
        (200, {"username": "sr", "role": "STANDARD_REGISTRY", "did": "did:hedera:testnet:x",
               "refreshToken": "refresh-1"}, {}),
        (200, {"accessToken": "access-1"}, {}),
        (200, {"role": "STANDARD_REGISTRY", "did": "did:hedera:testnet:x", "topicId": "0.0.1",
               "confirmed": True}, {}),
    ]
    with isolated({"GUARDIAN_PASSWORD": password}) as home, fake_http(answers) as opener:
        code, out, err = run_main(["login", "--url", URL + "/api/v1/", "--username", "sr", "--password", "-"])
        assert code == 0, err
        result = json.loads(out)
        assert result["profile"] == "default" and result["url"] == URL and result["renewable"] is True, result
        assert [r[1] for r in opener.requests] == [
            URL + "/api/v1/accounts/login", URL + "/api/v1/accounts/access-token",
            URL + "/api/v1/profiles/sr"]
        assert read_json(config.CONFIG_PATH) == {"current": "default",
                                                 "profiles": {"default": {"url": URL, "username": "sr"}}}
        assert read_json(config.CREDENTIALS_PATH) == {"default": {"token": "access-1", "refreshToken": "refresh-1"}}
        for name in os.listdir(home):
            with open(os.path.join(home, name), encoding="utf-8") as fh:
                assert password not in fh.read(), f"the password reached {name}"


def test_login_without_a_password_and_no_terminal_is_exit_2():
    with isolated(), fake_http([]) as opener:
        code, _, err = run_main(["login", "--url", URL, "--username", "sr"])
        assert code == 2 and "GUARDIAN_PASSWORD" in err, err
        code, _, err = run_main(["login", "--url", URL])
        assert code == 2 and "no username" in err, err
        code, _, err = run_main(["login", "--url", "ftp://guardian.example.org", "--username", "sr"])
        assert code == 2, err
        assert opener.requests == []


def test_login_reads_url_and_username_from_the_environment():
    answers = [(200, {"refreshToken": "r"}, {}), (200, {"accessToken": "a"}, {}), (200, {"role": "USER"}, {})]
    env = {"GUARDIAN_URL": URL, "GUARDIAN_USERNAME": "ci", "GUARDIAN_PASSWORD": "pw"}
    with isolated(env), fake_http(answers) as opener:
        code, out, err = run_main(["login"])
        assert code == 0, err
        assert json.loads(out)["username"] == "ci"
        assert json.loads(opener.requests[0][3]) == {"username": "ci", "password": "pw"}


def test_email_login_lists_accounts_and_takes_user_id():
    several = {"success": False, "posibleUsers": [
        {"user": {"id": "u1", "username": "admin-1", "role": "TENANT_ADMIN"}, "tenant": {"name": ""}},
        {"user": {"id": "u2", "username": "registry-1", "role": "STANDARD_REGISTRY"}, "tenant": {"name": "Example"}},
    ]}
    env = {"GUARDIAN_PASSWORD": "pw"}
    with isolated(env), fake_http([(200, several, {})]) as opener:
        code, _, err = run_main(["login", "--profile", "mgs", "--url", "https://mgs.example", "--username", "me@example.com"])
        assert code == 2 and "addresses 2 accounts" in err and "--user-id" in err, err
        assert "      u2  STANDARD_REGISTRY  registry-1  [Example]" in err, err
        assert opener.requests[0][1] == "https://mgs.example/api/v1/accounts/loginByEmail"
        assert not os.path.exists(config.CREDENTIALS_PATH)
    chosen = [
        (200, {"success": True, "login": {"username": "registry-1", "role": "STANDARD_REGISTRY",
                                          "refreshToken": "r2"}}, {}),
        (200, {"accessToken": "a2"}, {}),
        (200, {"role": "STANDARD_REGISTRY", "did": "did:x"}, {}),
    ]
    with isolated(env), fake_http(chosen) as opener:
        code, out, err = run_main(["login", "--profile", "mgs", "--url", "https://mgs.example",
                                   "--username", "me@example.com", "--user-id", "u2"])
        assert code == 0, err
        assert json.loads(opener.requests[0][3]) == {"email": "me@example.com", "password": "pw", "userId": "u2"}
        assert json.loads(out)["username"] == "registry-1", "later routes are addressed by the account name"
        assert opener.requests[2][1].endswith("/profiles/registry-1")
        assert read_json(config.CONFIG_PATH)["profiles"]["mgs"]["username"] == "registry-1"


def test_email_login_with_one_account_needs_no_choice():
    answers = [
        (200, {"success": False, "posibleUsers": [{"user": {"id": "u9", "username": "only", "role": "USER"}}]}, {}),
        (200, {"success": True, "login": {"username": "only", "refreshToken": "r"}}, {}),
        (200, {"accessToken": "a"}, {}),
        (200, {"role": "USER"}, {}),
    ]
    with isolated({"GUARDIAN_PASSWORD": "pw"}), fake_http(answers) as opener:
        code, _, err = run_main(["login", "--url", "https://mgs.example", "--username", "me@example.com"])
        assert code == 0, err
        assert json.loads(opener.requests[1][3])["userId"] == "u9"


def test_username_login_rejected_on_both_routes_reports_the_username_route():
    answers = [(401, {"message": "Unauthorized"}, {}), (401, {"message": "Unauthorized"}, {})]
    with isolated({"GUARDIAN_PASSWORD": "wrong"}), fake_http(answers) as opener:
        code, _, err = run_main(["login", "--url", URL, "--username", "sr"])
        assert code == 2 and "username or password was not accepted" in err, err
        assert [r[1].rsplit("/", 1)[1] for r in opener.requests] == ["login", "loginByEmail"]


def test_profiles_use_and_logout():
    with isolated():
        config.save_profile(config.Profile("default", URL, "sr"))
        config.save_token("default", expiring_in(600), expiring_in(3600))
        config.save_profile(config.Profile("mgs", "https://mgs.example", "registry-1"))
        config.save_token("mgs", expiring_in(-600), expiring_in(-60))
        code, out, _ = run_main(["profiles"])
        listing = json.loads(out)
        assert code == 0 and listing["current"] == "mgs"
        assert listing["profiles"]["default"]["session"] == "valid"
        assert listing["profiles"]["mgs"]["session"] == "expired" and listing["profiles"]["mgs"]["current"] is True
        code, out, _ = run_main(["profiles", "--table"])
        assert "SESSION" in out and "expired" in out, out
        code, out, _ = run_main(["use", "default"])
        assert code == 0 and json.loads(out)["current"] == "default"
        code, _, err = run_main(["use", "nope"])
        assert code == 2 and "default, mgs" in err, err
        code, out, _ = run_main(["logout", "--profile", "mgs"])
        assert code == 0 and json.loads(out) == {"profile": "mgs", "authenticated": False}
        assert "mgs" not in read_json(config.CREDENTIALS_PATH)
        code, out, _ = run_main(["logout"])
        assert json.loads(out)["profile"] == "default" and read_json(config.CREDENTIALS_PATH) == {}


def test_payload_keys_reports_ragged_rows_locally():
    payload = {"gis": {"slotA": [{"period": 1}, {"period": 2}], "slotB": [{"period": 1}]}}
    reference = {"gis": {"slotA": [{"period": 1}, {"period": 2}], "slotB": [{"period": 1}, {"period": 2}]}}
    with tempfile.TemporaryDirectory() as tmp, isolated(), fake_http([]) as opener:
        p, r = os.path.join(tmp, "p.json"), os.path.join(tmp, "r.json")
        for path, data in ((p, payload), (r, reference)):
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
        code, out, _ = run_main(["payload", "keys", p])
        ragged = json.loads(out)["ragged"]
        assert code == 0 and ragged[0]["short"] == {"slotB": [2]}, ragged
        code, out, _ = run_main(["payload", "keys", p, "--reference", r])
        regressions = json.loads(out)["regressions"]
        assert code == 1 and regressions == [{"array": "slotB", "key": "period", "path": "gis",
                                              "has": [1], "missing": [2]}], regressions
        assert run_main(["payload", "keys", p, "--reference", p])[0] == 0
        assert opener.requests == []


def test_selftest_checks_the_session_of_the_profile_in_use():
    """`gdn --profile mgs selftest` judges mgs, not whichever profile is current."""
    from gdn import selftest

    listing = {"current": "default", "profiles": {"default": {"session": "expired"},
                                                  "mgs": {"session": "refreshable"}}}
    assert selftest.session_usable("mgs")(listing) == ""
    assert "expired" in selftest.session_usable("default")(listing)
    assert selftest.session_usable("env-only")(listing) == "", "nothing stored, nothing to judge"


def test_selftest_write_pass_removes_the_files_it_writes():
    """Exports and recordings go in a directory of the run's own, gone afterwards unless --keep."""
    import argparse
    import tempfile
    from gdn import selftest

    class Stub:
        def __init__(self):
            self.captured = {"created": {"id": "6b140552f82e9b62fada3301"}}
            self.paths = []

        def run(self, check):
            self.paths += [a for a in check.argv if "gdn-selftest-" in a and os.sep in a]
            return {"ok": False}

    with tempfile.TemporaryDirectory() as base:
        old, tempfile.tempdir = tempfile.tempdir, base
        try:
            for keep in (False, True):
                runner = Stub()
                args = argparse.Namespace(keep=keep, publish=False, workbook=None, bundle=None)
                selftest.write_checks(runner, args, "20261205-000000")
                assert runner.paths and all(p.startswith(base) for p in runner.paths), runner.paths
                assert os.listdir(base) == ([os.path.basename(os.path.dirname(runner.paths[0]))] if keep else [])
        finally:
            tempfile.tempdir = old


def test_schema_preview_fails_on_errors_but_not_on_warnings():
    """Guardian answers 200 for a workbook with errors; the preview must still gate the import."""
    schemas = [{"iri": "#a", "name": "Project"}]
    warning = {"type": "warning", "text": "a column is unused", "worksheet": "Project", "row": 3}
    error = {"type": "error", "text": "Enum field is missing a value in the Parameter column.",
             "worksheet": "Project", "row": 5}
    with tempfile.TemporaryDirectory() as tmp:
        workbook = os.path.join(tmp, "schemas.xlsx")
        with open(workbook, "wb") as fh:
            fh.write(b"PK not really a workbook")
        session = {"GUARDIAN_URL": URL, "GUARDIAN_USERNAME": "sr", "GUARDIAN_TOKEN": "t"}
        with isolated(session), fake_http([(200, {"schemas": schemas, "errors": [warning]}, {})]):
            code, out, err = run_main(["schema", "preview", workbook])
            assert code == 0 and json.loads(out)["errors"] == [warning], (code, err)
        with isolated(session), fake_http([(200, {"schemas": schemas, "errors": [warning, error]}, {})]):
            code, out, err = run_main(["schema", "preview", workbook])
            assert code == 1, (code, err)
            assert json.loads(out)["errors"] == [warning, error], "the whole preview is still printed"
            assert "1 error(s)" in err and "sheet 'Project', row 5" in err, err


def test_ping_reports_an_expired_token_as_not_authenticated():
    """A token that every route refuses is not a session, even though one was sent."""
    session = {"GUARDIAN_URL": URL, "GUARDIAN_USERNAME": "sr", "GUARDIAN_TOKEN": "expired"}
    refused = (401, {"statusCode": 401, "message": "Unauthorized"}, {})
    with isolated(session), fake_http([refused] * 7):
        code, out, err = run_main(["ping"])
        report = json.loads(out)
        assert code == 0 and report["authenticated"] is False, (code, report, err)
        assert report["available"] == 6 and report["version"] == "unknown", report
    with isolated(session), fake_http([(200, {"version": "3.8.0"}, {})] + [(200, [], {"X-Total-Count": "0"})] * 6):
        code, out, err = run_main(["ping"])
        report = json.loads(out)
        assert code == 0 and report["authenticated"] is True and report["version"] == "3.8.0", (code, report, err)


def test_table_output_for_a_flat_map_is_two_columns():
    rows = cli._rows({"a": "1", "b": "2", "c": "3", "d": "4"})
    assert rows[0] == {"name": "a", "value": "1"} and len(rows) == 4
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        cli._table([{"id": "x" * 30, "name": "n"}])
    assert buf.getvalue().splitlines()[0].split() == ["ID", "NAME"]


if __name__ == "__main__":
    from _runner import run

    raise SystemExit(run(globals()))
