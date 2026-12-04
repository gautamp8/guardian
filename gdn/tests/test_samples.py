"""Offline cases for gdn.samples -- `gdn schema sample --fill-blanks`.

  fills          blank or absent plain-text fields, in objects and rows the document already has
  leaves alone   identifiers and reference ids, enums, patterns, files, hidden and read-only
                 fields, value-applied tables, and fields of an inactive condition branch

Run: python3 gdn/tests/test_samples.py, or pytest gdn/tests
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from gdn import samples  # noqa: E402

def f(desc, **kw):
    return {"type": "string", "description": desc, **kw}

ROW = {"$id": "#row", "type": "object", "properties": {
    "note": f("Note"), "calculationUnit": f("Unit"), "projectAreaReferenceId": f("Reference id")}}
SCHEMA = {"type": "object", "properties": {
    "mr": {"$ref": "#mr"}}, "$defs": {"#row": ROW, "#mr": {"$id": "#mr", "type": "object", "properties": {
        "comments": f("Comments."), "kind": f("Kind", enum=["a", "b"]), "file": f("File", pattern="^ipfs://.+"),
        "hiddenNote": f("Hidden", **{"$comment": json.dumps({"hidden": True})}), "ro": f("RO", readOnly=True),
        "filledAlready": f("Already"), "accountId": f("Account"), "rows": {"type": "array", "items": {"$ref": "#row"}},
        "valuesApplied": {"type": "array", "items": {"$ref": "#row"}}, "toggle": f("Toggle", enum=["Yes", "No"])},
        "allOf": [{"if": {"properties": {"toggle": {"const": "Yes"}}},
                   "then": {"properties": {"onlyWhenYes": f("Only when yes")}}}]}}}

def test_fill_blanks_fills_plain_text_only():
    """fill_blanks fills plain text only, in active branches and existing rows"""
    doc = {"document": {"credentialSubject": [{"mr": {"comments": "", "filledAlready": "kept", "toggle": "No",
           "rows": [{"note": "", "calculationUnit": "", "projectAreaReferenceId": ""}],
           "valuesApplied": [{"note": "", "calculationUnit": "u1"}]}}]}}
    _, filled = samples.fill_blanks(SCHEMA, doc, subtree="mr")
    mr = doc["document"]["credentialSubject"][0]["mr"]
    assert mr["comments"] == "Comments — sample value", mr["comments"]
    assert mr["filledAlready"] == "kept"
    assert mr["rows"][0]["note"].startswith("Note"), mr["rows"]
    assert mr["rows"][0]["calculationUnit"] == "" and mr["rows"][0]["projectAreaReferenceId"] == ""
    assert mr["valuesApplied"][0]["note"] == "", "value-applied tables are calculation data"
    for k in ("kind", "file", "hiddenNote", "ro", "accountId", "onlyWhenYes"):
        assert k not in mr, k
    assert sorted(filled) == ["mr.comments", "mr.rows[0].note"], filled
    mr["toggle"] = "Yes"   # the branch opens: its field is blank (absent counts as blank) and is filled
    _, filled = samples.fill_blanks(SCHEMA, doc, subtree="mr")
    assert filled == ["mr.onlyWhenYes"], filled

if __name__ == "__main__":
    from _runner import run

    raise SystemExit(run(globals()))
