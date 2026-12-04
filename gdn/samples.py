"""Fill a test document's blank text fields from its schema.

A test document with blank fields cannot show that their mappings work: the VM0048 monitoring
report's fixture left 234 narrative fields empty, so its Project Hub payload filled 56% of the
registry's form while the form itself could carry 89%, and no check noticed. This fills each
blank plain-text field with "<label> — sample value" and touches nothing else.

What counts as plain text: type string with no enum, pattern, format or file type, not
read-only and not hidden. Fields that are identifiers (keys ending in Id/ID, anything named
like a reference) are never filled: a made-up Project Hub reference id changed the VM0048
calculation input the first time this ran. Only objects and table rows the document already
has are visited, and only the condition branches its own values make active, so the result
still validates where the input did.

Pure functions; `gdn schema sample --fill-blanks` supplies the schema (live or from a bundle).
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

SKIP_KEYS = {"calculationUnit", "projectInstance", "id", "type", "@context", "valuesApplied"}


def _comment(spec: Dict[str, Any]) -> Dict[str, Any]:
    c = spec.get("$comment")
    try:
        return json.loads(c) if isinstance(c, str) else (c or {})
    except ValueError:
        return {}


def _index(doc: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    anchors: Dict[str, Dict[str, Any]] = {}

    def walk(o: Any) -> None:
        if isinstance(o, dict):
            i = o.get("$id")
            if isinstance(i, str) and i.startswith("#"):
                anchors.setdefault(i, o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(doc)
    return anchors


def _plain_text(spec: Dict[str, Any]) -> bool:
    c = _comment(spec)
    return (spec.get("type") == "string" and not spec.get("enum") and not spec.get("pattern")
            and not spec.get("format") and not spec.get("readOnly") and not c.get("hidden")
            and c.get("customType") in (None, "", "string"))


def _identifier(key: str) -> bool:
    return key in SKIP_KEYS or key.endswith(("Id", "ID", "Ids")) or "reference" in key.lower()


def fill_blanks(schema: Dict[str, Any], document: Dict[str, Any], subtree: Optional[str] = None,
                marker: str = "sample value") -> Tuple[Dict[str, Any], List[str]]:
    """Fill `document` in place; returns (document, filled paths).

    `schema` is a Guardian schema document (with its inlined $defs); `document` is a
    credential subject, or a fixture holding one under `document` / `credentialSubject[0]`.
    `subtree` limits the fill to one top-level key (e.g. `vcs_monitoring_report`).
    """
    anchors = _index(schema)

    def resolve(n: Any) -> Any:
        hops = 0
        while isinstance(n, dict) and isinstance(n.get("$ref"), str) and hops < 50:
            n = anchors.get(n["$ref"], {})
            hops += 1
        return n

    subject = document.get("document", document) if isinstance(document, dict) else document
    if isinstance(subject, dict) and "credentialSubject" in subject:
        cs = subject["credentialSubject"]
        subject = cs[0] if isinstance(cs, list) else cs
    filled: List[str] = []

    def fill(node: Any, val: Any, path: str) -> None:
        node = resolve(node)
        if not isinstance(node, dict) or not isinstance(val, dict):
            return
        active = dict(node.get("properties") or {})
        for cond in node.get("allOf") or []:
            test = (cond.get("if") or {}).get("properties") or {}
            on = all(val.get(f) == (sp or {}).get("const") for f, sp in test.items())
            if not on:
                for k in ((cond.get("then") or {}).get("properties") or {}):
                    active.pop(k, None)
            active.update(((cond.get("then" if on else "else") or {}).get("properties")) or {})
        for key, spec in active.items():
            if _identifier(key) or not isinstance(spec, dict):
                continue
            r = resolve(spec)
            here = f"{path}.{key}" if path else key
            if isinstance(val.get(key), dict):
                fill(spec, val[key], here)
            elif isinstance(val.get(key), list):
                items = r.get("items") if isinstance(r, dict) else None
                for i, row in enumerate(val[key]):
                    if isinstance(row, dict) and items:
                        fill(items, row, f"{here}[{i}]")
            elif isinstance(r, dict) and _plain_text(r) and val.get(key) in (None, ""):
                label = str(r.get("description") or r.get("title") or key).strip().rstrip(".:")
                val[key] = f"{label} — {marker}"
                filled.append(here)

    if subtree:
        target = subject.get(subtree)
        spec = (resolve(schema).get("properties") or {}).get(subtree)
        if not isinstance(target, dict) or spec is None:
            raise KeyError(subtree)
        fill(spec, target, subtree)
    else:
        fill(schema, subject, "")
    return document, filled
