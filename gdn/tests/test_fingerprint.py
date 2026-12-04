"""Offline cases for gdn.fingerprint -- the comparison behind `gdn policy fingerprint`.

The live side is an export, so everything that decides "same or different" can be
checked without an instance. What must hold:

  a re-import is the same policy   Guardian re-issues every schema IRI, stamps iwaVersion,
                                   rebuilds inlined $defs and re-orders `defs`/`required`;
                                   3.7 also re-serialises $comment, renumbers orderPosition
                                   (dropping it on readOnly fields), adds @context/type to
                                   required, expands allOf, fills placeholder examples, and
                                   drops conditions on fields a schema does not have
  one edited block is one finding  and it names the block, not the whole policy
  two real builds differ           31 Aug vs 10 Sep VM0048, the case that motivated this

Run: python3 gdn/tests/test_fingerprint.py, or pytest gdn/tests
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import uuid
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from gdn import fingerprint as fp  # noqa: E402

def _read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)


def bundle(child_iri="#11111111-1111-1111-1111-111111111111", expr="return 1;"):
    child = {"name": "Child", "iri": child_iri, "uuid": child_iri[1:],
             "document": json.dumps({"$id": child_iri, "properties": {"a": {"type": "string"}}})}
    parent = {"name": "Parent", "iri": "#22222222-2222-2222-2222-222222222222",
              "document": json.dumps({"properties": {"c": {"$ref": child_iri}}, "$defs": {child_iri: {}}})}
    policy = {"name": "P", "config": {"blockType": "interfaceContainerBlock", "id": str(uuid.uuid4()), "children": [
        {"blockType": "requestVcDocumentBlock", "tag": "form", "id": str(uuid.uuid4()), "schema": child_iri},
        {"blockType": "transformationUIAddon", "tag": "pd_transformation", "id": str(uuid.uuid4()), "expression": expr}]}}
    return policy, [child, parent]


def zipped(policy, schemas) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("policy.json", json.dumps(policy))
        for i, s in enumerate(schemas):
            zf.writestr(f"schemas/{i}.json", json.dumps(s))
    return buf.getvalue()


def test_reimport_with_new_iris_and_block_ids_matches():
    """a re-import that re-issues every IRI and block id compares equal"""
    a = fp.fingerprint(*bundle())
    b = fp.fingerprint(*fp.load(zipped(*bundle(child_iri="#33333333-3333-3333-3333-333333333333"))))
    r = fp.compare(a, b)
    assert r["match"], r


def test_one_edited_transformation_is_one_changed_block():
    """one edited transformation is one changed block, named"""
    r = fp.compare(fp.fingerprint(*bundle()), fp.fingerprint(*bundle(expr="return 2;")))
    assert not r["match"]
    assert r["blocks"]["changed"] == ["pd_transformation"], r["blocks"]
    assert r["schemas"]["changed"] == [] and r["blocks"]["same"] == 2, r


def test_directory_and_zip_load_to_same_fingerprint():
    """a directory and its zip load to the same fingerprint"""
    policy, schemas = bundle()
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "schemas"))
        _write_json(os.path.join(tmp, "policy.json"), policy)
        for i, s in enumerate(schemas):
            _write_json(os.path.join(tmp, "schemas", f"{i}.json"), s)
        assert fp.fingerprint(*fp.load(tmp))["digest"] == fp.fingerprint(*fp.load(zipped(policy, schemas)))["digest"]


def test_zip_without_policy_json_is_refused():
    """a zip without policy.json is refused, not reported as an empty match"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("readme.txt", "x")
    try:
        fp.load(buf.getvalue())
    except ValueError:
        return
    raise AssertionError("expected ValueError")


FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "mgs-import-pair.json")


def test_mgs_import_matches_its_bundle():
    """an MGS import of a bundle matches it (iwaVersion, rebuilt $defs, re-ordered lists, new IRIs)"""
    fx = _read_json(FIXTURE)
    live = fp.fingerprint(fx["live"]["policy"], fx["live"]["schemas"])
    bundle = fp.fingerprint(fx["bundle"]["policy"], fx["bundle"]["schemas"])
    r = fp.compare(live, bundle)
    assert r["match"], (r["blocks"], r["schemas"])
    # and a real edit on the same pair is still seen
    edited = json.loads(json.dumps(fx["live"]["schemas"]))
    doc = json.loads(edited[1]["document"])
    doc["properties"]["plan"]["description"] = "5.1 Monitoring Plan"
    edited[1]["document"] = json.dumps(doc)
    r2 = fp.compare(fp.fingerprint(fx["live"]["policy"], edited), bundle)
    assert r2["schemas"]["changed"] == ["Monitoring (trimmed)"], r2["schemas"]


WAVE1 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "wave1-import-pair.json")


def test_guardian_37_import_matches_and_reports_dropped_conditions():
    """a Guardian 3.7 import of wave 1 matches its bundle, and reports what the import dropped"""
    fx = _read_json(WAVE1)
    bundle = fp.fingerprint(fx["bundle"]["policy"], fx["bundle"]["schemas"])
    r = fp.compare(fp.fingerprint(fx["live"]["policy"], fx["live"]["schemas"]), bundle)
    assert r["match"], r["schemas"]
    dropped = sorted(d["condition"] for d in r.get("bundleConditionsDroppedOnImport", []))
    assert dropped == ["locatedAnnex", "methUse"], dropped
    # a real edit still shows: put 4.4's VMD0055 group before the VM0048 one in the bundle
    edited = json.loads(json.dumps(fx["bundle"]["schemas"]))
    s44 = next(x for x in edited if x["name"].startswith("4.4"))
    doc = json.loads(s44["document"])
    for key, pos in (("vm0048", 2), ("vmd0055", 1)):
        c = json.loads(doc["properties"][key]["$comment"])
        c["orderPosition"] = pos
        doc["properties"][key]["$comment"] = json.dumps(c)
    s44["document"] = json.dumps(doc)
    r2 = fp.compare(fp.fingerprint(fx["live"]["policy"], fx["live"]["schemas"]),
                    fp.fingerprint(fx["bundle"]["policy"], edited))
    assert r2["schemas"]["changed"] == [s44["name"]], r2["schemas"]["changed"]


def test_readonly_fields_render_after_first_editable():
    """after import, readOnly fields render right after the first editable one"""
    def f(pos=None, ro=False):
        c = {"term": "x"} if pos is None else {"term": "x", "orderPosition": pos}
        return {"type": "string", "readOnly": ro, "$comment": json.dumps(c)}
    props = {"@context": {}, "a": f(1), "b": f(2), "table": f(3, ro=True), "c": f(4)}
    assert fp._rendered_keys(props) == ["a", "table", "b", "c"], fp._rendered_keys(props)


def test_import_defaults_do_not_count():
    """defaults an import writes or removes do not count: readOnly false, empty default, placeholder examples"""
    a = {"properties": {"x": {"type": "string", "readOnly": False, "examples": ["2000-01-01"],
                              "$comment": '{"term":"x","@id":"https://www.schema.org/text"}'}}, "required": ["@context", "type"]}
    b = {"properties": {"x": {"type": "string", "default": "",
                              "$comment": '{"term": "x", "@id": "https://www.schema.org/text"}'}}}
    assert fp._normalise_document(a) == fp._normalise_document(b), (fp._normalise_document(a), fp._normalise_document(b))


# Two real VM0048 builds, when the machine running the tests has them: the 10 Sep bundle
# unzipped, the same bundle as a .policy file, and the 31 Aug bundle unzipped.
REAL = {
    "sep10": os.environ.get("GDN_TEST_VM0048_SEP10_DIR", ""),
    "aug31": os.environ.get("GDN_TEST_VM0048_AUG31_DIR", ""),
    "sep10_zip": os.environ.get("GDN_TEST_VM0048_SEP10_POLICY", ""),
}


def test_real_vm0048_builds():
    """real VM0048: 10 Sep bundle equals its own .policy; 31 Aug differs in pd_transformation"""
    if not all(p and os.path.exists(p) for p in REAL.values()):
        raise unittest.SkipTest("set GDN_TEST_VM0048_SEP10_DIR, GDN_TEST_VM0048_AUG31_DIR and "
                                "GDN_TEST_VM0048_SEP10_POLICY to compare two real builds")
    sep_dir = fp.fingerprint(*fp.load(REAL["sep10"]))
    sep_zip = fp.fingerprint(*fp.load(REAL["sep10_zip"]))
    aug = fp.fingerprint(*fp.load(REAL["aug31"]))
    assert fp.compare(sep_dir, sep_zip)["match"]
    r = fp.compare(aug, sep_dir)
    assert not r["match"] and "pd_transformation" in r["blocks"]["changed"], r["blocks"]["changed"][:5]
    print(f"        31 Aug vs 10 Sep: {len(r['blocks']['changed'])} blocks changed, "
          f"{len(r['schemas']['changed'])} schemas changed, "
          f"{len(r['schemas']['onlyLive']) + len(r['schemas']['onlyBundle'])} schemas added/removed")
    assert len(r["blocks"]["changed"]) == 6 and len(r["schemas"]["changed"]) >= 50, \
        "the real 31 Aug -> 10 Sep differences must survive the import normalisation"


if __name__ == "__main__":
    from _runner import run

    raise SystemExit(run(globals()))
