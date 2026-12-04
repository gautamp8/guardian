"""Offline cases for turning Guardian's refusals into actionable errors, and for the
dry-run switch on a policy already in dry run. From the VM0048 November 2026 run.

  validator      a documentValidatorBlock refusal lists every failing condition, the ones
                 that matched no source first (body captured live on guardianservice.app,
                 3.7.1-rc, 1 Dec 2026: fixtures/validator-422-mgs-3.7.1-rc.json)
  filters        "No source documents matched filter(s)" keeps its reason and gets the
                 field-cache hint (text under 100 characters only)
  schema         a JSON-schema refusal carried in `data` renders like the one in `message`
  hints          the multipart hint is given for uploads only, never for a JSON body
  dry-run        a policy already in dry run is a no-op success, `changed: false`, no PUT

Run: python3 gdn/tests/test_errors.py
"""
from __future__ import annotations

import json
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from gdn import cli  # noqa: E402
from gdn.errors import GuardianError, detail_of, validator_refusal_detail  # noqa: E402
from gdn.transport import BINARY, Transport  # noqa: E402

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
PATH = "/policies/000000000000000000000001/tag/pp_monitoring_report_form/blocks"
CASES = []


def case(fn):
    CASES.append(fn)
    return fn


def refuse(body, content_type="application/json", status=422):
    t = Transport.__new__(Transport)
    return t.error(status, {}, json.dumps(body).encode(), body, PATH, content_type)


@case
def validator_lists_conditions_no_match_first():
    """10 failing conditions across 2 sources: the endDate that matched neither comes first."""
    body = json.load(open(os.path.join(FIX, "validator-422-mgs-3.7.1-rc.json")))
    err = refuse(body)
    text = str(err)
    lines = text.splitlines()
    assert lines[0].startswith("the block's document validator refused the document (" + PATH + "): "
                               "10 conditions failed across 2 source documents"), lines[0]
    assert lines[1] == ('    - Project Description Schema · endDate: got "2032-02-28", no match across '
                        '2 sources (matched 0 of 2)'), lines[1]
    # repeated identical lines are counted, not dropped: 3 startDate, 2 of the rest
    assert any(l.endswith("(matched 1 of 2) x3") and "startDate" in l for l in lines), text
    assert len(lines) == 1 + 6, text
    assert "multipart" not in err.hint and "ONE source document" in err.hint, err.hint
    assert err.status == 422


@case
def validator_single_source():
    body = {"statusCode": 422, "message": "Error: Validation failed: Checked 1 condition across 1 source:",
            "data": {"type": "DOCUMENT_VALIDATOR_BLOCK_ERROR", "summary": "Checked 1 condition across 1 source:",
                     "conditions": [{"label": "Project Description Schema · projectInstance",
                                     "hint": "Value null is not in [null]", "matched": 0, "total": 1}]}}
    text = str(refuse(body))
    assert "1 condition failed across 1 source document\n" in text, text
    assert text.endswith("projectInstance: Value null is not in [null] (matched 0 of 1)"), text


@case
def validator_no_source_matched_filters():
    summary = ('No source documents matched filter(s): document.credentialSubject.0.projectTitle equal '
               '"Example Project: Avoided Unplanned Deforestation in the Community Forests of an Example District (VCS+CCB)"')
    body = {"statusCode": 422, "message": "Error: Validation failed: " + summary,
            "data": {"type": "DOCUMENT_VALIDATOR_BLOCK_ERROR", "summary": summary, "conditions": []}}
    err = refuse(body)
    assert "projectTitle equal" in str(err) and str(err).startswith("the block's document validator"), str(err)
    assert "100 characters" in err.hint and "multipart" not in err.hint, err.hint


@case
def schema_report_in_data():
    report = {"type": "JSON_SCHEMA_VALIDATION_ERROR", "details": [
        {"instancePath": "/padaRequests/0/endDate", "schemaPath": "#/format", "keyword": "format",
         "message": 'must match format "date"', "params": {"format": "date"}}]}
    via_data = detail_of({"statusCode": 422, "message": "Error: Validation failed", "data": report})
    via_message = detail_of({"statusCode": 422, "message": "Error: " + json.dumps(report)})
    assert via_data == via_message, (via_data, via_message)
    assert '/padaRequests/0/endDate: must match format "date"' in via_data, via_data
    err = refuse({"statusCode": 422, "message": "x", "data": report})
    assert "gdn schema sample" in err.hint, err.hint


@case
def other_data_is_ignored():
    assert validator_refusal_detail({"type": "SOMETHING_ELSE"}) == ""
    assert detail_of({"message": "plain", "data": {"type": "OTHER"}}) == "plain"


@case
def multipart_hint_only_for_uploads():
    body = {"statusCode": 422, "message": "File in body is empty"}
    assert "multipart" in refuse(body, BINARY).hint
    assert "multipart" in refuse(body, "multipart/form-data; boundary=x").hint
    json_hint = refuse(body, "application/json").hint
    assert "multipart" not in json_hint and "gdn block show" in json_hint, json_hint
    # a button given the grid row keeps its own hint
    assert "documentId" in refuse({"message": "Document is not found"}).hint


class FakeClient:
    def __init__(self, status, put_error=None):
        self.status, self.put_error, self.puts = status, put_error, 0

    def policy(self, policy_id):
        return {"id": policy_id, "status": self.status}

    def dry_run(self, policy_id):
        self.puts += 1
        if self.put_error:
            raise self.put_error
        self.status = "DRY-RUN"
        return {"isValid": True}


def run_dry_run(client):
    real = cli.connect
    cli.connect = lambda args: client
    try:
        return cli.cmd_policy_dry_run(types.SimpleNamespace(policy_id="000000000000000000000001"))
    finally:
        cli.connect = real


@case
def dry_run_already_running_is_a_noop():
    c = FakeClient("DRY-RUN")
    res = run_dry_run(c)
    assert c.puts == 0, "no PUT for a policy already in dry run"
    assert res.data == {"policyId": "000000000000000000000001", "status": "DRY-RUN", "changed": False}, res.data
    assert res.code == 0, res.code


@case
def dry_run_from_draft_switches():
    c = FakeClient("DRAFT")
    res = run_dry_run(c)
    assert c.puts == 1 and res.data["changed"] is True and res.data["status"] == "DRY-RUN", res.data


@case
def dry_run_race_with_another_caller():
    c = FakeClient("DRAFT", GuardianError("Guardian failed internally on /dry-run: Policy already in Dry Run", 500))
    c.policy = lambda pid: {"status": "DRAFT"}
    res = run_dry_run(c)
    assert res.data["changed"] is False and res.data["status"] == "DRY-RUN", res.data


@case
def dry_run_other_failures_still_raise():
    c = FakeClient("DRAFT", GuardianError("Guardian failed internally on /dry-run: boom", 500))
    try:
        run_dry_run(c)
    except GuardianError as exc:
        assert "boom" in str(exc)
    else:
        raise AssertionError("a real failure must not be swallowed")


if __name__ == "__main__":
    failed = 0
    for fn in CASES:
        try:
            fn()
            print(f"  ok    {fn.__name__}: {(fn.__doc__ or '').strip().splitlines()[0] if fn.__doc__ else ''}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  FAIL  {fn.__name__}: {exc}")
    print(f"\n{len(CASES) - failed}/{len(CASES)} passed")
    sys.exit(1 if failed else 0)
