"""Which build is this? Compare a live policy with a local bundle.

A review of a VM0048 build in October 2026 reported 27 defects, most of them
already fixed in a later build: the instance under review held the 31 August
bundle. Nothing could have said so, because a policy carries no notion of which
bundle it came from, and Guardian re-issues every schema IRI and block id on
import, so the two cannot be compared byte for byte.

This compares them by content. Schemas are keyed by name and blocks by tag;
every schema IRI is rewritten to the schema's name before hashing, so an import
that re-issued them all still compares equal. What it reports is the answer to
"is the policy on that instance the bundle I think it is", and where it is not.

Pure functions only, so the comparison is testable offline; `gdn policy
fingerprint` supplies the live side through the same export route as
`gdn policy export`.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import zipfile
from typing import Any, Dict, List, Tuple, Union

# Fields Guardian rewrites on every import or export; they say nothing about content.
VOLATILE_BLOCK_KEYS = {"id", "children", "_id", "createDate", "updateDate"}
# A schema is compared on these and its document; every other field is per-copy metadata.
SCHEMA_CONTENT_KEYS = ("name", "description", "entity")

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?:&\d+(?:\.\d+)*)?")


def load(source: Union[str, bytes]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """(policy config, schema records) from a .policy file, its bytes, or an unzipped directory."""
    if isinstance(source, (bytes, bytearray)):
        return _from_zip(zipfile.ZipFile(io.BytesIO(source)))
    if os.path.isdir(source):
        with open(os.path.join(source, "policy.json"), encoding="utf-8") as fh:
            policy = json.load(fh)
        schemas = []
        sd = os.path.join(source, "schemas")
        for fn in sorted(os.listdir(sd)) if os.path.isdir(sd) else []:
            if fn.endswith(".json"):
                with open(os.path.join(sd, fn), encoding="utf-8") as fh:
                    schemas.append(json.load(fh))
        return policy, schemas
    with zipfile.ZipFile(source) as zf:
        return _from_zip(zf)


def _from_zip(zf: zipfile.ZipFile) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    names = zf.namelist()
    if "policy.json" not in names:
        raise ValueError("not a policy bundle: no policy.json")
    policy = json.loads(zf.read("policy.json"))
    schemas = [json.loads(zf.read(n)) for n in sorted(names)
               if n.startswith("schemas/") and n.endswith(".json")]
    return policy, schemas


def _canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _iri_names(schemas: List[Dict[str, Any]]) -> Dict[str, str]:
    """uuid (and uuid&version) -> schema name, from every way a schema is referenced."""
    out: Dict[str, str] = {}
    for s in schemas:
        name = s.get("name") or ""
        for key in ("iri", "uuid", "contextURL", "$id"):
            for m in _UUID.finditer(str(s.get(key) or "")):
                out[m.group(0)] = name
                out[m.group(0).split("&")[0]] = name
    return out


def _rename_iris(text: str, names: Dict[str, str]) -> str:
    def sub(m: "re.Match[str]") -> str:
        u = m.group(0)
        return "<" + names.get(u, names.get(u.split("&")[0], "?unknown")) + ">"
    return _UUID.sub(sub, text)


def _own_document(doc: Any) -> Any:
    """See below; also drops the document's own title and description, which import
    rebuilds from the schema record (compared via SCHEMA_CONTENT_KEYS). The wave-1
    bundle's validation-report document still said "VM0047 Validation Report Template"
    under a record that says VM0048; the imported copy says VM0048."""
    doc = _without_defs(doc)
    if isinstance(doc, dict):
        doc = {k: v for k, v in doc.items() if k not in ("title", "description")}
    return doc


def _without_defs(doc: Any) -> Any:
    """The document without its inlined $defs.

    $defs holds copies of the schemas this one references. Guardian rebuilds them
    from those schemas on import -- the MGS copy of the 31 August VM0048 bundle
    dropped orphaned entries and added ones the bundle had gone stale on, in 40 of
    380 schemas -- so they are derived, and comparing them reports the import, not
    the bundle. Each referenced schema is compared in its own right, by name, and
    the $ref itself stays in the properties.
    """
    if isinstance(doc, dict) and "$defs" in doc:
        return {k: v for k, v in doc.items() if k != "$defs"}
    return doc


def _comment_dict(raw: Any) -> Any:
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw.strip()
    return raw


def _position(v: Any) -> Any:
    c = _comment_dict(v.get("$comment")) if isinstance(v, dict) else None
    return c.get("orderPosition") if isinstance(c, dict) else None


def _rendered_keys(props: Dict[str, Any]) -> List[str]:
    """Keys in the order Guardian renders them once the schema has been through an import.

    Guardian reads `field.order = orderPosition || -1` (0 counts as unset): unpositioned
    fields first in declaration order, then the rest ascending. Import then re-emits the
    properties in that order, renumbers the editable ones contiguously from 0 and gives
    every readOnly field no position at all (80 of 80 on the wave-1 VM0048 import). So
    after import the first editable field and every readOnly field render first, in the
    original order, then the remaining editable fields. Computing that for both sides
    makes a bundle and its own import agree, and is also what a user sees: on wave 1 the
    readOnly by-vintage table in 4.4 moved from third to second.
    """
    keys = [k for k, v in props.items()
            if k not in ("@context", "type", "id", "policyId", "ref", "guardianVersion") and isinstance(v, dict)]
    unpositioned = [k for k in keys if not (isinstance(_position(props[k]), (int, float)) and _position(props[k]))]
    positioned = sorted((k for k in keys if k not in unpositioned), key=lambda k: _position(props[k]))
    original = unpositioned + positioned
    editable = [k for k in original if not props[k].get("readOnly")]
    first = editable[0] if editable else None
    front = [k for k in original if props[k].get("readOnly") or k == first]
    return front + [k for k in original if k not in front]


def _annotate(node: Any, where: str, problems: List[Dict[str, str]]) -> Any:
    """Record rendered order on every object with properties, and drop the conditions
    an import would discard (an `if` on a field the schema does not have), noting them."""
    if isinstance(node, list):
        return [_annotate(v, where, problems) for v in node]
    if not isinstance(node, dict):
        return node
    out = {k: _annotate(v, where, problems) for k, v in node.items()}
    props = node.get("properties")
    if isinstance(props, dict):
        out["_renderedOrder"] = _rendered_keys(props)
        if isinstance(node.get("allOf"), list):
            kept = []
            for c, raw in zip(out["allOf"], node["allOf"]):
                tested = set(((raw.get("if") or {}).get("properties") or {}).keys()) if isinstance(raw, dict) else set()
                if tested and not tested <= set(props):
                    # Guardian drops the condition and keeps what it revealed as plain fields
                    revealed = ((raw.get("then") or {}).get("properties") or {})
                    problems.append({"schema": where, "condition": ", ".join(sorted(tested - set(props))),
                                     "fields": ", ".join(revealed),
                                     "why": "tests a field this schema does not have; Guardian drops the "
                                            "condition on import and shows its fields unconditionally"})
                    out["properties"] = {**out["properties"],
                                         **{k: _annotate(v, where, problems) for k, v in revealed.items()}}
                    out["_renderedOrder"] = out["_renderedOrder"] + [k for k in revealed if k not in out["_renderedOrder"]]
                    continue
                kept.append(c)
            out["allOf"] = kept
    return out


def _normalise_document(node: Any) -> Any:
    """Undo what an import rewrites in a schema document, keeping what it means.

    Learned from exporting policies straight after importing them (13 Oct 2026, MGS and
    a self-hosted instance, Guardian 3.7):
      * `$comment` is JSON in a string, re-serialised compactly -> compared parsed;
      * `orderPosition` is renumbered contiguously, dropped where it is 0 and dropped on
        every readOnly field -> compared as each object's rendered key order (recorded
        by `_annotate` before anything is re-serialised), which is what the number decides;
      * `@context` and `type` are added to every `required` -> ignored; an empty
        `required` equals an absent one;
      * every `allOf` condition gains `if.required: [<its field>]` and an `else` that
        forbids the `then` fields -> compared as the bare if/then; an empty `allOf` is absent;
      * `readOnly: false` is written out explicitly -> the default is dropped; so is
        the placeholder `examples` import adds by type, and `default: ""`, which it removes;
      * a `$comment` `@id` of a referencing field is re-derived from its `$ref` -> dropped;
        a field referencing a schema outside the bundle (a tool's) is relabelled -> its
        title and description are not compared.
    """
    if isinstance(node, list):
        return [_normalise_document(v) for v in node]
    if not isinstance(node, dict):
        return node
    out: Dict[str, Any] = {}
    has_ref = isinstance(node.get("$ref"), str) or isinstance((node.get("items") or {}).get("$ref") if isinstance(node.get("items"), dict) else None, str)
    for k, v in node.items():
        if k == "$comment":
            c = _comment_dict(v)
            if isinstance(c, dict):
                drop = {"orderPosition"}
                if has_ref:
                    drop.add("@id")  # "schema:<parent>#<target>": re-derived from $ref on import
                c = {ck: cv for ck, cv in c.items() if ck not in drop}
            out[k] = c
        else:
            out[k] = _normalise_document(v)
    # import fills placeholder examples where a field had none ("example", "2000-01-01",
    # an enum's first option); examples only set placeholder text, so they are not compared
    out.pop("examples", None)
    if out.get("default") == "":
        del out["default"]   # and drops an empty default
    if has_ref and "<?unknown>" in str(out.get("$ref") or (out.get("items") or {}).get("$ref") if isinstance(out.get("items"), dict) else out.get("$ref")):
        # a reference to a schema outside the bundle (a tool's); import relabels it from the tool
        out.pop("description", None)
        out.pop("title", None)
    if "required" in out:
        req = [r for r in (out["required"] or []) if r not in ("@context", "type")]
        if req:
            out["required"] = req
        else:
            del out["required"]
    if out.get("readOnly") is False:
        del out["readOnly"]  # import writes the default explicitly
    if out.get("allOf") == []:
        del out["allOf"]
    if isinstance(out.get("allOf"), list):
        conds = []
        for c in out["allOf"]:
            if not isinstance(c, dict) or "if" not in c:
                conds.append(c)
                continue
            cond = {"if": {k: v for k, v in c["if"].items() if k != "required"}, "then": c.get("then")}
            conds.append(cond)
        out["allOf"] = conds
    return out


# Lists whose order carries no meaning: Guardian re-emits both in its own order on import.
_SET_KEYS = {"required", "defs"}


def _sets_sorted(node: Any, key: str = "") -> Any:
    if isinstance(node, dict):
        return {k: _sets_sorted(v, k) for k, v in node.items()}
    if isinstance(node, list):
        items = [_sets_sorted(v) for v in node]
        if key in _SET_KEYS and all(isinstance(v, str) for v in items):
            return sorted(items)
        return items
    return node


def fingerprint(policy: Dict[str, Any], schemas: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Content hashes per block tag and per schema name, IRIs normalised to names."""
    names = _iri_names(schemas)
    blocks: Dict[str, str] = {}
    order: List[str] = []

    def walk(b: Dict[str, Any], parent: str) -> None:
        tag = b.get("tag") or f"{parent}/{b.get('blockType', '?')}#{len(order)}"
        body = {k: v for k, v in b.items() if k not in VOLATILE_BLOCK_KEYS}
        body["_children"] = [c.get("tag") or c.get("blockType") for c in b.get("children") or []]
        key = tag
        while key in blocks:  # duplicate tags exist in the wild; keep both
            key += "'"
        blocks[key] = _digest(_rename_iris(_canon(body), names))
        order.append(key)
        for c in b.get("children") or []:
            walk(c, tag)

    walk(policy.get("config") or {}, "")

    schema_hashes: Dict[str, str] = {}
    problems: List[Dict[str, str]] = []
    for s in schemas:
        doc = s.get("document")
        if isinstance(doc, str):
            try:
                doc = json.loads(doc)
            except json.JSONDecodeError:
                pass
        # Only what defines the schema. Everything else is a record about the copy --
        # where it was published, when, by whom, and stamps an import adds (iwaVersion
        # appeared on every schema imported into MGS) -- and differs between two
        # copies of the same schema.
        body = {k: s.get(k) for k in SCHEMA_CONTENT_KEYS}
        body["document"] = _annotate(_own_document(doc), s.get("name") or "?", problems)
        key = s.get("name") or "?"
        while key in schema_hashes:
            key += "'"
        renamed = json.loads(_rename_iris(_canon(body), names))
        schema_hashes[key] = _digest(_canon(_sets_sorted(_normalise_document(renamed))))

    whole = _digest(_canon({"blocks": blocks, "schemas": schema_hashes}))
    return {"name": policy.get("name"), "blocks": blocks, "schemas": schema_hashes, "digest": whole,
            "droppedOnImport": problems}


def compare(live: Dict[str, Any], local: Dict[str, Any]) -> Dict[str, Any]:
    """Where two fingerprints agree and where they do not."""
    def side(kind: str) -> Dict[str, Any]:
        a, b = live[kind], local[kind]
        changed = sorted(k for k in set(a) & set(b) if a[k] != b[k])
        return {
            "same": sum(1 for k in set(a) & set(b) if a[k] == b[k]),
            "changed": changed,
            "onlyLive": sorted(set(a) - set(b)),
            "onlyBundle": sorted(set(b) - set(a)),
        }
    blocks, schemas = side("blocks"), side("schemas")
    match = not any(blocks[k] or schemas[k] for k in ("changed", "onlyLive", "onlyBundle"))
    out = {"match": match, "liveDigest": live["digest"], "bundleDigest": local["digest"],
           "blocks": blocks, "schemas": schemas}
    # what the bundle carries that an import silently discards: not a mismatch, but a defect
    dropped = local.get("droppedOnImport") or []
    if dropped:
        out["bundleConditionsDroppedOnImport"] = dropped
    return out
