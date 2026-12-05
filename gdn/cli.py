"""gdn: a command line interface to a Hedera Guardian instance.

Authenticates once against a named instance and exposes the operations a
methodology digitization needs, so that an agent or a script drives Guardian
the way it drives any other cloud tool.

    gdn login                                   # Managed Guardian Service, by email
    gdn login --url https://guardian.example.org --username sr
    gdn whoami
    gdn skills install                          # the agent skills, for Claude Code
    gdn policy import bundle.policy
    gdn policy dry-run <policyId>
    gdn block send <policyId> <tag> document.json

Output is JSON on stdout, which is what makes it scriptable. `--table` prints a
human summary instead. Errors go to stderr with the next action on the second
line, and set a non-zero exit code, so a caller can branch without parsing text.

Exit codes
    0  success
    1  the operation failed, or the server refused it
    2  the caller made a mistake, or is not authenticated
    3  the instance could not be reached
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from .client import Guardian
from .config import (
    CREDENTIALS_PATH,
    MGS_URL,
    Profile,
    clear_token,
    list_profiles,
    load_profile,
    save_profile,
    save_token,
    use_profile,
)
from .errors import EXIT_FAILED, EXIT_USAGE, GuardianError, UsageError
from .transport import VERSION, normalise_url


class Result:
    """A payload to print, and the exit code to leave with.

    Some commands succeed as requests and fail as operations — a policy that
    validates as invalid, a test that ran and reported failure. They still have
    something worth printing, so the two are carried separately.
    """

    def __init__(self, data: Any, code: int = 0):
        self.data = data
        self.code = code


# --------------------------------------------------------------------------
# output
# --------------------------------------------------------------------------


def emit(data: Any, args) -> None:
    if getattr(args, "table", False):
        _table(data)
    else:
        json.dump(data, sys.stdout, indent=2, ensure_ascii=False, default=str)
        sys.stdout.write("\n")


def _rows(data: Any) -> List[Dict[str, Any]]:
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for key in ("items", "data", "results", "schemas", "policies", "endpoints"):
            if isinstance(data.get(key), list):
                return [r for r in data[key] if isinstance(r, dict)]
        # A payload whose substance is one nested collection -- `ping`'s endpoint
        # probes, `profiles`' profiles -- used to table only its scalar summary,
        # so the command's whole point never reached --table.
        nested = [(k, v) for k, v in data.items()
                  if isinstance(v, list) and v and all(isinstance(x, dict) for x in v)]
        if len(nested) == 1:
            return nested[0][1]
        mapped = [(k, v) for k, v in data.items()
                  if isinstance(v, dict) and v and all(isinstance(x, dict) for x in v.values())]
        if len(mapped) == 1:
            key, value = mapped[0]
            return [{"name": n, **spec} for n, spec in value.items()]
        # A flat name -> scalar map is a two-column table, not one row of N
        # columns. `gdn block map` returns 251 tag -> block-id pairs; tabling it
        # as a single row printed a screen-wide header and one line of ids.
        if len(data) > 3 and all(isinstance(v, (str, int, float, bool, type(None)))
                                 for v in data.values()):
            return [{"name": k, "value": v} for k, v in data.items()]
        return [data]
    return []


TABLE_COLUMNS = (
    "id", "name", "username", "did", "active", "role", "version", "status", "topicId",
    "messageId", "iri", "entity", "uuid", "endpoint", "tag", "blockType",
    "tokenId", "url", "profile", "ok", "command", "available", "note", "current",
    "authenticated", "session", "tokenExpiresAt", "value",
)


def _table(data: Any) -> None:
    rows = _rows(data)
    if not rows:
        print(json.dumps(data, indent=2, default=str))
        return
    cols = [c for c in TABLE_COLUMNS if any(c in r for r in rows)]
    if not cols:
        cols = sorted({k for r in rows for k in r if not isinstance(r[k], (dict, list))})[:6]
    # A DID or an IRI truncated to fit is worse than a wide column: it looks
    # like a value you can copy back into the next command, and it is not.
    def cap(col: str) -> int:
        return 120 if col in ("did", "iri", "url", "endpoint", "id", "messageId") else 44
    widths = {c: max([len(c)] + [len(str(r.get(c, ""))[:cap(c)]) for r in rows]) for c in cols}
    print("  ".join(c.upper().ljust(widths[c]) for c in cols))
    print("  ".join("-" * widths[c] for c in cols))
    for r in rows:
        print("  ".join(str(r.get(c, ""))[:cap(c)].ljust(widths[c]) for c in cols))
    print(f"\n{len(rows)} row(s)")


def fail(exc: GuardianError) -> int:
    """Print a failure the way an agent can act on: what, then what next."""
    print(f"gdn: {exc}", file=sys.stderr)
    if exc.hint:
        print(f"  → {exc.hint}", file=sys.stderr)
    return exc.exit_code


def connect(args) -> Guardian:
    profile = load_profile(getattr(args, "profile", None))
    if getattr(args, "url", None):
        profile.url = normalise_url(args.url)
    timeout = getattr(args, "timeout", None) or 0
    client = Guardian(profile, timeout=timeout)
    if not client.token and not getattr(args, "anonymous", False):
        raise UsageError(
            f"no session for profile {profile.name!r} at {profile.url}",
            "run `gdn login`, or set GUARDIAN_TOKEN in the environment",
        )
    return client


def require(data: Any, what: str, hint: str = "") -> Any:
    """Refuse to report success on an empty answer.

    Guardian returns `[]`, `null` and `{}` in places where the absence is the
    interesting part. Passing those through as a success is how a broken step
    reads as a working one.
    """
    if data is None or data == [] or data == {} or data == "":
        raise GuardianError(
            f"{what} came back empty",
            0,
            hint=hint or "the object may not exist, or this account may not see it",
        )
    return data


# --------------------------------------------------------------------------
# session
# --------------------------------------------------------------------------


def cmd_login(args) -> Result:
    profile_name = getattr(args, "profile", None) or os.environ.get("GUARDIAN_PROFILE") or "default"
    stored = load_profile(profile_name)
    url = normalise_url(getattr(args, "url", None) or stored.url)
    if not getattr(args, "url", None) and stored.url_source == "default" and url == normalise_url(MGS_URL):
        print(
            f"gdn: logging in to the Managed Guardian Service at {url}; "
            "pass --url to log in to a self-hosted Guardian instead",
            file=sys.stderr,
        )
    username = args.username or stored.username
    if not username and sys.stdin.isatty():
        sys.stderr.write("Email: " if url == normalise_url(MGS_URL) else "Username or email: ")
        sys.stderr.flush()
        username = sys.stdin.readline().strip()
    if not username:
        raise UsageError(
            "no username",
            "pass --username (the account email, on the Managed Guardian Service)",
        )

    password = args.password
    if password == "-" or not password:
        password = os.environ.get("GUARDIAN_PASSWORD") or ""
    if not password:
        if not sys.stdin.isatty():
            raise UsageError(
                "no password",
                "set GUARDIAN_PASSWORD, or pass --password - from a terminal. "
                "Passing a password as a literal argument leaves it in the shell "
                "history and the process table",
            )
        password = getpass.getpass("Password: ")

    profile = Profile(profile_name, url, username)
    client = Guardian(profile, timeout=getattr(args, "timeout", None) or 0)
    token, refresh, info = client.login(username, password, getattr(args, "user_id", "") or "")

    # The account name a Managed Guardian Service login resolves to is not the
    # email it was given, and every later route is addressed by that name.
    profile.username = info.get("username") or username
    save_profile(profile)
    save_token(profile_name, token, refresh)
    profile.token = token
    profile.refresh_token = refresh
    client.token = token
    client.profile = profile

    out: Dict[str, Any] = {
        "profile": profile_name,
        "url": url,
        "username": profile.username,
        "authenticated": True,
        "renewable": bool(refresh),
        "credentials": CREDENTIALS_PATH,
        "role": info.get("role", ""),
        "did": info.get("did", ""),
    }
    try:
        detail = client.profile_info() or {}
        out["role"] = detail.get("role") or out["role"]
        out["did"] = detail.get("did") or out["did"]
        out["topicId"] = detail.get("topicId", "")
        out["confirmed"] = detail.get("confirmed", False)
    except GuardianError as exc:
        # The session is real either way; say why the detail is missing rather
        # than reporting blanks as though the account had none.
        out["warning"] = f"logged in, but the profile could not be read: {exc}"
    return Result(out)


def cmd_logout(args) -> Result:
    name = getattr(args, "profile", None) or load_profile().name
    clear_token(name)
    return Result({"profile": name, "authenticated": False})


def cmd_whoami(args) -> Result:
    client = connect(args)
    info = client.profile_info() or {}
    return Result(
        {
            "profile": client.profile.name,
            "url": client.profile.url,
            "username": client.profile.username,
            "role": info.get("role", ""),
            "did": info.get("did", ""),
            "topicId": info.get("topicId", ""),
            "confirmed": info.get("confirmed", False),
        }
    )


def cmd_profiles(args) -> Result:
    """The configured instances.

    The payload keeps `current` and `config_path` at the top level, because
    callers read them there; --table renders the profiles themselves, which is
    what a human asked for and what the old table left out entirely.
    """
    listing = list_profiles()
    current = listing.get("current")
    for name, spec in (listing.get("profiles") or {}).items():
        spec["current"] = name == current
    return Result(listing)


def cmd_use(args) -> Result:
    try:
        return Result(use_profile(args.name))
    except KeyError as exc:
        raise UsageError(
            f"no profile named {args.name!r}",
            f"configured profiles: {exc.args[0]}. `gdn login --profile {args.name} --url ...` "
            "creates one",
        ) from exc


def cmd_about(args) -> Result:
    args.anonymous = True
    client = connect(args)
    about = client.about() or {}
    return Result({"url": client.url, "version": about.get("version", "unknown")})


def cmd_ping(args) -> Result:
    """Report what this instance exposes, and whether this account may use it."""
    args.anonymous = True
    client = connect(args)
    try:
        version = (client.about() or {}).get("version", "unknown")
    except GuardianError as exc:
        if exc.status == 0:
            # Nothing answered at all. Probing six more routes would spend six
            # more timeouts reaching the same conclusion.
            raise
        version = "unknown"

    probes = [
        ("GET", "/policies"),
        ("GET", "/schemas"),
        ("GET", "/tools"),
        ("GET", "/modules"),
        ("GET", "/artifacts"),
        ("GET", "/policies/blocks/about"),
    ]
    results = []
    for method, path in probes:
        try:
            client.request(method, path, auth=bool(client.token), params={"pageSize": 1})
            status, note = 200, "ok"
        except GuardianError as exc:
            status = exc.status
            note = {401: "needs a session", 403: "needs a different role", 404: "not on this version"}.get(
                status, str(exc)[:80]
            )
        results.append(
            {
                "endpoint": f"{method} {path}",
                "status": status,
                "available": status in (200, 201, 202, 401, 403),
                "note": note,
            }
        )

    available = sum(1 for r in results if r["available"])
    # A stored token is sent when there is one, but it may have expired. The
    # session only counts once Guardian has accepted it on at least one route.
    accepted = any(r["status"] in (200, 201, 202, 403) for r in results)
    payload = {
        "url": client.url,
        "version": version,
        "authenticated": bool(client.token) and accepted,
        "available": available,
        "probed": len(results),
        "endpoints": results,
    }
    return Result(payload, 0 if available else EXIT_FAILED)


# --------------------------------------------------------------------------
# agent skills, Guardian source, guided setup (local: no instance needed)
# --------------------------------------------------------------------------


def cmd_skills_list(args) -> Result:
    from . import skills

    rows = skills.bundled()
    return Result({"source": skills.source_dir(), "count": len(rows), "skills": rows})


def cmd_skills_install(args) -> Result:
    from . import skills

    dest = skills.destination(args.agent, args.global_, args.dest)
    rows = skills.install(dest, force=args.force, version=VERSION)
    out: Dict[str, Any] = {
        "agent": None if args.dest else args.agent,
        "scope": "dest" if args.dest else "global" if args.global_ else "project",
        "dest": dest,
        "skills": rows,
    }
    kept = [r["name"] for r in rows if r["status"] == "kept"]
    if kept:
        out["hint"] = (
            f"{', '.join(kept)}: edited since it was installed, or not installed by gdn, so left as "
            "it is. Pass --force to replace it with the bundled version"
        )
        print(f"gdn: kept {', '.join(kept)}\n  → {out['hint']}", file=sys.stderr)
        return Result(out, EXIT_FAILED)
    return Result(out)


def cmd_source_fetch(args) -> Result:
    from . import source

    what = "the whole tree" if args.full else "docs, policy engine, interfaces, API spec"
    print(f"gdn: fetching Guardian {args.ref or source.DEFAULT_REF} ({what}) from {source.UPSTREAM}",
          file=sys.stderr)
    return Result(source.fetch(full=args.full, ref=args.ref, dest=args.dest))


def cmd_source_path(args) -> Result:
    from . import source

    return Result(source.path())


def cmd_source_update(args) -> Result:
    from . import source

    return Result(source.update(ref=args.ref))


def _ask(question: str, default: str) -> str:
    """One prompt on stderr, so stdout stays JSON. An empty answer takes the default."""
    sys.stderr.write(f"{question} [{default}]: ")
    sys.stderr.flush()
    answer = sys.stdin.readline().strip()
    return answer or default


def cmd_setup(args) -> Result:
    """Log in, install the agent skills, and optionally fetch Guardian's source.

    Every question has a flag, so an agent runs the same steps without a
    terminal: with no terminal, or with --yes, each step takes its flag or its
    default and nothing is asked.
    """
    from . import skills, source

    interactive = sys.stdin.isatty() and not args.yes
    steps: Dict[str, Any] = {}

    # 1. log in, unless a session already works
    if args.skip_login:
        steps["login"] = {"status": "skipped"}
    else:
        profile = load_profile(getattr(args, "profile", None))
        wanted = normalise_url(getattr(args, "url", None) or profile.url)
        current = None
        if profile.token or profile.refresh_token:
            if wanted == normalise_url(profile.url):
                try:
                    current = Guardian(profile, timeout=getattr(args, "timeout", None) or 0).profile_info() or {}
                except GuardianError:
                    current = None
        if current:
            steps["login"] = {"status": "already logged in", "profile": profile.name,
                              "url": profile.url, "username": profile.username}
        elif interactive or (
            (args.username or os.environ.get("GUARDIAN_USERNAME") or profile.username)
            and (os.environ.get("GUARDIAN_PASSWORD") or (args.password and args.password != "-"))
        ):
            if not args.username:
                args.username = os.environ.get("GUARDIAN_USERNAME") or None
            done = cmd_login(args).data
            steps["login"] = {"status": "logged in", "profile": done.get("profile"),
                              "url": done.get("url"), "username": done.get("username")}
        else:
            steps["login"] = {"status": "skipped",
                              "hint": "run `gdn login` in a terminal, or pass --username with GUARDIAN_PASSWORD set"}

    # 2. agent skills
    agent = args.agent
    if agent is None:
        agent = _ask("Install the agent skills for: claude-code, codex, agents or none?", skills.DEFAULT_AGENT) \
            if interactive else skills.DEFAULT_AGENT
    if agent == "none":
        steps["skills"] = {"status": "skipped"}
    else:
        dest = skills.destination(agent, args.global_)
        try:
            rows = skills.install(dest, force=False, version=VERSION)
            steps["skills"] = {"status": "done", "agent": agent, "dest": dest, "skills": rows}
            kept = [r["name"] for r in rows if r["status"] == "kept"]
            if kept:
                steps["skills"]["hint"] = (f"{', '.join(kept)} kept as edited; `gdn skills install --force` "
                                           "replaces them")
        except GuardianError as exc:
            steps["skills"] = {"status": "skipped", "reason": str(exc), "hint": exc.hint}

    # 3. Guardian's docs and source, only when asked for
    want = args.source
    if want is None:
        want = interactive and _ask(
            "Fetch Guardian's docs and source for agents to read (about 80 MB)? y or n", "n"
        ).lower().startswith("y")
    if want:
        state = source.path()
        if state.get("fetched"):
            steps["source"] = dict(state, status="already fetched")
        else:
            print(f"gdn: fetching Guardian {args.ref or source.DEFAULT_REF} from {source.UPSTREAM}", file=sys.stderr)
            steps["source"] = dict(source.fetch(full=args.full, ref=args.ref), status="done")
    else:
        steps["source"] = {"status": "skipped",
                           "hint": "run `gdn source fetch` when an agent needs Guardian's docs or code"}

    return Result(steps)


# --------------------------------------------------------------------------
# schemas
# --------------------------------------------------------------------------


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
            raise GuardianError(
                f"policy {policy_id} has no topic",
                0,
                hint="a policy gets its topic when it is created; this one looks "
                "incomplete",
            )
        return topic
    if required:
        raise UsageError(
            "no target topic",
            "pass --policy <policyId> or --topic <topicId>. Schemas live in a "
            "policy topic, not in the registry account topic that `gdn whoami` "
            "reports",
        )
    return None


def cmd_schema_list(args) -> Result:
    client = connect(args)
    topic = _resolve_topic(client, args, required=False)
    return Result(client.schemas(topic, limit=args.limit))


def cmd_schema_show(args) -> Result:
    return Result(require(connect(args).schema(args.schema_id), f"schema {args.schema_id}"))


def cmd_schema_tree(args) -> Result:
    return Result(require(connect(args).schema_tree(args.schema_id), "the schema tree"))


def cmd_schema_sample(args) -> Result:
    if getattr(args, "fill_blanks", None):
        return _schema_fill_blanks(args)
    sample = require(
        connect(args).schema_sample(args.schema_id),
        f"the sample document for {args.schema_id}",
        "the schema may have no fields, or may not be readable by this account",
    )
    return Result(sample)


def _schema_fill_blanks(args) -> Result:
    """Fill a test document's blank text fields from its schema (gdn.samples)."""
    from . import samples

    if args.bundle:
        from . import fingerprint as fp

        _, records = fp.load(args.bundle)
        hits = [r for r in records if args.schema_id in (r.get("iri"), r.get("name"), r.get("uuid"))]
        if len(hits) != 1:
            raise UsageError(
                f"{len(hits)} schemas in {args.bundle} match {args.schema_id!r}",
                "name the schema by its IRI, or by a name only one schema carries",
            )
        record = hits[0]
    else:
        record = require(connect(args).schema(args.schema_id), f"schema {args.schema_id}")
    doc = record.get("document")
    schema = json.loads(doc) if isinstance(doc, str) else (doc or {})
    try:
        with open(args.fill_blanks, encoding="utf-8") as fh:
            fixture = json.load(fh)
    except (OSError, ValueError) as exc:
        raise UsageError(f"cannot read {args.fill_blanks}: {exc}", "pass a JSON document or fixture")
    try:
        filled_doc, filled = samples.fill_blanks(schema, fixture, subtree=args.subtree)
    except KeyError:
        raise UsageError(f"{args.subtree!r} is not a field of this schema and the document",
                         "pass the key of a sub-document the schema and the document both have")
    if not args.out:
        return Result(filled_doc)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(filled_doc, fh, indent=1, ensure_ascii=False)
    return Result({"file": args.out, "filled": len(filled), "paths": filled[:100]})


def cmd_schema_preview(args) -> Result:
    preview = connect(args).schema_preview_xlsx(args.file)
    schemas = preview if isinstance(preview, list) else (preview or {}).get("schemas") or []
    if not schemas:
        raise GuardianError(
            f"{args.file} previewed without producing a single schema",
            0,
            preview,
            hint="the workbook's header block is the usual cause: it needs the "
            "schema name, description and type above the table of fields "
            "(compare a sheet from `gdn schema template`)",
        )
    # Guardian answers 200 for a workbook it found errors in, and lists them
    # beside the schemas. A preview exists to gate the import, so an error
    # (not a warning) fails the command the way `policy validate` does.
    errors = [e for e in ((preview or {}).get("errors") or []) if isinstance(preview, dict)
              and isinstance(e, dict) and (e.get("type") or "error") == "error"]
    if errors:
        first = errors[0]
        where = "the workbook"
        if first.get("worksheet"):
            where = f"sheet {first['worksheet']!r}" + (f", row {first['row']}" if first.get("row") else "")
        print(f"gdn: {args.file} has {len(errors)} error(s). The first, in {where}: "
              f"{first.get('text') or first.get('message')}", file=sys.stderr)
        print("  → every error is listed under `errors` in the output; fix them before `gdn schema import`",
              file=sys.stderr)
        return Result(preview, EXIT_FAILED)
    return Result(preview)


def cmd_schema_import(args) -> Result:
    client = connect(args)
    if args.dry_run:
        return cmd_schema_preview(args)
    topic = _resolve_topic(client, args, required=True)
    # Read the workbook before anything else, so a missing or unreadable file
    # is reported as the local mistake it is rather than as a failed import.
    from .client import read_file

    read_file(args.file, "workbook")

    # Guardian sometimes answers 500 from this route after the schema has in
    # fact been created, because a follow-up read of the staged file fails.
    # Reporting the raw error would be wrong, so the topic is read back and the
    # outcome reported on what is actually there.
    before = _schema_iris(client, topic)
    error = ""
    try:
        client.schema_import_xlsx(topic, args.file)
    except UsageError:
        raise
    except GuardianError as exc:
        error = str(exc)

    after = _schema_iris(client, topic)
    created = sorted(x for x in (after - before) if x)
    if created:
        return Result(
            {"topicId": topic, "imported": len(created), "schemas": created, "warning": error}
        )
    raise GuardianError(
        error or "the import produced no new schema in this topic",
        0,
        hint="run `gdn schema preview` on the workbook; a header block that does "
        "not parse imports zero schemas and still answers 200",
    )


def _schema_iris(client: Guardian, topic: Optional[str]) -> set:
    """Every schema iri in a topic.

    Paged to the end deliberately. Reading only the first page made a new
    schema invisible on any topic holding more than a page of them, and the
    import then reported failure for work that had succeeded.
    """
    items = client.schemas(topic)
    return {s.get("iri") or s.get("id") for s in items if isinstance(s, dict)}


def cmd_schema_export(args) -> Result:
    blob, suggested = connect(args).schema_export_xlsx(args.schema_id)
    out = args.out or suggested or f"{_safe_name(args.schema_id)}.xlsx"
    _write_file(out, blob)
    return Result({"schemaId": args.schema_id, "file": out, "bytes": len(blob)})


def cmd_schema_template(args) -> Result:
    blob, suggested = connect(args).schema_template()
    out = args.out or suggested or "schema-template.xlsx"
    _write_file(out, blob)
    return Result({"file": out, "bytes": len(blob)})


def cmd_schema_publish(args) -> Result:
    return Result(connect(args).schema_publish(args.schema_id, args.version))


def cmd_schema_delete(args) -> Result:
    _confirm(args, f"schema {args.schema_id}")
    return Result({"schemaId": args.schema_id, "deleted": connect(args).schema_delete(args.schema_id)})


# --------------------------------------------------------------------------
# policies
# --------------------------------------------------------------------------


def cmd_policy_list(args) -> Result:
    return Result(connect(args).policies(limit=args.limit))


def cmd_policy_show(args) -> Result:
    return Result(require(connect(args).policy(args.policy_id), f"policy {args.policy_id}"))


def cmd_policy_create(args) -> Result:
    return Result(connect(args).policy_create(args.name, args.description, args.role or None))


def cmd_policy_import(args) -> Result:
    client = connect(args)
    before = _policy_ids(client)
    tools = {}
    for pair in args.tool or []:
        old, _, new = pair.partition("=")
        if not _ or not old.strip() or not new.strip():
            raise UsageError(
                f"--tool {pair!r} is not oldMessageId=newMessageId",
                "`gdn policy preview <bundle>` lists the message ids the bundle needs",
            )
        tools[old.strip()] = new.strip()

    try:
        if args.file.lower().endswith((".xlsx", ".xlsm")):
            result = client.policy_import_xlsx(args.file)
        elif tools:
            result = client.policy_import_with_tools(args.file, tools)
        else:
            result = client.policy_import_file(args.file)
    except GuardianError as exc:
        raise _explain_import_failure(client, args.file, exc) from exc
    return Result(_imported(result, args.file, before))


def _explain_import_failure(client: Guardian, path: str, exc: GuardianError) -> GuardianError:
    """Name the unresolvable tool when that is what stopped the import.

    A bundle carries its tools as Hedera message ids, and Guardian's own error
    for a tool it cannot fetch says nothing about tools. Re-previewing costs one
    request and turns the failure into a list of what to publish first.
    """
    try:
        unavailable = [t for t in _tool_report(client, client.policy_import_preview(path)) if not t["available"]]
    except GuardianError:
        return exc
    if not unavailable:
        return exc
    listing = "; ".join(f"{t['name'] or 'unnamed'} ({t['messageId']})" for t in unavailable)
    return GuardianError(
        f"{exc}",
        exc.status,
        exc.body,
        hint=f"this bundle references {len(unavailable)} tool(s) this instance cannot "
        f"resolve: {listing}. A policy references tools by Hedera message id, and only "
        "a published tool can be referenced. Either import and publish the tool here "
        "first (`gdn tool import --message <id>`, then publish it in the Guardian UI "
        "or with `gdn raw PUT /tools/<toolId>/publish --data '{\"toolVersion\": \"1.0.0\"}'`), "
        "or remap the reference with `gdn policy import <bundle> --tool <oldId>=<localId>`",
    )


def cmd_policy_import_message(args) -> Result:
    client = connect(args)
    before = _policy_ids(client)
    try:
        result = client.policy_import_message(args.message_id)
    except GuardianError as exc:
        # Importing by message id needs two things: the Hedera message, and the
        # policy file it points at on IPFS. An instance that can write to IPFS
        # but not read it back fails here with a server-side null, and nothing
        # in that message suggests where to look.
        if exc.status >= 500:
            raise GuardianError(
                f"could not import {args.message_id}: {exc}",
                exc.status,
                exc.body,
                hint="the Hedera message may be fine while the file it points at "
                "is unreadable. Check the CID from the message with "
                "`gdn raw GET /ipfs/file/<cid>`; if a public gateway serves it and "
                "the instance does not, the instance's IPFS provider is the fault",
            ) from exc
        raise
    return Result(_imported(result, args.message_id, before))


def _policy_ids(client: Guardian) -> set:
    """Every policy id the account can see right now."""
    try:
        return {p.get("id") for p in (client.policies() or []) if isinstance(p, dict)}
    except GuardianError:
        return set()


def _imported(result: Any, source: str, before: Optional[set] = None) -> Any:
    """Report what the import produced, and refuse to call nothing a success.

    Both import routes answer with the account's whole policy catalogue rather
    than the policy just imported, so counting the response calls every policy
    on the instance a new one. The ids present beforehand are subtracted to
    leave what actually arrived.
    """
    policies = result if isinstance(result, list) else _rows(result)
    rows = [p for p in policies if isinstance(p, dict) and (p.get("id") or p.get("_id"))]
    fresh = [p for p in rows if (p.get("id") or p.get("_id")) not in (before or set())]
    # If nothing looks new, the route answered with only the import — trust it
    # rather than reporting a success as a failure.
    made = [
        {
            "id": p.get("id") or p.get("_id"),
            "name": p.get("name"),
            "status": p.get("status"),
            "topicId": p.get("topicId"),
            "version": p.get("version"),
        }
        for p in (fresh if fresh else rows if before is None else fresh)
    ]
    if not made:
        raise GuardianError(
            f"importing {source} produced no policy",
            0,
            result,
            hint="check the bundle with `gdn policy preview <file>` first; a "
            "bundle referencing a tool the instance does not hold imports nothing",
        )
    return {"imported": len(made), "policies": made}


def cmd_policy_update(args) -> Result:
    """Replace a policy's configuration from a file.

    The route overwrites name, version, description, roles and config from the
    body, so a partial document silently blanks whatever it omits. The stored
    policy is read first and the file merged over it.
    """
    client = connect(args)
    config = _read_json(args.file)
    if not isinstance(config, dict):
        raise UsageError(f"{args.file} is not a policy object", "expected a JSON object")
    current = client.policy(args.policy_id) or {}
    merged = {**current, **config}
    if not merged.get("config"):
        raise UsageError(
            f"{args.file} has no `config` and the policy has none either",
            "a policy configuration is the block tree under the `config` key",
        )
    return Result(require(client.policy_update(args.policy_id, merged), "the updated policy"))


def _tool_report(client: Guardian, preview: Any) -> List[Dict[str, Any]]:
    """For each tool a bundle needs, whether this instance can resolve it.

    A bundle references its tools by Hedera message id rather than embedding
    them, so an import is only as portable as the instance's ability to fetch
    those tools. Checking up front turns a failed import into a list of what to
    do first.
    """
    tools = (preview or {}).get("tools") if isinstance(preview, dict) else None
    report = []
    for tool in tools or []:
        if not isinstance(tool, dict):
            continue
        message_id = tool.get("messageId") or tool.get("oldMessageId") or ""
        entry = {
            "name": tool.get("name", ""),
            "messageId": message_id,
            "available": False,
        }
        if message_id:
            try:
                entry["available"] = client.tool_check(message_id)
            except GuardianError as exc:
                entry["available"] = False
                entry["error"] = str(exc)
        report.append(entry)
    return report


def cmd_policy_preview(args) -> Result:
    client = connect(args)
    preview = require(client.policy_import_preview(args.file), "the preview")
    policy = (preview or {}).get("policy") or {}
    tools = _tool_report(client, preview)
    summary = {
        "name": policy.get("name"),
        "version": policy.get("version"),
        "schemas": len((preview or {}).get("schemas") or []),
        "tokens": len((preview or {}).get("tokens") or []),
        "artifacts": len((preview or {}).get("artifacts") or []),
        "tools": tools,
        "toolsUnavailable": [t["messageId"] for t in tools if not t["available"]],
    }
    if args.full:
        summary["preview"] = preview
    if summary["toolsUnavailable"]:
        # Not an error — the import can still be pointed at local equivalents —
        # but it is the thing that will otherwise fail, so it is said plainly.
        print(
            "gdn: this bundle needs "
            f"{len(summary['toolsUnavailable'])} tool(s) this instance cannot resolve; "
            "import them first, or remap with `gdn policy import --tool old=new`",
            file=sys.stderr,
        )
    return Result(summary)


POLICY_ID = re.compile(r"^[0-9a-f]{24}$")


def cmd_policy_validate(args) -> Result:
    """Validate a policy configuration, and exit non-zero when it is invalid.

    The verdict is at `results.isValid`, not at the top level. Reading the top
    level found nothing, defaulted to valid, and exited 0 for every policy ever
    passed to it — including ones the same response listed errors for.

    The argument is a config file, or the id of a policy already on the
    instance. Validating what is actually deployed is the common case, and
    exporting the config by hand first was the only way to reach it.
    """
    target = args.file
    client = connect(args)
    if not os.path.exists(target) and POLICY_ID.match(target.strip()):
        config = require(client.policy(target.strip()), f"policy {target}")
    else:
        config = _read_json(target)
    result = client.policy_validate(config) or {}
    results = result.get("results") if isinstance(result.get("results"), dict) else result
    valid = results.get("isValid")
    if valid is None:
        raise GuardianError(
            "the instance answered the validation without a verdict",
            0,
            result,
            hint="expected `results.isValid`; this Guardian version may report it "
            "elsewhere. Inspect the raw answer with `gdn raw POST /policies/validate "
            f"--data {args.file}`",
        )
    summary = {
        "isValid": bool(valid),
        "errors": results.get("errors") or [],
        "warnings": _tally(results.get("warnings")),
        "blocks": len(results.get("blocks") or []),
        "tools": len(results.get("tools") or []),
        "modules": len(results.get("modules") or []),
    }
    if args.full:
        summary["results"] = results
    return Result(summary, 0 if valid else EXIT_FAILED)


def _tally(messages: Any) -> Any:
    """Collapse repeated messages to message-and-count.

    A 259 block policy produces two hundred identical "no inbound links"
    warnings. Printed one per line they bury the errors that matter; counted,
    they take one line each and lose nothing.
    """
    if not isinstance(messages, list) or not messages:
        return []
    counts: Dict[str, int] = {}
    for message in messages:
        counts[str(message)] = counts.get(str(message), 0) + 1
    return [
        {"count": n, "message": m}
        for m, n in sorted(counts.items(), key=lambda kv: -kv[1])
    ]


def cmd_policy_delete(args) -> Result:
    _confirm(args, f"policy {args.policy_id}")
    client = connect(args)
    # Only a draft can be deleted. Checking here costs one read and replaces
    # "Policy is not in draft status", eighty seconds into an async task, with
    # an immediate answer that names the alternative.
    status = (client.policy(args.policy_id) or {}).get("status") or "unknown"
    if status not in ("DRAFT", "DEMO"):
        raise UsageError(
            f"only a draft policy can be deleted, and this one is {status}",
            "a published policy is permanent — its Hedera messages cannot be "
            "withdrawn. `gdn policy discontinue <policyId> --yes` retires it "
            "instead. A dry run returns to draft with `gdn policy draft`",
        )
    return Result(client.policy_delete(args.policy_id, wait=not args.no_wait))


def cmd_policy_export(args) -> Result:
    client = connect(args)
    if args.xlsx:
        blob, suggested = client.policy_export_xlsx(args.policy_id)
        default = f"{_safe_name(args.policy_id)}.xlsx"
    else:
        blob, suggested = client.policy_export(args.policy_id)
        default = f"{_safe_name(args.policy_id)}.policy"
    out = args.out or suggested or default
    _write_file(out, blob)
    return Result({"policyId": args.policy_id, "file": out, "bytes": len(blob)})


def cmd_policy_fingerprint(args) -> Result:
    """Is the live policy the bundle I think it is? Content comparison, IRIs normalised.

    Exit 0 when every block and schema matches, 1 when they differ, 2 when the
    bundle cannot be read. Guardian re-issues every schema IRI and block id on
    import, so a byte comparison of an export always differs; this compares
    blocks by tag and schemas by name, with IRIs rewritten to schema names.
    """
    import zipfile
    from . import fingerprint as fp

    if not os.path.exists(args.bundle):
        raise UsageError(f"no such bundle: {args.bundle}",
                         "pass a .policy file or an unzipped bundle directory")
    try:
        local = fp.fingerprint(*fp.load(args.bundle))
    except (ValueError, OSError, KeyError, zipfile.BadZipFile, json.JSONDecodeError) as exc:
        raise UsageError(f"{args.bundle} is not a policy bundle ({exc})",
                         "pass a .policy file, or a directory holding policy.json and schemas/") from exc
    client = connect(args)
    blob, _ = client.policy_export(args.policy_id)
    if not blob:
        raise GuardianError(f"policy {args.policy_id} exported nothing", 0, None,
                            "`gdn policy show` it; only the owner can export a policy", EXIT_FAILED)
    live = fp.fingerprint(*fp.load(blob))
    result = {"policyId": args.policy_id, "livePolicy": live["name"], "bundle": args.bundle,
              "bundlePolicy": local["name"], **fp.compare(live, local)}
    for d in result.get("bundleConditionsDroppedOnImport") or []:
        print(f"gdn: warning: {d['schema']}: condition on '{d['condition']}' {d['why']} "
              f"(fields: {d.get('fields') or '-'})", file=sys.stderr)
    if not result["match"]:
        b, sc = result["blocks"], result["schemas"]
        print(f"gdn: policy {args.policy_id} differs from {args.bundle}: "
              f"{len(b['changed'])} block(s) changed, {len(b['onlyLive']) + len(b['onlyBundle'])} added/removed; "
              f"{len(sc['changed'])} schema(s) changed, {len(sc['onlyLive']) + len(sc['onlyBundle'])} added/removed",
              file=sys.stderr)
        return Result(result, EXIT_FAILED)
    return Result(result)


def cmd_policy_dry_run(args) -> Result:
    """Switch a policy into dry run, and say so only if it went.

    `PUT /policies/{id}/dry-run` answers 200 with `isValid: false` when it
    refuses, leaving the policy in draft. Every later dry-run call then fails
    with "Policy is not in Dry Run", several steps away from the cause.

    A policy already in dry run is the state the caller asked for, so it is a
    success that changed nothing (`"changed": false`), not an error. Guardian
    answers that PUT with a 500 "Policy already in Dry Run", which gdn reported
    as a server fault; every lifecycle script had to catch it (a VM0048 lifecycle script,
    28 Nov 2026). Restarting the dry run is a separate, explicit command.
    """
    client = connect(args)
    before = (client.policy(args.policy_id) or {}).get("status")
    if before == "DRY-RUN":
        print(f"gdn: policy {args.policy_id} is already in dry run; nothing changed "
              "(`gdn policy restart` resets its state)", file=sys.stderr)
        return Result({"policyId": args.policy_id, "status": before, "changed": False})
    try:
        result = client.dry_run(args.policy_id) or {}
    except GuardianError as exc:
        # another caller switched it between the read and the PUT
        if "already in Dry Run" in str(exc):
            return Result({"policyId": args.policy_id, "status": "DRY-RUN", "changed": False})
        raise
    if result.get("isValid") is False:
        errors = ((result.get("errors") or {}).get("errors")) or []
        raise GuardianError(
            "the policy is not valid, so it stayed in draft: "
            + ("; ".join(str(e) for e in errors[:5]) or "no reason given"),
            0,
            result,
            hint="fix the configuration and try again; `gdn policy validate` on "
            "the exported config lists every error at once",
        )
    status = (client.policy(args.policy_id) or {}).get("status")
    if status != "DRY-RUN":
        raise GuardianError(
            f"the call was accepted but the policy is {status}, not DRY-RUN",
            0,
            result,
            hint="this happens when the policy failed to compile; check the "
            "policy-service log on the instance",
        )
    return Result({"policyId": args.policy_id, "status": status, "changed": True})


def cmd_policy_draft(args) -> Result:
    client = connect(args)
    client.draft(args.policy_id)
    return Result({"policyId": args.policy_id, "status": (client.policy(args.policy_id) or {}).get("status")})


def cmd_policy_publish(args) -> Result:
    """Publish a policy to Hedera, and say so only if it actually published.

    The publish task answers 200 with `isValid: false` when the policy fails
    validation, and leaves it in draft — the same shape dry run uses to refuse.
    Reporting that as a success is worse here than anywhere else, because the
    caller's next step assumes a policy on Hedera that does not exist.
    """
    _confirm(args, f"publishing policy {args.policy_id} to Hedera (this spends HBAR and cannot be undone)")
    client = connect(args)
    result = client.policy_publish(args.policy_id, args.version, wait=not args.no_wait)
    if args.no_wait:
        return Result(result)

    if isinstance(result, dict) and result.get("isValid") is False:
        errors = ((result.get("errors") or {}).get("errors")) or []
        raise GuardianError(
            "the policy is not valid, so it stayed in draft and nothing reached Hedera: "
            + ("; ".join(str(e) for e in errors[:5]) or "no reason given"),
            0,
            result,
            hint="`gdn policy validate` on the exported config lists every error at once",
        )

    policy = client.policy(args.policy_id) or {}
    status = policy.get("status")
    # Guardian's published state is PUBLISH, not PUBLISHED. Both are accepted
    # here so a rename upstream does not turn a success into a false alarm.
    if status not in ("PUBLISH", "PUBLISHED"):
        raise GuardianError(
            f"the publish call was accepted but the policy is {status}",
            0,
            result,
            hint="nothing was written to Hedera. The instance log for "
            "guardian-service will say why the publish stopped",
        )
    return Result(
        {
            "policyId": args.policy_id,
            "status": status,
            "version": policy.get("version"),
            "messageId": policy.get("messageId"),
            "topicId": policy.get("topicId"),
            "instanceTopicId": policy.get("instanceTopicId"),
        }
    )


def cmd_policy_discontinue(args) -> Result:
    _confirm(args, f"discontinuing policy {args.policy_id}")
    return Result(connect(args).policy_discontinue(args.policy_id, args.date))


def cmd_policy_artifacts(args) -> Result:
    return Result(_running(connect(args), args.policy_id, "dry run artifacts").artifacts(args.policy_id))


def cmd_policy_transactions(args) -> Result:
    return Result(_running(connect(args), args.policy_id, "dry run transactions").transactions(args.policy_id))


def cmd_policy_documents(args) -> Result:
    return Result(
        _running(connect(args), args.policy_id, "reading documents").policy_documents(args.policy_id, args.type, args.include, args.limit)
    )


def cmd_policy_navigation(args) -> Result:
    return Result(_running(connect(args), args.policy_id, "navigation").policy_navigation(args.policy_id))


def cmd_policy_groups(args) -> Result:
    return Result(_running(connect(args), args.policy_id, "role groups").policy_groups(args.policy_id))


def cmd_policy_tokens(args) -> Result:
    return Result(connect(args).policy_tokens(args.policy_id))


def cmd_policy_restart(args) -> Result:
    return Result(_running(connect(args), args.policy_id, "restarting the dry run").restart(args.policy_id))


def cmd_policy_categories(args) -> Result:
    return Result(connect(args).methodology_categories())


# --------------------------------------------------------------------------
# virtual users
# --------------------------------------------------------------------------


def cmd_user_create(args) -> Result:
    return Result(require(_running(connect(args), args.policy_id, "virtual users").virtual_user(args.policy_id), "the virtual user"))


def cmd_user_list(args) -> Result:
    return Result(_running(connect(args), args.policy_id, "virtual users").virtual_users(args.policy_id))


def cmd_user_login(args) -> Result:
    """Switch the active virtual user.

    Guardian's route takes a DID and answers 200 for a DID it does not know,
    leaving every user inactive. `gdn user list --table` prints id and username
    and not the DID, so the two values nearest to hand both failed silently.
    Anything that identifies the user is accepted here and resolved against the
    list -- including an unambiguous DID prefix, because a DID copied out of a
    table used to arrive truncated -- and the switch is confirmed before
    returning.
    """
    client = _running(connect(args), args.policy_id, "virtual users")
    wanted = str(args.did).strip()
    users = client.virtual_users(args.policy_id) or []
    match = next(
        (u for u in users
         if wanted in (u.get("did"), u.get("id"), u.get("_id"), u.get("username"))),
        None,
    )
    if match is None and len(wanted) > 12:
        # A DID copied out of a narrow table arrives truncated. One unambiguous
        # prefix is still an identification; two is not.
        prefixed = [u for u in users if str(u.get("did") or "").startswith(wanted)]
        if len(prefixed) == 1:
            match = prefixed[0]
        elif len(prefixed) > 1:
            raise UsageError(
                f"{wanted!r} matches {len(prefixed)} virtual users",
                "pass the username, or the full DID",
            )
    if match is None:
        known = ", ".join(str(u.get("username") or u.get("id")) for u in users) or "none"
        raise UsageError(
            f"no virtual user matches {wanted!r} in policy {args.policy_id}",
            f"name one of: {known}. `gdn user create <policyId>` adds another",
        )
    result = client.virtual_login(args.policy_id, match.get("did"))
    active = [u for u in (result or []) if u.get("active")]
    if not active:
        raise GuardianError(
            f"Guardian accepted the switch to {match.get('username') or wanted!r} "
            "but left every virtual user inactive",
            0,
            result,
            hint="the instance may have restarted the dry run; `gdn policy dry-run "
            f"{args.policy_id}` and try again",
        )
    return Result(result)


def cmd_user_role(args) -> Result:
    """Put the active virtual user into a policy role.

    POST /policies/{id}/groups is the multi-group registration route. On a
    policy whose roles come from a policyRolesBlock it accepts the call, returns
    {}, and assigns nothing -- which reads as success and leaves the workflow
    exactly where it was. Drive the roles block instead, and check that the role
    took rather than trusting the response.
    """
    client = _running(connect(args), args.policy_id, "assigning a role")

    # Guardian answers 503 "Block Unavailable" for a few seconds after a virtual
    # user is created, while it builds that user's view. Nothing has been
    # written, so waiting is the whole fix; making the caller retry by hand is
    # just passing on a delay we can absorb.
    for attempt in range(6):
        try:
            roles_tag, roles_state = _roles_block(client, args.policy_id)
            break
        except GuardianError as exc:
            if exc.status != 503 or attempt == 5:
                raise
            time.sleep(2)
    if roles_tag is None:
        # The roles block disappears once the active user holds a role, so this
        # is usually "already assigned" rather than "policy has no roles". Saying
        # "assigned" either way is how the old version reported a no-op as done.
        raise UsageError(
            "this policy is not offering a role to the active virtual user",
            "the user most likely already holds one — `gdn user list <policyId>` "
            "shows who is active, and `gdn user create <policyId>` adds a fresh "
            "user who can still choose",
        )
    else:
        offered = list(roles_state.get("roles") or [])
        if offered and args.role not in offered:
            raise UsageError(
                f"this policy has no role {args.role!r}",
                "it offers: " + ", ".join(offered),
            )
        # The retry above covers the read. The write needs it too, and needs
        # more than a retry: Guardian can answer this POST 503 "Block
        # Unavailable" and still assign the role. Failing here reported a
        # completed assignment as an error. So on a 503 fall through to the
        # verification below and let the policy's own state settle it.
        for attempt in range(6):
            try:
                client.send_to_tag(args.policy_id, roles_tag, {"role": args.role})
                break
            except GuardianError as exc:
                if exc.status != 503:
                    raise
                if attempt == 5:
                    break
                time.sleep(2)

    # Guardian answers the role request asynchronously; the block disappearing
    # from the user's view is what tells us it took.
    for _ in range(10):
        time.sleep(1)
        try:
            after = client.block_state_by_tag(args.policy_id, roles_tag) if roles_tag else None
        except GuardianError as exc:
            # 503 "Block Unavailable" HERE means the roles block is no longer
            # visible to this user -- which is exactly what taking a role does.
            # Letting it escape reported a completed assignment as a failure,
            # from gdn's own verification read rather than from the write.
            if exc.status == 503:
                break
            raise
        if after is None or not (after.get("roles") or []):
            break
        if (after.get("groups") or after.get("groupMap")):
            break
    else:
        raise GuardianError(
            f"the role {args.role!r} was requested but the policy still offers it\n"
            "  \u2192 the policy may require the registry to approve the role first; "
            "`gdn block show <policyId> <rolesBlockTag>` shows the current state"
        )
    return Result({"policyId": args.policy_id, "role": args.role, "assigned": True,
                   "via": roles_tag or "/policies/{id}/groups"})


def _roles_block(client: Guardian, policy_id: str):
    """The policy's policyRolesBlock, as (tag, state), or (None, {}).

    Two calls, not one per tag: the tree carries id and blockType, the tag map
    carries tag and id. Probing every tag's state costs one request each, which
    on a policy with a couple of hundred blocks is minutes.
    """
    tree = client.block_tree(policy_id)
    target_id = None

    def walk(node):
        nonlocal target_id
        if target_id or not isinstance(node, dict):
            return
        if node.get("blockType") == "policyRolesBlock" and node.get("id"):
            target_id = node["id"]
            return
        for child in (node.get("blocks") or []):
            walk(child)

    walk(tree)
    if not target_id:
        return None, {}
    tags = client.tag_block_map(policy_id) or {}
    tag = next((t for t, bid in tags.items() if bid == target_id), None)
    if not tag:
        return None, {}
    try:
        state = client.block_state_by_tag(policy_id, tag)
    except GuardianError:
        state = {}
    return tag, (state if isinstance(state, dict) else {})


# --------------------------------------------------------------------------
# blocks
# --------------------------------------------------------------------------


def cmd_block_about(args) -> Result:
    catalogue = require(connect(args).blocks_about(), "the block catalogue")
    if args.block_type:
        entry = catalogue.get(args.block_type) if isinstance(catalogue, dict) else None
        if entry is None:
            near = sorted(
                k for k in (catalogue or {}) if args.block_type.lower() in str(k).lower()
            )
            raise UsageError(
                f"this instance has no block type {args.block_type!r}",
                ("did you mean: " + ", ".join(near[:8])) if near else
                "run `gdn block about` with no argument to list every block type",
            )
        return Result({args.block_type: entry})
    if args.names:
        return Result(sorted(catalogue)) if isinstance(catalogue, dict) else Result(catalogue)
    return Result(catalogue)


def _running(client: Guardian, policy_id: str, what: str) -> Guardian:
    """Refuse a request that needs a policy Guardian has actually loaded.

    Block state, virtual users, savepoints and recordings are served by the
    running policy instance, not by the stored configuration. A draft has no
    instance, so these routes answer 500 "Policy does not exist" — or, for the
    block tree, do not answer at all and hang until the deadline. One cheap
    read up front turns a sixty second wait into an accurate sentence.
    """
    status = (client.policy(policy_id) or {}).get("status") or "unknown"
    if status in ("DRAFT", "DISCONTINUED"):
        raise UsageError(
            f"{what} needs a running policy, and this one is {status}",
            "put it into dry run first with `gdn policy dry-run <policyId>`, or "
            "publish it. Guardian serves these routes from the running instance, "
            "and a draft has none",
        )
    return client


def cmd_block_tree(args) -> Result:
    client = _running(connect(args), args.policy_id, "the block tree")
    return Result(require(client.block_tree(args.policy_id), "the block tree"))


def cmd_block_map(args) -> Result:
    client = _running(connect(args), args.policy_id, "the tag map")
    return Result(
        require(
            client.tag_block_map(args.policy_id),
            "the tag to block map",
            "a policy with no tagged blocks has nothing to map; check it is in "
            "dry run or published",
        )
    )


def cmd_block_show(args) -> Result:
    client = _running(connect(args), args.policy_id, "block state")
    block = client.block_by_tag(args.policy_id, args.tag) or {}
    block_id = block.get("id")
    if not block_id:
        raise GuardianError(
            f"no block is tagged {args.tag!r} in this policy",
            0,
            block,
            hint="`gdn block map <policyId>` lists every tag the policy defines",
        )
    return Result({"tag": args.tag, "id": block_id, "state": client.block_state(args.policy_id, block_id)})


def cmd_block_send(args) -> Result:
    document = _read_json(args.file)
    client = _running(connect(args), args.policy_id, "submitting a document")
    return Result(client.send_to_tag(args.policy_id, args.tag, document))


def cmd_block_history(args) -> Result:
    return Result(_running(connect(args), args.policy_id, "block history").block_history(args.policy_id, args.tag))


def cmd_block_external(args) -> Result:
    return Result(_running(connect(args), args.policy_id, "external data").external_data(args.policy_id, args.tag, _read_json(args.file)))


# --------------------------------------------------------------------------
# savepoints
# --------------------------------------------------------------------------


def cmd_savepoint_list(args) -> Result:
    return Result(_running(connect(args), args.policy_id, "savepoints").savepoints(args.policy_id))


def cmd_savepoint_create(args) -> Result:
    client = _running(connect(args), args.policy_id, "savepoints")
    return Result(require(client.savepoint_create(args.policy_id, args.name, args.path), "the savepoint"))


def cmd_savepoint_rename(args) -> Result:
    client = _running(connect(args), args.policy_id, "savepoints")
    return Result(client.savepoint_rename(args.policy_id, args.savepoint_id, args.name))


def cmd_savepoint_restore(args) -> Result:
    return Result(_running(connect(args), args.policy_id, "savepoints").savepoint_restore(args.policy_id, args.savepoint_id))


def cmd_savepoint_delete(args) -> Result:
    _confirm(args, f"savepoint {args.savepoint_id}")
    return Result(connect(args).savepoint_delete(args.policy_id, [args.savepoint_id], args.force))


# --------------------------------------------------------------------------
# recording and replay
# --------------------------------------------------------------------------


def cmd_record_status(args) -> Result:
    return Result(_running(connect(args), args.policy_id, "recording").record_status(args.policy_id))


def cmd_record_start(args) -> Result:
    return Result(_running(connect(args), args.policy_id, "recording").record_start(args.policy_id))


def cmd_record_stop(args) -> Result:
    blob, suggested = connect(args).record_stop(args.policy_id)
    out = args.out or suggested or f"{_safe_name(args.policy_id)}.record"
    _write_file(out, blob)
    return Result({"policyId": args.policy_id, "file": out, "bytes": len(blob)})


def cmd_record_actions(args) -> Result:
    return Result(connect(args).record_actions(args.policy_id))


def cmd_replay_start(args) -> Result:
    return Result(connect(args).replay_start(args.policy_id, args.file))


def cmd_replay_stop(args) -> Result:
    return Result(connect(args).replay_stop(args.policy_id))


def cmd_replay_results(args) -> Result:
    return Result(connect(args).replay_results(args.policy_id))


def cmd_replay_details(args) -> Result:
    return Result(connect(args).replay_details(args.policy_id))


# --------------------------------------------------------------------------
# recorded tests
# --------------------------------------------------------------------------


def cmd_test_list(args) -> Result:
    return Result(connect(args).tests(args.policy_id))


def cmd_test_add(args) -> Result:
    return Result(connect(args).test_add(args.policy_id, args.file))


def cmd_test_start(args) -> Result:
    return Result(connect(args).test_start(args.policy_id, args.test_id))


def cmd_test_stop(args) -> Result:
    return Result(connect(args).test_stop(args.policy_id, args.test_id))


def cmd_test_delete(args) -> Result:
    _confirm(args, f"test {args.test_id}")
    return Result(connect(args).test_delete(args.policy_id, args.test_id))


def cmd_test_details(args) -> Result:
    result = connect(args).test_details(args.policy_id, args.test_id)
    if not result:
        raise GuardianError(
            f"test {args.test_id} has no result",
            0,
            hint="it may not have been run; `gdn test start` first, and note that "
            "a run takes as long as the recorded session did",
        )
    status = str((result or {}).get("status") or "").lower()
    failed = status in ("failure", "failed", "error", "stopped")
    return Result(result, EXIT_FAILED if failed else 0)


# --------------------------------------------------------------------------
# tools, modules, artifacts, tokens
# --------------------------------------------------------------------------


def cmd_tool_list(args) -> Result:
    return Result(connect(args).tools(limit=args.limit))


def cmd_tool_show(args) -> Result:
    return Result(require(connect(args).tool(args.tool_id), f"tool {args.tool_id}"))


def cmd_tool_import(args) -> Result:
    client = connect(args)
    if args.message:
        return Result(require(client.tool_import_message(args.message), "the imported tool"))
    if not args.file:
        raise UsageError(
            "nothing to import",
            "pass a bundle path, or --message <hederaMessageId> to pull a published tool",
        )
    return Result(require(client.tool_import_file(args.file), "the imported tool"))


def cmd_tool_check(args) -> Result:
    client = connect(args)
    available = client.tool_check(args.message_id)
    out: Dict[str, Any] = {"messageId": args.message_id, "available": available}
    if available:
        try:
            preview = client.tool_preview_message(args.message_id) or {}
            tool = preview.get("tool") or preview
            out["name"] = tool.get("name")
            out["version"] = tool.get("version")
        except GuardianError as exc:
            out["warning"] = str(exc)
    return Result(out, 0 if available else EXIT_FAILED)


def cmd_tool_preview(args) -> Result:
    return Result(
        require(
            connect(args).tool_preview_message(args.message_id),
            f"the preview of tool {args.message_id}",
            "the Hedera message may be readable while the file it points at is "
            "not; check the instance's IPFS gateway",
        )
    )


def cmd_tool_export(args) -> Result:
    blob, suggested = connect(args).tool_export(args.tool_id)
    out = args.out or suggested or f"{_safe_name(args.tool_id)}.tool"
    _write_file(out, blob)
    return Result({"toolId": args.tool_id, "file": out, "bytes": len(blob)})


def cmd_tool_validate(args) -> Result:
    result = connect(args).tool_validate(_read_json(args.file)) or {}
    results = result.get("results") if isinstance(result.get("results"), dict) else result
    valid = bool(results.get("isValid"))
    return Result(results, 0 if valid else EXIT_FAILED)


def cmd_module_list(args) -> Result:
    return Result(connect(args).modules(limit=args.limit))


def cmd_module_show(args) -> Result:
    return Result(require(connect(args).module(args.uuid), f"module {args.uuid}"))


def cmd_module_import(args) -> Result:
    return Result(require(connect(args).module_import_file(args.file), "the imported module"))


def cmd_module_export(args) -> Result:
    blob, suggested = connect(args).module_export(args.uuid)
    out = args.out or suggested or f"{_safe_name(args.uuid)}.module"
    _write_file(out, blob)
    return Result({"uuid": args.uuid, "file": out, "bytes": len(blob)})


def cmd_artifact_list(args) -> Result:
    return Result(connect(args).policy_artifacts(args.policy))


def cmd_artifact_upload(args) -> Result:
    return Result(require(connect(args).artifact_upload(args.parent_id, args.file), "the upload"))


def cmd_artifact_delete(args) -> Result:
    _confirm(args, f"artifact {args.artifact_id}")
    return Result(connect(args).artifact_delete(args.artifact_id))


def cmd_token_list(args) -> Result:
    return Result(connect(args).tokens(limit=args.limit))


def cmd_token_show(args) -> Result:
    return Result(require(connect(args).token_info(args.token_id), f"token {args.token_id}"))


def cmd_task_show(args) -> Result:
    client = connect(args)
    if args.wait:
        return Result({"taskId": args.task_id, "result": client.wait_for_task(args.task_id, args.wait)})
    return Result(require(client.task(args.task_id), f"task {args.task_id}"))


def cmd_trustchain_list(args) -> Result:
    return Result(connect(args).trust_chains(limit=args.limit))


def cmd_trustchain_show(args) -> Result:
    return Result(require(connect(args).trust_chain(args.hash), f"trust chain {args.hash}"))


# --------------------------------------------------------------------------
# escape hatch
# --------------------------------------------------------------------------


# --------------------------------------------------------------------------
# payload
# --------------------------------------------------------------------------


def _keyed_arrays(node: Any) -> Dict[str, Dict[str, List[Any]]]:
    """Child arrays-of-objects of `node`, and the fields that identify a row in each.

    A field identifies a row when it is present in every element, scalar, and
    distinct across them.
    """
    out: Dict[str, Dict[str, List[Any]]] = {}
    arrays = {
        k: v for k, v in node.items()
        if isinstance(v, list) and v and all(isinstance(e, dict) for e in v)
    }
    for name, rows in arrays.items():
        common = set(rows[0])
        for row in rows[1:]:
            common &= set(row)
        for field in common:
            values = [row[field] for row in rows]
            if any(v is None or isinstance(v, (dict, list, bool)) for v in values):
                continue
            if len(set(values)) != len(values):
                continue
            out.setdefault(field, {})[name] = values
    return out


def _key_parity(payload: Any) -> List[Dict[str, Any]]:
    """Sibling arrays that share a row key but disagree on which rows exist.

    A registry that models one real table as several parallel arrays — one per
    file slot, one per parameter — joins them back together on a shared scalar
    key. Nothing in JSON Schema expresses that join, so an array short of a key
    value is well-formed, validates, and is only wrong once the far side merges:
    the missing row resolves to NaN and zeroes whatever it feeds.

    VM0048 is the worked case. Two of four GIS slots carried baseline validity
    period 1 only while the other two carried 1 and 2. Verra's calculate-err
    answered 200 with `isSuccess: true` and an EMPTY exception list, every
    intermediate computed, and only the aggregates came back 0. Supplying the two
    missing rows took Total VCUs from 0 to 34,480.
    """
    findings: List[Dict[str, Any]] = []

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for key, holders in _keyed_arrays(node).items():
                if len(holders) < 2:
                    continue
                sets = {n: set(v) for n, v in holders.items()}
                union = set().union(*sets.values())
                short = {n: sorted(union - s, key=_sortable) for n, s in sets.items() if s != union}
                if not short:
                    continue
                findings.append({
                    "path": path or ".",
                    "key": key,
                    "arrays": {n: sorted(s, key=_sortable) for n, s in sets.items()},
                    "short": short,
                    "agree": sorted(n for n, s in sets.items() if s == union),
                })
            for k, v in node.items():
                walk(v, (path + "." if path else "") + k)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, "%s[%d]" % (path, i))

    walk(payload, "")
    return findings


def _sortable(value: Any) -> Tuple[str, str]:
    return (type(value).__name__, str(value))


def _key_shape(payload: Any) -> Dict[Tuple[str, str], str]:
    """For every keyed sibling array, whether it spans its group's keys ("full") or not.

    Built from every keyed group, not only the ragged ones. Reading it off the
    findings alone left a reference whose arrays all line up with no shape at
    all, so every shortfall in the payload passed as "no regressions".
    """
    shape: Dict[Tuple[str, str], str] = {}

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, holders in _keyed_arrays(node).items():
                if len(holders) < 2:
                    continue
                union = set().union(*(set(v) for v in holders.values()))
                for name, values in holders.items():
                    shape[(name, key)] = "full" if set(values) == union else "short"
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(payload)
    return shape


def cmd_policy_lifecycle(args) -> Result:
    """Derive the run a policy expects, in order, from its own blocks.

    An end-to-end run is not "submit the forms". It is a sequence of forms, hand-offs
    and decisions across several roles, and the steps easiest to miss are the
    hand-offs -- because missing one is silent. A grid scoped with
    `onlyAssignDocuments` shows nothing until something writes `assignedTo`; skip the
    assign and the next role's screen is empty forever, with every call returning 200.

    So read the checklist off the policy rather than off memory. Nothing here is
    specific to a carbon workflow: roles come from `policyRoles`, steps from block
    types, and a button reports the label its own user sees.
    """
    client = connect(args)
    config = client.policy(args.policy_id) or {}
    roles = list(config.get("policyRoles") or [])

    KINDS = {
        "requestVcDocumentBlock": "form",
        "buttonBlockAddon": "button",
        "buttonBlock": "button",
        "interfaceActionBlock": "action",
        "mintDocumentBlock": "mint",
        "tokenActionBlock": "token",
        "reportBlock": "trust chain",
        "interfaceDocumentsSourceBlock": "grid",
        # A policy fed by machines has steps no human performs, and leaving them
        # out makes the derived run look complete when the entire data path is
        # missing. MECD v2.0 registers metered cooking devices and then receives
        # their readings as signed VCs: `externalDataBlock` is where every
        # measurement enters, and it appeared in none of the 40 steps this
        # command used to report. Someone driving the run off this checklist
        # would submit every form, mint nothing, and have no idea why.
        "externalDataBlock": "EXTERNAL",
        "aggregateDocumentBlock": "aggregate",
        "timerBlock": "timer",
        "revocationBlock": "revoke",
    }

    # Deliberately no schema-name lookup: on a large policy that is a paged fetch of
    # hundreds of schemas for cosmetic labels. The tag and IRI identify the step.

    steps: List[Dict[str, Any]] = []

    def walk(node, owner):
        if not isinstance(node, dict):
            return
        perms = [p for p in (node.get("permissions") or []) if p in roles or p == "OWNER"]
        here = perms[0] if perms else owner
        kind = KINDS.get(node.get("blockType"))
        tag = node.get("tag")
        if kind and tag:
            if kind == "action" and node.get("field") == "assignedTo":
                kind = "ASSIGN"
            if kind != "grid":
                # A button is a decision point; report the label its user actually
                # sees rather than guessing "approve"/"reject" from the tag. Tag
                # naming is a convention, and not every policy speaks English.
                step = {"role": here or "?", "step": kind, "tag": tag}
                # Only a button's `name` is a user-facing label; on an action block
                # the same key holds a JSON path into the document.
                if kind == "button" and node.get("name"):
                    step["label"] = node["name"]
                if node.get("schema"):
                    step["schema"] = node["schema"]
                # An external step is the only one whose "user" is a script, so
                # report what that script has to send. Without the policy tag and
                # the block tag the endpoint cannot be addressed at all, and both
                # live in the policy rather than anywhere a caller would guess.
                if kind == "EXTERNAL":
                    step["post_to"] = "POST /external"
                    step["body"] = {
                        "policyTag": config.get("policyTag"),
                        "ref": "<owner DID of the document to attach to>",
                        "owner": "<installer DID>",
                        "document": "<signed VC whose credentialSubject matches `schema`>",
                    }
                    step["note"] = ("Documents enter here without a UI. Nothing in the "
                                    "policy blocks a run that never posts one, so a "
                                    "lifecycle driven only through the forms mints "
                                    "against no measurements.")
                if kind == "timer":
                    step["period"] = node.get("period")
                    step["periodMask"] = node.get("periodMask")
                    step["periodInterval"] = node.get("periodInterval")
                    step["startDate"] = node.get("startDate")
                    step["endDate"] = node.get("endDate")
                steps.append(step)
        for value in node.values():
            if isinstance(value, list):
                for child in value:
                    walk(child, here)
            elif isinstance(value, dict):
                walk(value, here)

    walk(config.get("config") or config, None)

    order = {"OWNER": 0}
    for i, r in enumerate(roles, 1):
        order[r] = i
    steps.sort(key=lambda s: (order.get(s["role"], 99), s["step"] != "form"))

    assigns = [s for s in steps if s["step"] == "ASSIGN"]
    external = [s for s in steps if s["step"] == "EXTERNAL"]
    return Result({
        "policyId": args.policy_id,
        "roles": roles,
        "steps": steps,
        "assignments_required": len(assigns),
        "external_sources": len(external),
        "note": "Every ASSIGN is a required step. Missing one leaves the next role's "
                "grid empty with no error anywhere; on VM0048 assigning after the "
                "registry has approved the document does not take effect either. "
                "Do each assign as soon as the document is created."
                + (" This policy also takes documents from outside the UI: see the "
                   "EXTERNAL step(s). A run that drives only the forms never exercises "
                   "that path." if external else ""),
    })


def cmd_policy_visibility(args) -> Result:
    """Read every documents grid as every virtual user, and compare.

    Every other check reads a policy as one account, usually the Standard Registry,
    which sees everything. That is blind to the failure that matters most to a user:
    a role that cannot see its own documents. The block answers 200 with an empty
    list, which is indistinguishable from "nothing submitted yet".

    VM0048 shipped with the project proponent unable to see the validation and
    verification reports written about their own project -- registry 1 row, VVB 1
    row, proponent 0 -- and nothing in the API said so.

    Run it after a lifecycle has produced documents. Run it before, and every grid is
    legitimately empty, which proves nothing.

    Best run before the mint, or expect it to be slow: the block API returns each
    grid's full document payload and there is no count-only form, so a verifiable
    presentation carrying tens of thousands of NFT serials is transferred once per
    role just to measure its length.
    """
    client = _running(connect(args), args.policy_id, "reading grids as each role")

    users = client.virtual_users(args.policy_id) or []
    if not users:
        raise UsageError(
            "this policy has no virtual users",
            "`gdn user create <policyId>` adds one; a visibility comparison needs "
            "at least two roles",
        )
    active_before = next((u.get("username") for u in users if u.get("active")), None)

    # The per-user block tree only carries what that user can currently reach, so a
    # role with no visibility would contribute no grids and the comparison would
    # find nothing. Take the grid list from the policy config, which is the same for
    # everyone, and read each by tag.
    #
    # The axis matters. Comparing one grid across roles finds nothing: a role-scoped
    # policy gives each grid to exactly one role, so every other role reads "hidden"
    # and there is nothing to compare. The documents are what several roles share.
    # So group the grids by the SCHEMA their sources filter on -- the proponent's,
    # the VVB's and the registry's validation-report grids are three views of one
    # document family -- and compare row counts within that family.
    config = client.policy(args.policy_id) or {}
    grid_schemas: Dict[str, Set[str]] = {}
    grid_roles: Dict[str, List[str]] = {}

    def sources(node) -> Set[str]:
        found: Set[str] = set()
        stack = [node]
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                if cur.get("blockType") == "documentsSourceAddon" and cur.get("schema"):
                    found.add(str(cur["schema"]))
                stack.extend(v for v in cur.values() if isinstance(v, (dict, list)))
            elif isinstance(cur, list):
                stack.extend(v for v in cur if isinstance(v, (dict, list)))
        return found

    def walk(node):
        if isinstance(node, dict):
            if node.get("blockType") == "interfaceDocumentsSourceBlock" and node.get("tag"):
                grid_schemas[node["tag"]] = sources(node)
                grid_roles[node["tag"]] = list(node.get("permissions") or [])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(config)
    grids = sorted(grid_schemas)

    seen: Dict[str, Dict[str, Any]] = {}
    for user in users:
        name = user.get("username") or user.get("did")
        client.virtual_login(args.policy_id, user.get("did"))
        for tag in grids:
            row = seen.setdefault(tag, {})
            # Retries are off so an expected 503 does not cost two backoffs -- but a
            # status of 0 is no answer at all (a timeout on a grid carrying a large
            # mint, say), and that must not be recorded as if it were a reading.
            for attempt in (0, 1):
                try:
                    state = (client.block_state_by_tag(args.policy_id, tag, retry=False) or {})
                    data = state.get("data")
                    row[name] = len(data) if isinstance(data, list) else ("n/a" if data is None else 1)
                    break
                except GuardianError as exc:
                    # 403/503 here is the policy saying this role has no business
                    # seeing the block at all: a designed boundary, not a finding.
                    if exc.status in (403, 503):
                        row[name] = "hidden"
                        break
                    if exc.status == 0 and attempt == 0:
                        continue
                    row[name] = f"error {exc.status}"
                    break

    if active_before:
        for user in users:
            if user.get("username") == active_before:
                client.virtual_login(args.policy_id, user.get("did"))
                break

    names = [u.get("username") or u.get("did") for u in users]

    # Best row count any role gets for a grid; "hidden" everywhere means the grid
    # belongs to nobody who exists yet, which is not a finding.
    def best(tag):
        # Only real readings count. "error N" is the absence of an answer, and
        # folding it in as 0 would invent a blind role that was never observed.
        vals = [v for v in seen.get(tag, {}).values() if isinstance(v, int)]
        return max(vals) if vals else None

    by_schema: Dict[str, List[str]] = {}
    for tag, schemas in grid_schemas.items():
        for schema in schemas:
            by_schema.setdefault(schema, []).append(tag)

    asymmetric = []
    for schema, tags in sorted(by_schema.items()):
        counts = {t: best(t) for t in tags}
        live = {t: c for t, c in counts.items() if c is not None}
        if len(live) < 2:
            continue
        if any(c > 0 for c in live.values()) and any(c == 0 for c in live.values()):
            asymmetric.append({
                "schema": schema,
                "sees": {t: live[t] for t in sorted(live) if live[t] > 0},
                "blind": {t: 0 for t in sorted(live) if live[t] == 0},
                "roles": {t: grid_roles.get(t) for t in sorted(live)},
            })

    return Result(
        {
            "policyId": args.policy_id,
            "roles": names,
            "grids": len(grids),
            "document_families": len(by_schema),
            "asymmetric": asymmetric,
            "all": [{"grid": t, **c} for t, c in sorted(seen.items())] if args.all else None,
        },
        code=1 if asymmetric else 0,
    )


def cmd_payload_keys(args) -> Result:
    """Report keyed sibling arrays whose rows do not line up.

    Field-level parity says every field exists. It does not say the rows line up,
    and a ragged join is the failure a registry reports as success. Reference-free
    the check is noisy, because a model legitimately has arrays that do not span
    every key — pass `--reference` (a payload known to calculate) and only the
    genuine regressions survive.
    """
    payload = _read_json(args.payload)
    findings = _key_parity(payload)

    if not args.reference:
        return Result({
            "payload": args.payload,
            "mode": "standalone",
            "note": "pass --reference <payload known to calculate> to cut this to regressions",
            "ragged": findings,
        }, code=0)

    reference = _read_json(args.reference)
    ours, theirs = _key_shape(payload), _key_shape(reference)
    detail = {(f["key"], n): f for f in findings for n in f["short"]}
    regressions = []
    for (name, key), state in sorted(ours.items()):
        if state != "short" or theirs.get((name, key)) != "full":
            continue
        found = detail.get((key, name), {})
        regressions.append({
            "array": name,
            "key": key,
            "path": found.get("path", ""),
            "has": found.get("arrays", {}).get(name, []),
            "missing": found.get("short", {}).get(name, []),
        })
    return Result({
        "payload": args.payload,
        "reference": args.reference,
        "mode": "reference-diff",
        "regressions": regressions,
    }, code=1 if regressions else 0)


def _read_json(path: str) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        raise UsageError(f"no such file: {path}")
    except json.JSONDecodeError as exc:
        raise UsageError(f"{path} is not valid JSON: {exc}")


def cmd_raw(args) -> Result:
    body = None
    if args.data:
        body = _read_json(args.data) if os.path.exists(args.data) else _parse_json(args.data)
    params = {}
    for pair in args.param or []:
        key, _, value = pair.partition("=")
        if not _:
            raise UsageError(f"--param {pair!r} is not key=value", "write it as --param pageSize=10")
        params[key] = value
    args.anonymous = True
    client = connect(args)
    path = args.path if args.path.startswith("/") else "/" + args.path
    return Result(client.request(args.method.upper(), path, body, params=params or None))


# --------------------------------------------------------------------------
# shared helpers
# --------------------------------------------------------------------------


def _read_json(path: str) -> Any:
    if not os.path.exists(path):
        raise UsageError(f"no such file: {path}", "check the path")
    if os.path.isdir(path):
        raise UsageError(f"{path} is a directory", "name the file itself")
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except json.JSONDecodeError as exc:
        raise UsageError(
            f"{path} is not valid JSON: line {exc.lineno}, column {exc.colno}: {exc.msg}",
            "fix the file, or pass a different one",
        ) from exc
    except UnicodeDecodeError as exc:
        raise UsageError(f"{path} is not UTF-8 text", "a binary bundle goes to `policy import`") from exc
    except OSError as exc:
        raise UsageError(f"cannot read {path}: {exc.strerror or exc}", "check permissions") from exc


def _parse_json(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise UsageError(
            f"--data is neither a readable file nor valid JSON ({exc.msg})",
            "quote it for the shell: --data '{\"key\":\"value\"}'",
        ) from exc


def _write_file(path: str, blob: bytes) -> None:
    directory = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(directory):
        raise UsageError(f"no such directory: {directory}", "create it, or pass a different --out")
    try:
        with open(path, "wb") as handle:
            handle.write(blob)
    except OSError as exc:
        raise UsageError(f"cannot write {path}: {exc.strerror or exc}", "check permissions") from exc


def _safe_name(value: str) -> str:
    """Make an identifier usable as a filename. IRIs contain slashes."""
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in str(value))[:80] or "download"


def _confirm(args, what: str) -> None:
    if getattr(args, "yes", False):
        return
    raise UsageError(f"refusing to touch {what} without --yes", "pass --yes to confirm")


# --------------------------------------------------------------------------
# parser
# --------------------------------------------------------------------------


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
        help="seconds to wait for a response (default 60; imports and exports use 600)",
    )

    root = argparse.ArgumentParser(
        prog="gdn",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[common],
    )
    root.add_argument("--version", action="version", version=f"gdn {VERSION}")
    top = root.add_subparsers(dest="command", required=True, metavar="<group>")

    def group(name: str, help_text: str):
        parser = top.add_parser(name, help=help_text)
        sub = parser.add_subparsers(dest="sub", required=True, metavar="<command>")

        def add(cmd: str, cmd_help: str, setup: Optional[Callable] = None, func=None):
            leaf = sub.add_parser(cmd, help=cmd_help, parents=[common])
            if setup:
                setup(leaf)
            leaf.set_defaults(func=func)
            return leaf

        return add

    def single(name: str, help_text: str, setup: Optional[Callable] = None, func=None):
        leaf = top.add_parser(name, help=help_text, parents=[common])
        if setup:
            setup(leaf)
        leaf.set_defaults(func=func)
        return leaf

    def policy_arg(p):
        p.add_argument("policy_id", help="policy id: 24 hexadecimal characters, from `gdn policy list`")

    def limit_arg(p):
        p.add_argument("--limit", type=int, help="stop after this many rows (default: all of them)")

    def out_arg(p):
        p.add_argument("--out", help="file to write (default: the name the server suggests)")

    def yes_arg(p):
        p.add_argument("--yes", action="store_true", help="confirm; the command refuses to run without it")

    # ---- session
    def login_args(p):
        p.add_argument("--username", help="account email on the Managed Guardian Service, or a username "
                       "on a self-hosted instance (default: ask)")
        p.add_argument("--password", help="password, or - to read from GUARDIAN_PASSWORD or the prompt")
        p.add_argument("--user-id", dest="user_id", help="which account, when one email addresses several")

    single("login", "authenticate and store a session (default instance: the Managed Guardian Service)",
           login_args, cmd_login)
    single("logout", "discard the stored session", None, cmd_logout)
    single("whoami", "show the authenticated account", None, cmd_whoami)
    single("profiles", "list configured instances", None, cmd_profiles)
    single("use", "make a configured profile the current one",
           lambda p: p.add_argument("name", help="profile name, from `gdn profiles`"), cmd_use)
    single("about", "report the instance's Guardian version", None, cmd_about)
    single("ping", "report what the instance exposes and what this account may use", None, cmd_ping)

    # ---- agent skills, Guardian source, guided setup
    def skills_install_args(p):
        p.add_argument("--agent", choices=["claude-code", "codex", "agents"], default="claude-code",
                       help="claude-code: .claude/skills; codex and agents: .agents/skills (default: claude-code)")
        p.add_argument("--global", dest="global_", action="store_true",
                       help="install under your home directory instead of the current directory")
        p.add_argument("--dest", help="install into this directory instead; overrides --agent and --global")
        p.add_argument("--force", action="store_true",
                       help="replace a skill that was edited since it was installed, or that gdn did not install")

    skills_group = group("skills", "the agent skills that ship with gdn")
    skills_group("list", "list the bundled skills", None, cmd_skills_list)
    skills_group("install", "copy the bundled skills to where an agent reads them", skills_install_args,
                 cmd_skills_install)

    def ref_arg(p):
        p.add_argument("--ref", help="branch or tag of hashgraph/guardian (default: main, the latest release)")

    def source_fetch_args(p):
        p.add_argument("--full", action="store_true",
                       help="the whole tree (about 1.8 GB on disk) instead of docs, policy engine, interfaces and API spec")
        ref_arg(p)
        p.add_argument("--dest", help="directory to fetch into (default: ~/.guardian/source)")

    source_group = group("source", "a local copy of Guardian's docs and source, for agents to read")
    source_group("fetch", "fetch Guardian's docs and source with git (shallow; sparse unless --full)",
                 source_fetch_args, cmd_source_fetch)
    source_group("path", "report where the fetched copy is, and which commit it holds", None, cmd_source_path)
    source_group("update", "bring the fetched copy up to date with its branch or tag", ref_arg, cmd_source_update)

    def setup_args(p):
        login_args(p)
        p.add_argument("--skip-login", dest="skip_login", action="store_true", help="do not log in")
        p.add_argument("--agent", choices=["claude-code", "codex", "agents", "none"],
                       help="install the skills for this agent, or none (default: ask; claude-code without a terminal)")
        p.add_argument("--global", dest="global_", action="store_true",
                       help="install the skills under your home directory instead of the current directory")
        p.add_argument("--source", dest="source", action="store_true", default=None,
                       help="also fetch Guardian's docs and source (default: ask; no without a terminal)")
        p.add_argument("--no-source", dest="source", action="store_false", help="do not fetch Guardian's source")
        p.add_argument("--full", action="store_true", help="with --source, fetch the whole tree")
        ref_arg(p)
        p.add_argument("--yes", action="store_true", help="ask nothing; take each step's flag or its default")

    single("setup", "log in, install the agent skills and optionally fetch Guardian's source", setup_args,
           cmd_setup)

    # ---- schema
    schema = group("schema", "schemas and import workbooks")

    def topic_args(p):
        p.add_argument("--topic", help="a policy topic id")
        p.add_argument("--policy", help="a policy id, whose topic is used")

    schema("list", "list schemas; all of them unless a topic is named",
           lambda p: (topic_args(p), limit_arg(p)), cmd_schema_list)
    def schema_arg(p):
        p.add_argument("schema_id", help="schema id, from `gdn schema list`")

    schema("show", "show one schema", schema_arg, cmd_schema_show)
    schema("tree", "show a schema and its sub-schemas", schema_arg, cmd_schema_tree)
    schema("sample", "generate an example document for a schema, or fill a test document's blank text fields",
           lambda p: (p.add_argument("schema_id", help="schema id (with --bundle: its IRI, name or uuid)"),
                      p.add_argument("--fill-blanks", metavar="FILE",
                                     help="a document or fixture whose blank plain-text fields to fill; "
                                          "identifiers, enums, files and inactive branches are left alone"),
                      p.add_argument("--subtree", help="only fill under this top-level key"),
                      p.add_argument("--bundle", help="read the schema from a .policy file or unzipped bundle, offline"),
                      p.add_argument("--out", help="write the filled document here and report what changed")),
           cmd_schema_sample)
    schema("preview", "validate a workbook without importing; exits 1 when it has errors",
           lambda p: p.add_argument("file", help="schema import workbook (.xlsx)"), cmd_schema_preview)
    schema("import", "import a workbook into a policy topic",
           lambda p: (p.add_argument("file", help="schema import workbook (.xlsx)"), topic_args(p),
                      p.add_argument("--dry-run", action="store_true", help="preview only, no topic needed")),
           cmd_schema_import)
    schema("export", "export a schema as a workbook",
           lambda p: (schema_arg(p), out_arg(p)), cmd_schema_export)
    schema("template", "download the empty import workbook", out_arg, cmd_schema_template)
    schema("publish", "publish a schema",
           lambda p: (schema_arg(p), p.add_argument("--version", required=True, help="version to publish, e.g. 1.0.0")),
           cmd_schema_publish)
    schema("delete", "delete a draft schema", lambda p: (schema_arg(p), yes_arg(p)), cmd_schema_delete)

    # ---- policy
    policy = group("policy", "policies and their lifecycle")
    policy("list", "list policies", limit_arg, cmd_policy_list)
    policy("show", "show one policy", policy_arg, cmd_policy_show)
    policy("create", "create a draft policy",
           lambda p: (p.add_argument("--name", required=True, help="policy name"),
                      p.add_argument("--description", required=True, help="policy description"),
                      p.add_argument("--role", action="append",
                                     help="policy role (default: Project Proponent and VVB)")),
           cmd_policy_create)
    policy("import", "import a .policy bundle or .xlsx",
           lambda p: (p.add_argument("file", help="a .policy bundle, or a policy workbook (.xlsx)"),
                      p.add_argument("--tool", action="append",
                                     metavar="OLD=NEW",
                                     help="remap a tool the bundle references to one published "
                                          "here, by Hedera message id (repeatable)")),
           cmd_policy_import)
    policy("import-message", "import a published policy by Hedera message id",
           lambda p: p.add_argument("message_id", help="Hedera message id of the published policy"),
           cmd_policy_import_message)
    policy("update", "replace a policy's configuration from a file",
           lambda p: (policy_arg(p), p.add_argument("file", help="JSON with a `config` block tree")),
           cmd_policy_update)
    policy("preview", "inspect a bundle, and check the tools it needs resolve here",
           lambda p: (p.add_argument("file", help="a .policy bundle"),
                      p.add_argument("--full", action="store_true", help="include the whole preview")),
           cmd_policy_preview)
    policy("validate", "validate a policy config file or a policy id; exits 1 when invalid",
           lambda p: (p.add_argument("file", metavar="file|policyId",
                                     help="a policy config file (JSON), or the id of a policy on the instance"),
                      p.add_argument("--full", action="store_true", help="include the whole validation report")),
           cmd_policy_validate)
    policy("export", "export a policy bundle",
           lambda p: (policy_arg(p), out_arg(p),
                      p.add_argument("--xlsx", action="store_true", help="export as a workbook instead")),
           cmd_policy_export)
    policy("fingerprint", "compare a live policy with a local bundle by content; exits 1 when they differ",
           lambda p: (policy_arg(p), p.add_argument("--bundle", required=True,
                                                    help="the .policy file (or unzipped directory) it should be")),
           cmd_policy_fingerprint)
    policy("delete", "delete a draft policy",
           lambda p: (policy_arg(p), yes_arg(p),
                      p.add_argument("--no-wait", action="store_true", help="return the task id without waiting")),
           cmd_policy_delete)
    policy("dry-run", "switch a policy into dry run", policy_arg, cmd_policy_dry_run)
    policy("draft", "return a policy to draft", policy_arg, cmd_policy_draft)
    policy("publish", "publish a policy to Hedera",
           lambda p: (policy_arg(p), p.add_argument("--version", required=True, help="version to publish, e.g. 1.0.0"),
                      yes_arg(p),
                      p.add_argument("--no-wait", action="store_true", help="return the task id without waiting")),
           cmd_policy_publish)
    policy("discontinue", "discontinue a published policy",
           lambda p: (policy_arg(p),
                      p.add_argument("--date", help="discontinue at this ISO 8601 time (default: now)"),
                      yes_arg(p)),
           cmd_policy_discontinue)
    policy("restart", "reset dry run state", policy_arg, cmd_policy_restart)
    policy("lifecycle", "the run this policy expects, in order, derived from its blocks",
           policy_arg, cmd_policy_lifecycle)
    policy("visibility", "read every documents grid as every role and compare",
           lambda p: (policy_arg(p),
                      p.add_argument("--all", action="store_true",
                                     help="also print every grid, not just the asymmetric ones")),
           cmd_policy_visibility)
    policy("artifacts", "documents produced during dry run", policy_arg, cmd_policy_artifacts)
    policy("transactions", "simulated Hedera transactions from the dry run", policy_arg, cmd_policy_transactions)
    policy("documents", "documents the policy holds",
           lambda p: (policy_arg(p), p.add_argument("--type", default="VC", choices=["VC", "VP", "DID"],
                                                     help="kind of document: verifiable credential, presentation or DID"),
                      p.add_argument("--include", action="store_true", help="include the document bodies"),
                      p.add_argument("--limit", type=int, default=100, help="stop after this many documents")),
           cmd_policy_documents)
    policy("navigation", "the policy's navigation, per role", policy_arg, cmd_policy_navigation)
    policy("groups", "role groups in the policy", policy_arg, cmd_policy_groups)
    policy("tokens", "tokens the policy mints", policy_arg, cmd_policy_tokens)
    policy("categories", "methodology categories this instance knows", None, cmd_policy_categories)

    # ---- virtual users
    user = group("user", "dry run virtual users")
    user("create", "create a virtual user", policy_arg, cmd_user_create)
    user("list", "list virtual users", policy_arg, cmd_user_list)
    user("login", "act as a virtual user",
         lambda p: (policy_arg(p), p.add_argument("did", metavar="did|username|id",
                                                  help="the virtual user, from `gdn user list`")), cmd_user_login)
    user("role", "put the current virtual user into a policy role",
         lambda p: (policy_arg(p), p.add_argument("role", help="role name exactly as the policy defines it")),
         cmd_user_role)

    # ---- blocks
    block = group("block", "workflow blocks")
    block("about", "the block types this instance knows",
          lambda p: (p.add_argument("block_type", nargs="?", help="describe one block type"),
                     p.add_argument("--names", action="store_true", help="just the names")),
          cmd_block_about)
    block("tree", "the whole block tree of a policy", policy_arg, cmd_block_tree)
    block("map", "every tag in the policy against its block id", policy_arg, cmd_block_map)
    def tag_arg(p):
        p.add_argument("tag", help="block tag, from `gdn block map`")

    block("show", "resolve a block by tag and read its state",
          lambda p: (policy_arg(p), tag_arg(p)), cmd_block_show)
    block("send", "submit a document to a block by tag",
          lambda p: (policy_arg(p), tag_arg(p),
                     p.add_argument("file", help='the request body, as a JSON file. A form block '
                                                 '(requestVcDocumentBlock) takes {"document": {...}, "ref": null}')),
          cmd_block_send)
    block("history", "what a block has seen during the dry run",
          lambda p: (policy_arg(p), tag_arg(p)), cmd_block_history)
    block("external", "push external measurement data to a block",
          lambda p: (policy_arg(p), tag_arg(p), p.add_argument("file", help="JSON document")),
          cmd_block_external)

    # ---- savepoints
    savepoint = group("savepoint", "dry run savepoints")
    savepoint("list", "list savepoints", policy_arg, cmd_savepoint_list)
    savepoint("create", "freeze the current dry run state",
              lambda p: (policy_arg(p), p.add_argument("--name", required=True, help="savepoint name"),
                         p.add_argument("--path", action="append",
                                        help="position in the savepoint branch tree (repeatable)")),
              cmd_savepoint_create)
    def savepoint_arg(p):
        p.add_argument("savepoint_id", help="savepoint id, from `gdn savepoint list`")

    savepoint("restore", "rewind the dry run to a savepoint",
              lambda p: (policy_arg(p), savepoint_arg(p)), cmd_savepoint_restore)
    savepoint("rename", "rename a savepoint",
              lambda p: (policy_arg(p), savepoint_arg(p), p.add_argument("--name", required=True, help="new name")),
              cmd_savepoint_rename)
    savepoint("delete", "delete a savepoint",
              lambda p: (policy_arg(p), savepoint_arg(p), yes_arg(p),
                         p.add_argument("--force", action="store_true",
                                        help="delete even the currently selected savepoint")),
              cmd_savepoint_delete)

    # ---- recording
    record = group("record", "record a dry run session and replay it")
    record("status", "is this policy recording or replaying", policy_arg, cmd_record_status)
    record("start", "start recording", policy_arg, cmd_record_start)
    record("stop", "stop recording and save the file",
           lambda p: (policy_arg(p), out_arg(p)), cmd_record_stop)
    record("actions", "the actions recorded so far", policy_arg, cmd_record_actions)
    record("replay", "replay a recording against this policy",
           lambda p: (policy_arg(p), p.add_argument("file", help="a recording, from `gdn record stop`")),
           cmd_replay_start)
    record("replay-stop", "stop a replay in progress", policy_arg, cmd_replay_stop)
    record("results", "the result of the last replay", policy_arg, cmd_replay_results)
    record("details", "step-by-step detail of the last replay", policy_arg, cmd_replay_details)

    # ---- tests
    test = group("test", "recorded policy tests")
    test("list", "list tests attached to a policy", policy_arg, cmd_test_list)
    def test_arg(p):
        p.add_argument("test_id", help="test id, from `gdn test list`")

    test("add", "attach a recorded test",
         lambda p: (policy_arg(p), p.add_argument("file", help="a recording, from `gdn record stop`")), cmd_test_add)
    test("start", "replay a recorded test", lambda p: (policy_arg(p), test_arg(p)), cmd_test_start)
    test("stop", "stop a running test", lambda p: (policy_arg(p), test_arg(p)), cmd_test_stop)
    test("details", "read a test result; exits 1 on failure",
         lambda p: (policy_arg(p), test_arg(p)), cmd_test_details)
    test("delete", "remove a test", lambda p: (policy_arg(p), test_arg(p), yes_arg(p)), cmd_test_delete)

    # ---- tools and modules
    tool = group("tool", "methodology tools")
    tool("list", "list tools", limit_arg, cmd_tool_list)
    def tool_arg(p):
        p.add_argument("tool_id", help="tool id, from `gdn tool list`")

    def tool_message_arg(p):
        p.add_argument("message_id", help="Hedera message id of the published tool")

    tool("show", "show one tool", tool_arg, cmd_tool_show)
    tool("import", "import a tool bundle, or pull a published one by message id",
         lambda p: (p.add_argument("file", nargs="?", help="a tool bundle file"),
                    p.add_argument("--message", help="Hedera message id of a published tool")),
         cmd_tool_import)
    tool("check", "can this instance resolve a published tool; exits 1 when not",
         tool_message_arg, cmd_tool_check)
    tool("preview", "inspect a published tool by Hedera message id", tool_message_arg, cmd_tool_preview)
    tool("export", "export a tool bundle", lambda p: (tool_arg(p), out_arg(p)), cmd_tool_export)
    tool("validate", "validate a tool config; exits 1 when invalid",
         lambda p: p.add_argument("file", help="a tool config, as JSON"), cmd_tool_validate)

    module = group("module", "policy modules")
    module("list", "list modules", limit_arg, cmd_module_list)
    def module_arg(p):
        p.add_argument("uuid", help="module uuid, from `gdn module list`")

    module("show", "show one module", module_arg, cmd_module_show)
    module("import", "import a module bundle",
           lambda p: p.add_argument("file", help="a module bundle file"), cmd_module_import)
    module("export", "export a module bundle", lambda p: (module_arg(p), out_arg(p)), cmd_module_export)

    # ---- artifacts and tokens
    artifact = group("artifact", "files attached to a policy or tool")
    artifact("list", "list artifacts",
             lambda p: p.add_argument("--policy", help="only this policy's artifacts"), cmd_artifact_list)
    artifact("upload", "attach a file to a policy or tool",
             lambda p: (p.add_argument("parent_id", help="id of the policy or tool to attach the file to"),
                        p.add_argument("file", help="the file to attach")), cmd_artifact_upload)
    artifact("delete", "remove an artifact",
             lambda p: (p.add_argument("artifact_id", help="artifact id, from `gdn artifact list`"), yes_arg(p)),
             cmd_artifact_delete)

    token = group("token", "tokens")
    token("list", "list tokens", limit_arg, cmd_token_list)
    token("show", "show one token",
          lambda p: p.add_argument("token_id", help="the tokenId `gdn token list` reports"), cmd_token_show)

    trust = group("trustchain", "issued credentials and their provenance")
    trust("list", "list trust chains", limit_arg, cmd_trustchain_list)
    trust("show", "show one trust chain",
          lambda p: p.add_argument("hash", help="the hash or id `gdn trustchain list` reports"), cmd_trustchain_show)

    # ---- tasks and escape hatch
    single("task", "read an asynchronous task",
           lambda p: (p.add_argument("task_id", help="task id, as an asynchronous command returns it"),
                      p.add_argument("--wait", type=int, nargs="?", const=300,
                                     help="block until it finishes, up to N seconds")),
           cmd_task_show)

    # ---- payload preflight (local; no instance needed)
    payload = group("payload", "check a registry payload before it is submitted")
    payload("keys", "report keyed sibling arrays whose rows do not line up",
            lambda p: (p.add_argument("payload", help="a produced registry payload, as JSON"),
                       p.add_argument("--reference",
                                      help="a payload known to calculate; only regressions "
                                           "against its row coverage are reported")),
            cmd_payload_keys)

    single("raw", "call any endpoint directly",
           lambda p: (p.add_argument("method", help="HTTP method, e.g. GET, POST, PUT or DELETE"),
                      p.add_argument("path", help="path under /api/v1, e.g. /policies"),
                      p.add_argument("--data", help="JSON body, inline or a file path"),
                      p.add_argument("--param", action="append", help="query parameter, key=value (repeatable)")),
           cmd_raw)

    def selftest_args(p):
        p.add_argument("--write", action="store_true",
                       help="also run the write lifecycle, which creates and deletes a policy")
        p.add_argument("--bundle", help="a .policy bundle to exercise the import path with")
        p.add_argument("--workbook", help="a schema .xlsx to exercise the schema path with")
        p.add_argument("--keep", action="store_true", help="do not delete what the run created")
        p.add_argument(
            "--publish", action="store_true",
            help="also publish to Hedera. Spends HBAR, and the published policy "
                 "cannot be deleted afterwards, only discontinued",
        )

    single("selftest", "exercise every command against the instance and report pass/fail",
           selftest_args, _selftest)

    return root


def _selftest(args) -> Result:
    from .selftest import run  # imported lazily; the harness is not needed to use the CLI

    data, code = run(args)
    return Result(data, code)


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------


def main(argv: Optional[List[str]] = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:  # argparse already printed the reason
        return EXIT_USAGE if exc.code else 0

    try:
        outcome = args.func(args)
        if not isinstance(outcome, Result):
            outcome = Result(outcome)
        emit(outcome.data, args)
        return outcome.code
    except GuardianError as exc:
        return fail(exc)
    except BrokenPipeError:
        # A downstream `head` closed the pipe. Silence the interpreter's own
        # complaint on the way out.
        try:
            sys.stdout.close()
        except Exception:  # noqa: BLE001
            pass
        return 0
    except KeyboardInterrupt:
        print("gdn: interrupted", file=sys.stderr)
        return 130
    except OSError as exc:
        return fail(UsageError(f"{exc.strerror or exc}", "a local file or directory could not be used"))
    except Exception as exc:  # noqa: BLE001
        # Nothing should reach here. If something does, an agent still gets one
        # actionable line rather than a traceback it cannot parse.
        print(f"gdn: internal error: {type(exc).__name__}: {exc}", file=sys.stderr)
        print(
            "  → this is a bug in gdn. Re-run with GDN_TRACE=1 for the traceback",
            file=sys.stderr,
        )
        if os.environ.get("GDN_TRACE"):
            raise
        return EXIT_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
