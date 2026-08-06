"""gdn — command line interface to a Hedera Guardian instance.

Authenticates once against a named instance and exposes the operations a
methodology digitization needs, so that an agent or a script drives Guardian
the way it drives any other cloud tool.

    gdn login --url https://guardian.example.org --username sr --password -
    gdn whoami
    gdn schema import project-design.xlsx
    gdn policy create --name "MECD v2.0" --description "..."
    gdn policy dry-run <policyId>
    gdn test start <policyId> <testId>

Output is JSON on stdout by default, which is what makes it scriptable. Pass
`--table` for a human summary. Errors go to stderr and set a non-zero exit
code, so a caller can branch without parsing text.

Exit codes
    0  success
    1  request failed or the server refused
    2  usage error, missing file, or not authenticated
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from typing import Any, Dict, List, Optional

from .client import Guardian, GuardianError
from .config import (
    CREDENTIALS_PATH,
    Profile,
    clear_token,
    list_profiles,
    load_profile,
    save_profile,
    save_token,
)

VERSION = "0.1.0"


# --------------------------------------------------------------------------
# output
# --------------------------------------------------------------------------


def emit(data: Any, args) -> int:
    if getattr(args, "table", False):
        _table(data)
    else:
        json.dump(data, sys.stdout, indent=2, ensure_ascii=False, default=str)
        sys.stdout.write("\n")
    return 0


def _rows(data: Any) -> List[Dict[str, Any]]:
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for key in ("items", "data", "results"):
            if isinstance(data.get(key), list):
                return [r for r in data[key] if isinstance(r, dict)]
        return [data]
    return []


TABLE_COLUMNS = (
    "id", "name", "username", "role", "version", "status", "topicId",
    "messageId", "iri", "entity", "uuid", "endpoint", "url", "profile",
)


def _table(data: Any) -> None:
    rows = _rows(data)
    if not rows:
        print(json.dumps(data, indent=2, default=str))
        return
    cols = [c for c in TABLE_COLUMNS if any(c in r for r in rows)]
    if not cols:
        cols = sorted({k for r in rows for k in r if not isinstance(r[k], (dict, list))})[:6]
    widths = {c: max(len(c), *(len(str(r.get(c, ""))[:44]) for r in rows)) for c in cols}
    print("  ".join(c.upper().ljust(widths[c]) for c in cols))
    print("  ".join("-" * widths[c] for c in cols))
    for r in rows:
        print("  ".join(str(r.get(c, ""))[:44].ljust(widths[c]) for c in cols))
    print(f"\n{len(rows)} row(s)")


def fail(message: str, code: int = 1) -> int:
    print(f"gdn: {message}", file=sys.stderr)
    return code


def connect(args) -> Guardian:
    profile = load_profile(getattr(args, "profile", None))
    if getattr(args, "url", None):
        profile.url = args.url.rstrip("/")
    timeout = getattr(args, "timeout", None)
    return Guardian(profile, timeout=timeout) if timeout else Guardian(profile)


# --------------------------------------------------------------------------
# auth
# --------------------------------------------------------------------------


def cmd_login(args) -> int:
    profile_name = getattr(args, "profile", None)
    url = (getattr(args, "url", None) or load_profile(profile_name).url).rstrip("/")
    username = args.username or load_profile(profile_name).username
    if not username:
        return fail("a username is required: --username", 2)

    password = args.password
    if password == "-" or not password:
        password = os.environ.get("GUARDIAN_PASSWORD") or getpass.getpass("Password: ")

    name = profile_name or os.environ.get("GUARDIAN_PROFILE") or "default"
    profile = Profile(name, url, username)
    timeout = getattr(args, "timeout", None)
    client = Guardian(profile, timeout=timeout) if timeout else Guardian(profile)
    try:
        token, refresh = client.login(username, password)
    except GuardianError as exc:
        return fail(str(exc))

    save_profile(profile)
    save_token(name, token, refresh)
    profile.token = token
    profile.refresh_token = refresh
    client.profile = profile

    out: Dict[str, Any] = {
        "profile": name,
        "url": url,
        "username": username,
        "authenticated": True,
        "renewable": bool(refresh),
        "credentials": CREDENTIALS_PATH,
    }
    try:
        info = client.profile_info() or {}
        out["role"] = info.get("role", "")
        out["topicId"] = info.get("topicId", "")
    except GuardianError:
        out["role"] = ""
        out["topicId"] = ""
    return emit(out, args)


def cmd_logout(args) -> int:
    name = getattr(args, "profile", None) or load_profile().name
    clear_token(name)
    return emit({"profile": name, "authenticated": False}, args)


def cmd_whoami(args) -> int:
    client = connect(args)
    if not client.profile.token:
        return fail("not authenticated; run `gdn login`", 2)
    try:
        info = client.profile_info()
    except GuardianError as exc:
        return fail(str(exc))
    return emit(
        {
            "profile": client.profile.name,
            "url": client.profile.url,
            "username": client.profile.username,
            "role": (info or {}).get("role", ""),
            "did": (info or {}).get("did", ""),
            "topicId": (info or {}).get("topicId", ""),
            "confirmed": (info or {}).get("confirmed", False),
        },
        args,
    )


def cmd_profiles(args) -> int:
    return emit(list_profiles(), args)


def cmd_ping(args) -> int:
    """Report which routes the instance exposes. Works unauthenticated."""
    client = connect(args)
    probes = [
        ("GET", "/policies"),
        ("GET", "/schemas"),
        ("GET", "/tools"),
        ("GET", "/modules"),
        ("GET", "/artifacts"),
    ]
    results = []
    for method, path in probes:
        try:
            client.request(method, path, auth=bool(client.profile.token))
            status = 200
        except GuardianError as exc:
            status = exc.status
        results.append({"endpoint": f"{method} {path}", "status": status, "available": status in (200, 401, 403)})
    payload = {
        "url": client.profile.url,
        "authenticated": bool(client.profile.token),
        "available": sum(1 for r in results if r["available"]),
        "probed": len(results),
        "endpoints": results,
    }
    return emit(payload, args)


# --------------------------------------------------------------------------
# schemas
# --------------------------------------------------------------------------


def cmd_schema_list(args) -> int:
    client = connect(args)
    try:
        topic = _resolve_topic(client, args, required=False)
        return emit(client.schemas(topic), args)
    except GuardianError as exc:
        return fail(str(exc))


def _resolve_topic(client: Guardian, args, required: bool = True) -> Optional[str]:
    """Work out which topic a schema operation targets.

    Schemas belong to a policy's topic, not to the registry account's topic.
    Passing the account topic silently produces an empty list on read and puts
    the schema somewhere unusable on write, so the policy has to be named.
    """
    if getattr(args, "topic", None):
        return args.topic
    policy_id = getattr(args, "policy", None)
    if policy_id:
        policy = client.policy(policy_id) or {}
        topic = policy.get("topicId")
        if not topic:
            raise GuardianError(f"policy {policy_id} has no topicId")
        return topic
    if required:
        raise GuardianError(
            "a target topic is required: pass --policy <policyId> or --topic <topicId>. "
            "Schemas belong to a policy topic, not to the registry account topic."
        )
    return None


def cmd_schema_preview(args) -> int:
    if not os.path.exists(args.file):
        return fail(f"no such file: {args.file}", 2)
    try:
        return emit(connect(args).schema_preview_xlsx(args.file), args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_schema_import(args) -> int:
    if not os.path.exists(args.file):
        return fail(f"no such file: {args.file}", 2)
    client = connect(args)
    try:
        if args.dry_run:
            return emit({"preview": client.schema_preview_xlsx(args.file)}, args)
        topic = _resolve_topic(client, args, required=True)
    except GuardianError as exc:
        return fail(str(exc), 2 if "required" in str(exc) else 1)

    # Guardian sometimes returns 500 from this route after the schema has in
    # fact been created, because a follow-up read of the staged file fails.
    # Reporting the raw error would be wrong, so the topic is read back and the
    # outcome reported on what is actually there.
    before = _schema_iris(client, topic)
    error = ""
    try:
        client.schema_import_xlsx(topic, args.file)
    except GuardianError as exc:
        error = str(exc)

    after = _schema_iris(client, topic)
    created = sorted(after - before)
    if created:
        return emit(
            {
                "topicId": topic,
                "imported": len(created),
                "schemas": created,
                "warning": error,
            },
            args,
        )
    return fail(error or "the import produced no new schema in this topic")


def _schema_iris(client: Guardian, topic: Optional[str]) -> set:
    try:
        data = client.schemas(topic, page_size=500)
    except GuardianError:
        return set()
    items = data if isinstance(data, list) else (data or {}).get("items", [])
    return {s.get("iri") or s.get("id") for s in items if isinstance(s, dict)}


def cmd_schema_export(args) -> int:
    try:
        blob = connect(args).schema_export_xlsx(args.schema_id)
    except (GuardianError, OSError) as exc:
        return fail(str(exc))
    out = args.out or f"{args.schema_id}.xlsx"
    with open(out, "wb") as fh:
        fh.write(blob)
    return emit({"schemaId": args.schema_id, "file": out, "bytes": len(blob)}, args)


# --------------------------------------------------------------------------
# policies
# --------------------------------------------------------------------------


def cmd_policy_list(args) -> int:
    try:
        return emit(connect(args).policies(), args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_policy_show(args) -> int:
    try:
        return emit(connect(args).policy(args.policy_id), args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_policy_create(args) -> int:
    try:
        return emit(
            connect(args).policy_create(args.name, args.description, args.role or None), args
        )
    except GuardianError as exc:
        return fail(str(exc))


def cmd_policy_import(args) -> int:
    if not os.path.exists(args.file):
        return fail(f"no such file: {args.file}", 2)
    client = connect(args)
    try:
        if args.file.lower().endswith((".xlsx", ".xlsm")):
            return emit(client.policy_import_xlsx(args.file), args)
        return emit(client.policy_import_file(args.file), args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_policy_validate(args) -> int:
    path = args.file
    if not os.path.exists(path):
        return fail(f"no such file: {path}", 2)
    try:
        with open(path, encoding="utf-8") as fh:
            config = json.load(fh)
    except (json.JSONDecodeError, OSError) as exc:
        return fail(f"cannot read {path}: {exc}", 2)
    try:
        result = connect(args).policy_validate(config)
    except GuardianError as exc:
        return fail(str(exc))
    emit(result, args)
    ok = bool((result or {}).get("isValid", True))
    return 0 if ok else 1


def cmd_policy_delete(args) -> int:
    if not args.yes:
        return fail("refusing to delete without --yes", 2)
    try:
        return emit(connect(args).policy_delete(args.policy_id), args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_policy_export(args) -> int:
    try:
        blob = connect(args).policy_export(args.policy_id)
    except (GuardianError, OSError) as exc:
        return fail(str(exc))
    out = args.out or f"{args.policy_id}.policy"
    with open(out, "wb") as fh:
        fh.write(blob)
    return emit({"policyId": args.policy_id, "file": out, "bytes": len(blob)}, args)


def cmd_policy_dry_run(args) -> int:
    try:
        return emit(connect(args).dry_run(args.policy_id), args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_policy_draft(args) -> int:
    try:
        return emit(connect(args).draft(args.policy_id), args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_policy_artifacts(args) -> int:
    try:
        return emit(connect(args).artifacts(args.policy_id), args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_policy_restart(args) -> int:
    try:
        return emit(connect(args).restart(args.policy_id), args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_user_create(args) -> int:
    try:
        return emit(connect(args).virtual_user(args.policy_id), args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_user_list(args) -> int:
    try:
        return emit(connect(args).virtual_users(args.policy_id), args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_user_login(args) -> int:
    try:
        return emit(connect(args).virtual_login(args.policy_id, args.did), args)
    except GuardianError as exc:
        return fail(str(exc))


# --------------------------------------------------------------------------
# blocks and tests
# --------------------------------------------------------------------------


def cmd_block_show(args) -> int:
    client = connect(args)
    try:
        block = client.block_by_tag(args.policy_id, args.tag)
        block_id = (block or {}).get("id")
        state = client.block_state(args.policy_id, block_id) if block_id else None
        return emit({"tag": args.tag, "id": block_id, "state": state}, args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_block_send(args) -> int:
    if not os.path.exists(args.file):
        return fail(f"no such file: {args.file}", 2)
    try:
        with open(args.file, encoding="utf-8") as fh:
            document = json.load(fh)
    except (json.JSONDecodeError, OSError) as exc:
        return fail(f"cannot read {args.file}: {exc}", 2)
    try:
        return emit(connect(args).send_to_tag(args.policy_id, args.tag, document), args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_test_list(args) -> int:
    try:
        return emit(connect(args).tests(args.policy_id), args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_test_add(args) -> int:
    if not os.path.exists(args.file):
        return fail(f"no such file: {args.file}", 2)
    try:
        return emit(connect(args).test_add(args.policy_id, args.file), args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_test_start(args) -> int:
    try:
        return emit(connect(args).test_start(args.policy_id, args.test_id), args)
    except GuardianError as exc:
        return fail(str(exc))


def cmd_test_details(args) -> int:
    try:
        result = connect(args).test_details(args.policy_id, args.test_id)
    except GuardianError as exc:
        return fail(str(exc))
    emit(result, args)
    status = str((result or {}).get("status") or "").lower()
    return 1 if status in ("failure", "failed", "error") else 0


# --------------------------------------------------------------------------
# escape hatch
# --------------------------------------------------------------------------


def cmd_raw(args) -> int:
    body = None
    if args.data:
        if os.path.exists(args.data):
            with open(args.data, encoding="utf-8") as fh:
                body = json.load(fh)
        else:
            try:
                body = json.loads(args.data)
            except json.JSONDecodeError:
                return fail("--data is neither a readable file nor valid JSON", 2)
    try:
        return emit(connect(args).request(args.method.upper(), args.path, body), args)
    except GuardianError as exc:
        return fail(str(exc))


# --------------------------------------------------------------------------
# parser
# --------------------------------------------------------------------------


class _Leaf:
    """Wraps a subparser group so leaf commands inherit the shared flags."""

    def __init__(self, group, common):
        self._group = group
        self._common = common

    def add_parser(self, name: str, **kw):
        kw.setdefault("parents", [])
        kw["parents"] = [*kw["parents"], self._common]
        return self._group.add_parser(name, **kw)


def _leaf(group, common) -> "_Leaf":
    return _Leaf(group, common)


def build_parser() -> argparse.ArgumentParser:
    # Shared flags are attached to every subparser as well as the root, so that
    # `gdn policy list --table` works as readily as `gdn --table policy list`.
    # SUPPRESS is load-bearing. Without it the subparser re-declares each shared
    # flag with a None default, which overwrites whatever the root parser already
    # read, so `gdn --timeout 8 policy show ...` would silently lose the 8.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--profile", default=argparse.SUPPRESS, help="named profile (default: current)")
    common.add_argument("--url", default=argparse.SUPPRESS, help="override the instance URL for this call")
    common.add_argument(
        "--table", action="store_true", default=argparse.SUPPRESS,
        help="human-readable table instead of JSON",
    )
    common.add_argument(
        "--timeout", type=int, default=argparse.SUPPRESS,
        help="seconds to wait for a response (default 60)",
    )

    p = argparse.ArgumentParser(
        prog="gdn",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[common],
    )
    p.add_argument("--version", action="version", version=f"gdn {VERSION}")
    _sub = p.add_subparsers(dest="command", required=True)

    class _Sub:
        """Adds the shared flags to every parser without repeating the list."""

        def add_parser(self, name: str, **kw):
            kw.setdefault("parents", [])
            kw["parents"] = [*kw["parents"], common]
            return _sub.add_parser(name, **kw)

    sub = _Sub()

    # auth
    sp = sub.add_parser("login", help="authenticate and store a token")
    sp.add_argument("--username")
    sp.add_argument("--password", help="password, or - to read from the prompt or GUARDIAN_PASSWORD")
    sp.set_defaults(func=cmd_login)

    sub.add_parser("logout", help="discard the stored token").set_defaults(func=cmd_logout)
    sub.add_parser("whoami", help="show the authenticated account").set_defaults(func=cmd_whoami)
    sub.add_parser("profiles", help="list configured instances").set_defaults(func=cmd_profiles)
    sub.add_parser("ping", help="report which routes the instance exposes").set_defaults(func=cmd_ping)

    # schema
    _schema = sub.add_parser("schema", help="schema operations").add_subparsers(dest="sub", required=True)
    schema = _leaf(_schema, common)
    s = schema.add_parser("list", help="list schemas; all of them unless a topic is named")
    s.add_argument("--topic", help="a policy topic id")
    s.add_argument("--policy", help="a policy id, whose topic is used")
    s.set_defaults(func=cmd_schema_list)

    s = schema.add_parser("preview", help="validate a workbook without importing")
    s.add_argument("file")
    s.set_defaults(func=cmd_schema_preview)

    s = schema.add_parser("import", help="import a workbook into a policy topic")
    s.add_argument("file")
    s.add_argument("--topic", help="a policy topic id")
    s.add_argument("--policy", help="a policy id, whose topic is used")
    s.add_argument("--dry-run", action="store_true", help="preview only, no topic needed")
    s.set_defaults(func=cmd_schema_import)

    s = schema.add_parser("export", help="export a schema as a workbook")
    s.add_argument("schema_id")
    s.add_argument("--out")
    s.set_defaults(func=cmd_schema_export)

    # policy
    _policy = sub.add_parser("policy", help="policy operations").add_subparsers(dest="sub", required=True)
    policy = _leaf(_policy, common)
    policy.add_parser("list", help="list policies").set_defaults(func=cmd_policy_list)

    s = policy.add_parser("show", help="show one policy")
    s.add_argument("policy_id")
    s.set_defaults(func=cmd_policy_show)

    s = policy.add_parser("create", help="create a draft policy")
    s.add_argument("--name", required=True)
    s.add_argument("--description", required=True)
    s.add_argument("--role", action="append", help="policy role (repeatable)")
    s.set_defaults(func=cmd_policy_create)

    s = policy.add_parser("import", help="import a .policy bundle or .xlsx")
    s.add_argument("file")
    s.set_defaults(func=cmd_policy_import)

    s = policy.add_parser("validate", help="validate a policy config file")
    s.add_argument("file")
    s.set_defaults(func=cmd_policy_validate)

    s = policy.add_parser("delete", help="delete a draft policy")
    s.add_argument("policy_id")
    s.add_argument("--yes", action="store_true", help="confirm the deletion")
    s.set_defaults(func=cmd_policy_delete)

    s = policy.add_parser("export", help="export a policy bundle")
    s.add_argument("policy_id")
    s.add_argument("--out")
    s.set_defaults(func=cmd_policy_export)

    s = policy.add_parser("dry-run", help="switch a policy into dry run")
    s.add_argument("policy_id")
    s.set_defaults(func=cmd_policy_dry_run)

    s = policy.add_parser("draft", help="return a policy to draft")
    s.add_argument("policy_id")
    s.set_defaults(func=cmd_policy_draft)

    s = policy.add_parser("artifacts", help="documents produced during dry run")
    s.add_argument("policy_id")
    s.set_defaults(func=cmd_policy_artifacts)

    s = policy.add_parser("restart", help="reset dry run state")
    s.add_argument("policy_id")
    s.set_defaults(func=cmd_policy_restart)

    # virtual users
    _user = sub.add_parser("user", help="dry run virtual users").add_subparsers(dest="sub", required=True)
    user = _leaf(_user, common)
    s = user.add_parser("create", help="create a virtual user")
    s.add_argument("policy_id")
    s.set_defaults(func=cmd_user_create)

    s = user.add_parser("list", help="list virtual users")
    s.add_argument("policy_id")
    s.set_defaults(func=cmd_user_list)

    s = user.add_parser("login", help="act as a virtual user")
    s.add_argument("policy_id")
    s.add_argument("did")
    s.set_defaults(func=cmd_user_login)

    # blocks
    _block = sub.add_parser("block", help="workflow blocks").add_subparsers(dest="sub", required=True)
    block = _leaf(_block, common)
    s = block.add_parser("show", help="resolve a block by tag and read its state")
    s.add_argument("policy_id")
    s.add_argument("tag")
    s.set_defaults(func=cmd_block_show)

    s = block.add_parser("send", help="submit a document to a block by tag")
    s.add_argument("policy_id")
    s.add_argument("tag")
    s.add_argument("file", help="JSON document to submit")
    s.set_defaults(func=cmd_block_send)

    # tests
    _test = sub.add_parser("test", help="recorded policy tests").add_subparsers(dest="sub", required=True)
    test = _leaf(_test, common)
    s = test.add_parser("list", help="list tests attached to a policy")
    s.add_argument("policy_id")
    s.set_defaults(func=cmd_test_list)

    s = test.add_parser("add", help="attach a recorded test")
    s.add_argument("policy_id")
    s.add_argument("file")
    s.set_defaults(func=cmd_test_add)

    s = test.add_parser("start", help="replay a recorded test")
    s.add_argument("policy_id")
    s.add_argument("test_id")
    s.set_defaults(func=cmd_test_start)

    s = test.add_parser("details", help="read a test result; exits 1 on failure")
    s.add_argument("policy_id")
    s.add_argument("test_id")
    s.set_defaults(func=cmd_test_details)

    # raw
    s = sub.add_parser("raw", help="call any endpoint directly")
    s.add_argument("method")
    s.add_argument("path", help="path under /api/v1, e.g. /policies")
    s.add_argument("--data", help="JSON body, inline or a file path")
    s.set_defaults(func=cmd_raw)

    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
