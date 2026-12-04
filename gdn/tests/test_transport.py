"""Offline cases for gdn.transport: URLs, identifiers, and how a failed exchange becomes
a sentence and an exit code. The HTTP opener is a fake; nothing leaves the machine.

  urls           a bare host gets https://, a pasted /api/v1 or /api is dropped, a path
                 prefix is kept, other schemes and hostless URLs are refused
  ids            malformed policy ids are refused before a request that would hang
  errors         each status Guardian or a proxy answers with maps to its own message,
                 hint and exit code (2 for the caller, 1 for a refusal, 3 for no answer)
  exchanges      GETs are retried on 502/503/504 and writes never are; a redirect is
                 refused; a 401 renews the session once; pages are read to the end

Run: python3 gdn/tests/test_transport.py, or pytest gdn/tests
"""
from __future__ import annotations

import json
import os
import socket
import sys
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _support import FakeOpener  # noqa: E402

from gdn import transport  # noqa: E402
from gdn.errors import EXIT_FAILED, EXIT_UNAVAILABLE, EXIT_USAGE, GuardianError, UsageError  # noqa: E402
from gdn.transport import Transport, check_id, normalise_url  # noqa: E402

PID = "0123456789abcdef01234567"


def _refused(fn, *args):
    try:
        fn(*args)
    except UsageError as exc:
        assert exc.exit_code == EXIT_USAGE
        return exc
    raise AssertionError(f"{fn.__name__}{args} was accepted")


def _transport(answers, token="tok"):
    t = Transport("https://guardian.example.org", token)
    t._opener = FakeOpener(answers)
    return t


def _error(status, body, path="/policies", content_type=""):
    t = Transport.__new__(Transport)
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    parsed = transport.decode(raw, {"Content-Type": "application/json"})
    return t.error(status, {}, raw, parsed, path, content_type)


def test_normalise_url_accepts_what_people_paste():
    assert normalise_url("guardian.example.org") == "https://guardian.example.org"
    assert normalise_url("  https://guardian.example.org/  ") == "https://guardian.example.org"
    assert normalise_url("https://guardian.example.org/api/v1/") == "https://guardian.example.org"
    assert normalise_url("https://guardian.example.org/api") == "https://guardian.example.org"
    assert normalise_url("http://localhost:3000") == "http://localhost:3000"
    assert normalise_url("https://example.org/guardian/api/v1") == "https://example.org/guardian"
    assert normalise_url("https://example.org/x?y=1#z") == "https://example.org/x"


def test_normalise_url_refuses_what_cannot_work():
    _refused(normalise_url, "")
    _refused(normalise_url, "   ")
    _refused(normalise_url, "ftp://guardian.example.org")
    _refused(normalise_url, "https://")


def test_check_id_refuses_what_guardian_would_hang_on():
    assert check_id(f" {PID} ") == PID
    assert check_id(PID.upper()) == PID.upper()
    for bad in ("", "123", PID + "0", "z" * 24, "policy-name"):
        _refused(check_id, bad)


def test_quote_escapes_a_whole_segment():
    assert transport.quote("Choose Role") == "Choose%20Role"
    assert transport.quote("#a/b&1") == "%23a%2Fb%261"


def test_decode_never_raises():
    assert transport.decode(b"") is None
    assert transport.decode(b'{"a": 1}', {"Content-Type": "application/json"}) == {"a": 1}
    assert transport.decode(b'[1]', {"Content-Type": "text/plain"}) == [1]
    assert transport.decode(b"plain words", {"Content-Type": "text/plain"}) == "plain words"
    assert transport.decode(b"\xff\xfe\x00", None) == {"_binary": True, "bytes": 3}


def test_filename_and_totals_from_headers():
    assert transport.filename_of({"Content-Disposition": 'attachment; filename="p.policy"'}) == "p.policy"
    assert transport.filename_of({"Content-Disposition": "attachment; filename*=UTF-8''x.xlsx"}) == "x.xlsx"
    assert transport.filename_of({}) == ""
    assert transport._total_of({"x-total-count": "1300"}, []) == 1300
    assert transport._total_of({}, {"count": 7}) == 7
    assert transport._items_of({"items": [1, 2]}) == [1, 2]
    assert transport._items_of({"other": 1}) == []


def test_multipart_body_names_field_file_and_type():
    body, ctype = transport.multipart_body("artifacts", "a.json", b"{}", "application/json")
    boundary = ctype.split("boundary=")[1]
    assert ctype.startswith("multipart/form-data; boundary=")
    assert f"--{boundary}\r\n".encode() in body and body.endswith(f"--{boundary}--\r\n".encode())
    assert b'Content-Disposition: form-data; name="artifacts"; filename="a.json"' in body


def test_login_401_points_at_credentials_and_mgs_email():
    err = _error(401, {"message": "Unauthorized"}, "/accounts/login")
    assert "username or password was not accepted" in str(err) and "email" in err.hint
    assert err.exit_code == EXIT_USAGE


def test_expired_refresh_says_log_in_again():
    err = _error(401, {"message": "Unauthorized"}, "/accounts/access-token")
    assert "could not be renewed" in str(err) and "gdn login" in err.hint
    assert err.exit_code == EXIT_USAGE


def test_other_401_and_403_are_the_callers_to_fix():
    assert "not authenticated" in str(_error(401, {}, "/policies"))
    err = _error(403, {"message": "Forbidden resource"}, "/schemas")
    assert "not permitted" in str(err) and "gdn whoami" in err.hint and err.exit_code == EXIT_USAGE


def test_404_tells_a_missing_route_from_a_missing_object():
    route = _error(404, {"message": "Cannot GET /api/v1/nothing"}, "/nothing")
    assert str(route).startswith("no such route") and "gdn about" in route.hint
    obj = _error(404, {"message": "Policy does not exist"}, f"/policies/{PID}")
    assert str(obj).startswith("not found") and "IPFS" not in obj.hint
    ipfs = _error(404, {"message": "File not found"}, "/ipfs/file/bafy")
    assert "IPFS" in ipfs.hint
    assert route.exit_code == obj.exit_code == EXIT_FAILED


def test_upload_statuses():
    assert "too large" in str(_error(413, b"", "/schemas/import/xlsx"))
    err = _error(415, {"message": "Unsupported Media Type"}, "/policies/import/file")
    assert transport.BINARY in err.hint


def test_422_block_unavailable_is_about_who_is_looking():
    err = _error(422, {"message": "Block Unavailable"}, "/policies/x/tag/t/blocks")
    assert "not available to the current user" in str(err) and "gdn user list" in err.hint


def test_503_block_unavailable_is_not_a_gateway_fault():
    err = _error(503, {"message": "Block Unavailable"}, "/policies/x/groups")
    assert "not resolved yet" in str(err) and "check whether it took" in err.hint
    gateway = _error(502, b"", "/policies")
    assert gateway.hint.startswith("the gateway is between restarts")


def test_500_names_the_service_logs():
    err = _error(500, {"message": "boom"}, "/policies")
    assert str(err) == "Guardian failed internally on /policies: boom" and "policy-service" in err.hint


def test_an_html_page_means_the_request_never_reached_the_api():
    page = b"<!DOCTYPE html><html><head><title>502 Bad Gateway</title></head></html>"
    err = _error(502, page, "/policies")
    assert "HTML page (502 Bad Gateway)" in str(err) and "web interface" in err.hint


def test_nestjs_message_arrays_become_one_line():
    err = _error(422, {"message": ["name must be a string", "version is required"]}, "/policies")
    assert "name must be a string; version is required" in str(err)


def test_a_timed_out_write_is_not_called_a_failure():
    t = Transport("https://guardian.example.org")
    read = t._timeout_error("/policies", 60, "GET")
    write = t._timeout_error("/policies/x/blocks", 60, "POST")
    assert "identifier it does not hold" in read.hint
    assert "does not mean it failed" in write.hint and "duplicate" in write.hint
    assert read.exit_code == write.exit_code == EXIT_UNAVAILABLE


def test_unreachable_host_and_bad_certificate_exit_3():
    t = Transport("https://guardian.example.org")
    dns = t._url_error(urllib.error.URLError(socket.gaierror(8, "nodename nor servname")), "/x", 60)
    assert "cannot resolve" in str(dns) and dns.exit_code == EXIT_UNAVAILABLE
    refused = t._url_error(urllib.error.URLError(ConnectionRefusedError(61, "refused")), "/x", 60)
    assert "cannot reach" in str(refused) and "gdn ping" in refused.hint and refused.exit_code == EXIT_UNAVAILABLE


def test_requests_carry_the_api_prefix_user_agent_and_bearer():
    t = _transport([(200, {"ok": True}, {})])
    assert t.request("GET", "/policies", params={"pageSize": 1, "skip": None}) == {"ok": True}
    method, url, headers, _ = t._opener.requests[0]
    assert (method, url) == ("GET", "https://guardian.example.org/api/v1/policies?pageSize=1")
    assert headers["Authorization"] == "Bearer tok"
    assert headers["User-agent"].startswith("gdn/")


def test_reads_are_retried_and_writes_are_not():
    saved = transport.RETRY_BACKOFF
    transport.RETRY_BACKOFF = (0.0, 0.0)
    try:
        t = _transport([(503, b"", {}), (200, {"ok": 1}, {})])
        assert t.request("GET", "/policies") == {"ok": 1} and len(t._opener.requests) == 2
        t = _transport([(503, b"", {}), (200, {"ok": 1}, {})])
        try:
            t.request("POST", "/policies", {"name": "x"})
        except GuardianError as exc:
            assert exc.status == 503 and len(t._opener.requests) == 1
        else:
            raise AssertionError("a POST must not be repeated")
    finally:
        transport.RETRY_BACKOFF = saved


def test_a_redirect_is_refused_not_followed():
    t = _transport([transport._Redirected("https://guardian.example.org/api/v1/policies",
                                          "https://login.example.org/", 302)])
    try:
        t.request("POST", "/policies", {"name": "x"})
    except GuardianError as exc:
        assert "redirected to https://login.example.org/" in str(exc)
        assert "bearer token" in exc.hint and exc.exit_code == EXIT_UNAVAILABLE
    else:
        raise AssertionError("a redirect must fail")


def test_a_401_renews_the_session_once_and_repeats():
    t = _transport([(401, {"message": "Unauthorized"}, {}), (200, {"ok": 1}, {})], token="old")
    renewals = []

    def renew():
        renewals.append(1)
        t.token = "new"
        return True

    t.on_unauthorized = renew
    assert t.request("GET", "/policies") == {"ok": 1}
    assert len(renewals) == 1 and t._opener.requests[1][2]["Authorization"] == "Bearer new"
    t = _transport([(401, {}, {}), (401, {}, {})])
    t.on_unauthorized = lambda: True
    try:
        t.request("GET", "/policies")
    except GuardianError as exc:
        assert exc.status == 401 and len(t._opener.requests) == 2, "renewed once, not in a loop"
    else:
        raise AssertionError("a second 401 must fail")


def test_paged_reads_every_page():
    pages = [(200, [{"id": i} for i in range(2)], {"x-total-count": "5"}),
             (200, [{"id": i} for i in range(2, 4)], {"x-total-count": "5"}),
             (200, [{"id": 4}], {"x-total-count": "5"})]
    t = _transport(pages)
    rows = t.paged("/schemas", page_size=2)
    assert [r["id"] for r in rows] == [0, 1, 2, 3, 4]
    assert "pageIndex=2" in t._opener.requests[2][1]
    t = _transport(pages[:1])
    assert len(t.paged("/schemas", page_size=2, limit=1)) == 1


if __name__ == "__main__":
    from _runner import run

    raise SystemExit(run(globals()))
