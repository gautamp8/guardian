"""Exercise gdn against a live instance and report what actually works.

Every check runs the real command through the real argument parser and takes
the real exit code, so the parser wiring is under test alongside the requests.
Nothing is mocked.

The rule the harness exists to enforce: an empty answer is not a pass. Guardian
answers `[]` for a list nobody may read, `{}` for a policy that does not exist,
and 200 for an import that imported nothing. A harness that only checks exit
codes reports a broken instance as a working one, so every check that expects
content asserts on the content.

    gdn selftest                          # read-only, safe on any instance
    gdn selftest --write                  # adds a create/delete lifecycle
    gdn selftest --write --bundle p.policy --workbook s.xlsx

The write pass creates objects named `gdn-selftest-<timestamp>` and deletes
them again, including after a failure. `--keep` leaves them for inspection.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import time
from contextlib import redirect_stderr, redirect_stdout
from typing import Any, Callable, Dict, List, Optional, Tuple

from .errors import EXIT_FAILED

Assertion = Callable[[Any], str]


class Check:
    """One command, its expected exit code, and what its output must contain."""

    def __init__(
        self,
        name: str,
        argv: List[str],
        expect: int = 0,
        assertion: Optional[Assertion] = None,
        capture: str = "",
    ):
        self.name = name
        self.argv = argv
        self.expect = expect
        self.assertion = assertion
        self.capture = capture


# ---- assertions ----------------------------------------------------------


def nonempty(data: Any) -> str:
    if data is None or data == [] or data == {} or data == "":
        return "the answer was empty"
    return ""


def has(*keys: str) -> Assertion:
    def check(data: Any) -> str:
        if not isinstance(data, dict):
            return f"expected an object with {', '.join(keys)}, got {type(data).__name__}"
        missing = [k for k in keys if not data.get(k)]
        return f"missing or empty: {', '.join(missing)}" if missing else ""

    return check


def at_least(count: int) -> Assertion:
    def check(data: Any) -> str:
        rows = data if isinstance(data, list) else (data or {}).get("items") or []
        return "" if len(rows) >= count else f"expected at least {count} rows, got {len(rows)}"

    return check


def equals(field: str, value: Any) -> Assertion:
    def check(data: Any) -> str:
        actual = (data or {}).get(field) if isinstance(data, dict) else None
        return "" if actual == value else f"{field} is {actual!r}, expected {value!r}"

    return check


def both(*assertions: Assertion) -> Assertion:
    def check(data: Any) -> str:
        for assertion in assertions:
            problem = assertion(data)
            if problem:
                return problem
        return ""

    return check


def session_usable(profile: str) -> Assertion:
    """The profile this run uses reports a session state a request can use.

    The profile in use, not the one marked current: `gdn --profile mgs selftest`
    failed this check whenever the current profile's session had expired, which
    says nothing about the instance under test. A profile with nothing stored
    (a run on GUARDIAN_TOKEN alone) has no state to check; `whoami` covers it.
    """
    def check(data: Any) -> str:
        profiles = (data or {}).get("profiles") or {}
        if profile not in profiles:
            return ""
        state = (profiles.get(profile) or {}).get("session")
        if state is None:
            return f"profile {profile!r} carries no session state"
        if state in ("valid", "refreshable", "unknown"):
            return ""
        return f"profile {profile!r} session is {state!r}"
    return check


# ---- runner --------------------------------------------------------------


class Runner:
    def __init__(self, base: List[str], verbose: bool = True):
        self.base = base
        self.verbose = verbose
        self.results: List[Dict[str, Any]] = []
        self.captured: Dict[str, Any] = {}

    def run(self, check: Check) -> Dict[str, Any]:
        from .cli import main

        argv = self.base + check.argv
        out, err = io.StringIO(), io.StringIO()
        started = time.time()
        try:
            with redirect_stdout(out), redirect_stderr(err):
                code = main(argv)
        except SystemExit as exc:  # argparse inside a nested parse
            code = int(exc.code or 0)
        except Exception as exc:  # noqa: BLE001 — a crash is a failed check, not a crash
            code = -1
            err.write(f"{type(exc).__name__}: {exc}")
        elapsed = int((time.time() - started) * 1000)

        raw = out.getvalue()
        try:
            data = json.loads(raw) if raw.strip() else None
        except json.JSONDecodeError:
            data = raw.strip() or None

        problem = ""
        if code != check.expect:
            problem = f"exit {code}, expected {check.expect}: {_first_line(err.getvalue())}"
        elif check.assertion and code == 0:
            problem = check.assertion(data)

        if not problem and check.capture:
            self.captured[check.capture] = data

        result = {
            "command": check.name,
            "ok": not problem,
            "exit": code,
            "ms": elapsed,
            "problem": problem,
        }
        self.results.append(result)
        if self.verbose:
            mark = "pass" if not problem else "FAIL"
            line = f"  {mark}  {check.name:<44} {elapsed:>6}ms"
            print(line + (f"   {problem}" if problem else ""), file=sys.stderr)
        return result

    @property
    def passed(self) -> int:
        return sum(1 for r in self.results if r["ok"])

    @property
    def failed(self) -> int:
        return sum(1 for r in self.results if not r["ok"])


def _first_line(text: str) -> str:
    for line in (text or "").splitlines():
        if line.strip():
            return line.strip()[:200]
    return "no message"


# ---- the checks ----------------------------------------------------------


def read_checks(policy_id: str, schema_id: str, dry_run_id: str, draft_id: str,
                profile: str = "") -> List[Check]:
    """Everything safe to run against an instance that is not yours."""
    checks = [
        Check("about", ["about"], 0, has("version")),
        Check("whoami", ["whoami"], 0, has("username", "role")),
        Check("profiles", ["profiles"], 0, both(has("current"), session_usable(profile))),
        Check("ping", ["ping"], 0, has("available")),
        Check("policy list", ["policy", "list"], 0, at_least(1)),
        Check("policy categories", ["policy", "categories"], 0, nonempty),
        Check("block about", ["block", "about", "--names"], 0, at_least(20)),
        Check("block about <type>", ["block", "about", "policyRolesBlock"], 0, nonempty),
        Check("block about <bad type>", ["block", "about", "nosuchblock"], 2),
        Check("tool list", ["tool", "list", "--limit", "5"], 0),
        Check("module list", ["module", "list", "--limit", "5"], 0),
        Check("token list", ["token", "list", "--limit", "5"], 0),
        Check("artifact list", ["artifact", "list"], 0),
        Check("schema list --limit", ["schema", "list", "--limit", "5"], 0, at_least(1)),
    ]
    if policy_id:
        checks += [
            Check("policy show", ["policy", "show", policy_id], 0, has("id", "name", "status")),
            Check("schema list --policy", ["schema", "list", "--policy", policy_id], 0),
            Check("policy tokens", ["policy", "tokens", policy_id], 0),
            Check("policy fingerprint <missing bundle>",
                  ["policy", "fingerprint", policy_id, "--bundle", "/nonexistent/gdn-selftest.policy"], 2),
        ]
    if draft_id:
        # These routes are served by the running policy instance. Against a
        # draft, Guardian answers 500 or does not answer at all, so the CLI is
        # expected to refuse before sending anything.
        checks += [
            Check("block map refused on draft", ["block", "map", draft_id], 2),
            Check("block tree refused on draft", ["block", "tree", draft_id], 2),
            Check("navigation refused on draft", ["policy", "navigation", draft_id], 2),
            Check("user list refused on draft", ["user", "list", draft_id], 2),
        ]
    if dry_run_id:
        checks += [
            Check("block map", ["block", "map", dry_run_id], 0, nonempty),
            # read-only: gdn sees DRY-RUN and sends nothing
            Check("policy dry-run (already, no-op)", ["policy", "dry-run", dry_run_id], 0,
                  both(equals("status", "DRY-RUN"), equals("changed", False))),
            Check("block tree", ["block", "tree", dry_run_id], 0, has("blockType")),
            Check("policy navigation", ["policy", "navigation", dry_run_id], 0),
            Check("policy groups", ["policy", "groups", dry_run_id], 0),
            Check("policy documents", ["policy", "documents", dry_run_id, "--limit", "2"], 0),
            Check("policy artifacts", ["policy", "artifacts", dry_run_id], 0),
            Check("policy transactions", ["policy", "transactions", dry_run_id], 0),
            Check("user list", ["user", "list", dry_run_id], 0),
            Check("savepoint list", ["savepoint", "list", dry_run_id], 0),
            Check("record status", ["record", "status", dry_run_id], 0, nonempty),
        ]
    if schema_id:
        checks += [
            Check("schema show", ["schema", "show", schema_id], 0, has("uuid")),
            Check("schema tree", ["schema", "tree", schema_id], 0, has("name")),
            Check("schema sample", ["schema", "sample", schema_id], 0, nonempty),
        ]
    checks += [
        # The failure paths matter as much as the successes: an agent branches
        # on these, so a wrong exit code here is as bad as a broken request.
        Check("raw GET", ["raw", "GET", "/policies", "--param", "pageSize=1"], 0, nonempty),
        Check("bad policy id rejected", ["policy", "show", "not-an-id"], 2),
        Check("missing file rejected", ["policy", "validate", "/nonexistent.json"], 2),
        Check("bad JSON rejected", ["policy", "validate", "/etc/hosts"], 2),
        Check("delete without --yes refused", ["policy", "delete", "0" * 24], 2),
        Check("unknown profile rejected", ["use", "definitely-not-a-profile"], 2),
    ]
    return checks


def minimal_policy() -> Dict[str, Any]:
    """The smallest policy configuration Guardian accepts.

    Four blocks: a container, a role chooser, and a container holding one
    information block. Enough to validate, enter dry run and publish, without
    dragging a real methodology through the write pass.
    """
    import uuid

    def block(kind: str, tag: str, **extra: Any) -> Dict[str, Any]:
        node = {
            "id": str(uuid.uuid4()),
            "blockType": kind,
            "tag": tag,
            "defaultActive": extra.pop("active", False),
            "permissions": extra.pop("perms", ["ANY_ROLE"]),
            "onErrorAction": "no-action",
            "artifacts": [],
            "children": extra.pop("children", []),
        }
        node.update(extra)
        return node

    welcome = block(
        "informationBlock", "pp_welcome", active=True, perms=["Project Proponent"],
        uiMetaData={"type": "text", "title": "Welcome", "description": "Registered."},
    )
    return {
        "config": block(
            "interfaceContainerBlock", "root", active=True,
            uiMetaData={"type": "blank"},
            children=[
                block(
                    "policyRolesBlock", "choose_role", active=True, perms=["NO_ROLE"],
                    uiMetaData={"title": "Choose role", "description": "Select your role"},
                    roles=["Project Proponent"],
                ),
                block(
                    "interfaceContainerBlock", "pp_home", active=True,
                    perms=["Project Proponent"], uiMetaData={"type": "blank"},
                    children=[welcome],
                ),
            ],
        ),
        "policyRoles": ["Project Proponent"],
        "policyGroups": [],
        "policyTopics": [],
        "policyTokens": [],
    }


def write_checks(runner: Runner, args, stamp: str) -> None:
    """Create a policy, take it through its lifecycle, and delete it again."""
    name = f"gdn-selftest-{stamp}"
    created: List[str] = []
    # Exports, recordings and the generated configuration go in a directory of
    # their own, removed at the end unless --keep is passed.
    work = tempfile.mkdtemp(prefix=f"{name}-")

    def local(suffix: str) -> str:
        return os.path.join(work, name + suffix)

    try:
        runner.run(
            Check(
                "policy create",
                ["policy", "create", "--name", name, "--description", "gdn selftest", "--role", "VVB"],
                0,
                both(has("id", "topicId"), equals("name", name)),
                capture="created",
            )
        )
        policy = runner.captured.get("created") or {}
        policy_id = policy.get("id") or ""
        if not policy_id:
            print("  skip  the rest of the write pass; nothing was created", file=sys.stderr)
            return
        created.append(policy_id)

        runner.run(Check("policy show (created)", ["policy", "show", policy_id], 0, equals("status", "DRAFT")))
        runner.run(Check("policy export", ["policy", "export", policy_id, "--out", local(".policy")], 0, has("bytes")))
        # a policy compared with its own export must match, block for block
        runner.run(Check("policy fingerprint (own export)",
                         ["policy", "fingerprint", policy_id, "--bundle", local(".policy")], 0,
                         equals("match", True)))

        # An empty policy cannot enter dry run, and cannot be published. Both
        # routes answer 200 while refusing, so both commands must exit non-zero
        # rather than reporting the refusal as a success.
        runner.run(Check("dry-run refused on empty policy", ["policy", "dry-run", policy_id], EXIT_FAILED))
        runner.run(
            Check(
                "publish refused on empty policy",
                ["policy", "publish", policy_id, "--version", "1.0.0", "--yes"],
                EXIT_FAILED,
            )
        )

        # Give it a configuration Guardian will accept, so the rest of the
        # lifecycle does not depend on a bundle being passed in.
        config_path = local("-config.json")
        with open(config_path, "w", encoding="utf-8") as handle:
            json.dump(minimal_policy(), handle, indent=2)
        runner.run(Check("policy validate (minimal)", ["policy", "validate", config_path], 0, equals("isValid", True)))
        runner.run(Check("policy update", ["policy", "update", policy_id, config_path], 0, nonempty))
        runner.run(Check("policy dry-run (valid)", ["policy", "dry-run", policy_id], 0,
                         both(equals("status", "DRY-RUN"), equals("changed", True))))
        # Guardian answers a second switch with a 500; gdn treats the state asked for as reached
        runner.run(Check("policy dry-run (already in dry run)", ["policy", "dry-run", policy_id], 0,
                         both(equals("status", "DRY-RUN"), equals("changed", False))))
        runner.run(Check("block map (own policy)", ["block", "map", policy_id], 0, nonempty))
        runner.run(Check("policy draft (back)", ["policy", "draft", policy_id], 0, equals("status", "DRAFT")))

        runner.run(Check("schema template", ["schema", "template", "--out", local("-template.xlsx")], 0, has("bytes")))
        runner.run(
            Check("artifact upload", ["artifact", "upload", policy_id, local(".policy")], 0, nonempty)
        )
        runner.run(Check("artifact list --policy", ["artifact", "list", "--policy", policy_id], 0))

        if args.workbook:
            runner.run(Check("schema preview", ["schema", "preview", args.workbook], 0, nonempty))
            runner.run(
                Check(
                    "schema import",
                    ["schema", "import", args.workbook, "--policy", policy_id],
                    0,
                    has("imported", "schemas"),
                    capture="schemas",
                )
            )
            runner.run(
                Check(
                    "schema list (after import)",
                    ["schema", "list", "--policy", policy_id],
                    0,
                    at_least(1),
                    capture="policy_schemas",
                )
            )
            first = (runner.captured.get("policy_schemas") or [{}])[0]
            if first.get("id"):
                runner.run(Check("schema show", ["schema", "show", first["id"]], 0, has("uuid")))
                runner.run(Check("schema sample", ["schema", "sample", first["id"]], 0, nonempty))
                runner.run(
                    Check(
                        "schema export",
                        ["schema", "export", first["id"], "--out", local("-schema.xlsx")],
                        0,
                        has("bytes"),
                    )
                )

        if args.bundle:
            runner.run(Check("policy preview (bundle)", ["policy", "preview", args.bundle], 0, nonempty))
            runner.run(
                Check(
                    "policy import (bundle)",
                    ["policy", "import", args.bundle],
                    0,
                    has("imported", "policies"),
                    capture="imported",
                )
            )
            imported = (runner.captured.get("imported") or {}).get("policies") or []
            if imported:
                second = imported[0].get("id")
                created.append(second)
                runner.run(Check("policy dry-run", ["policy", "dry-run", second], 0, equals("status", "DRY-RUN")))
                runner.run(Check("user create", ["user", "create", second], 0, nonempty))
                runner.run(Check("user list", ["user", "list", second], 0, at_least(1)))
                runner.run(Check("block map (dry run)", ["block", "map", second], 0, nonempty))
                runner.run(Check("policy artifacts", ["policy", "artifacts", second], 0))
                runner.run(
                    Check("savepoint create", ["savepoint", "create", second, "--name", "gdn-selftest"], 0, nonempty)
                )
                runner.run(Check("savepoint list", ["savepoint", "list", second], 0, nonempty))
                runner.run(Check("policy restart", ["policy", "restart", second], 0))

                # Record a session and attach it as a test. This is the loop an
                # agent uses to turn a working dry run into a regression check,
                # and it exercises the zip download and the raw upload together.
                recording = local(".record")
                runner.run(Check("record start", ["record", "start", second], 0))
                runner.run(Check("record status (recording)", ["record", "status", second], 0, nonempty))
                runner.run(Check("record actions", ["record", "actions", second], 0))
                stopped = runner.run(
                    Check("record stop", ["record", "stop", second, "--out", recording], 0, has("bytes"))
                )
                if stopped["ok"]:
                    runner.run(Check("test add", ["test", "add", second, recording], 0, nonempty))
                    runner.run(Check("test list", ["test", "list", second], 0, at_least(1)))

                runner.run(Check("policy draft", ["policy", "draft", second], 0, equals("status", "DRAFT")))
        if args.publish and policy_id:
            # Publishing writes to Hedera and spends HBAR, and a published
            # policy can never be deleted — only discontinued. So it is opt-in,
            # it runs last, and the policy is dropped from the cleanup list
            # because attempting to delete it would fail by design.
            created.remove(policy_id)
            runner.run(
                Check(
                    "policy publish",
                    ["policy", "publish", policy_id, "--version", "1.0.0", "--yes"],
                    0,
                    both(has("messageId", "instanceTopicId"), equals("status", "PUBLISH")),
                )
            )
            runner.run(
                Check("delete refused once published", ["policy", "delete", policy_id, "--yes"], 2)
            )
            runner.run(
                Check("policy discontinue", ["policy", "discontinue", policy_id, "--yes"], 0)
            )
            print(f"  kept  {policy_id} (published, cannot be deleted)", file=sys.stderr)

    finally:
        if args.keep:
            for policy_id in created:
                print(f"  kept  {policy_id}", file=sys.stderr)
            print(f"  kept  {work}", file=sys.stderr)
            return
        shutil.rmtree(work, ignore_errors=True)
        # Cleanup runs even when a check above failed. Leaving test policies on
        # a shared instance is worse than a failed run.
        for policy_id in created:
            runner.run(
                Check(f"policy delete {policy_id[:8]}", ["policy", "delete", policy_id, "--yes"], 0, nonempty)
            )


# ---- entry point ---------------------------------------------------------


def run(args) -> Tuple[Any, int]:
    """Returns (summary, exit code).

    Deliberately not a `cli.Result`: importing that class here couples the
    harness to how the CLI happens to be launched, and under `python -m gdn.cli`
    the two modules hold different copies of it.
    """
    from .cli import connect

    client = connect(args)
    base: List[str] = []
    for flag in ("profile", "url", "timeout"):
        value = getattr(args, flag, None)
        if value:
            base += [f"--{flag}", str(value)]

    print(f"gdn selftest → {client.url}", file=sys.stderr)

    # Pick real objects off the instance rather than hard-coding ids, so the
    # harness runs anywhere.
    policies = client.policies(limit=50) or []
    policy_id = next((p.get("id") for p in policies if p.get("id")), "")
    dry_run_id = next((p.get("id") for p in policies if p.get("status") == "DRY-RUN"), "")
    draft_id = next((p.get("id") for p in policies if p.get("status") == "DRAFT"), "")
    schemas = client.schemas(limit=1) or []
    schema_id = next((s.get("id") for s in schemas if s.get("id")), "")

    if not policies:
        print(
            "gdn: this instance has no policies, so most read checks cannot run",
            file=sys.stderr,
        )

    runner = Runner(base)
    print("\nread", file=sys.stderr)
    for check in read_checks(policy_id, schema_id, dry_run_id, draft_id, client.profile.name):
        runner.run(check)

    if args.write:
        print("\nwrite", file=sys.stderr)
        write_checks(runner, args, time.strftime("%Y%m%d-%H%M%S"))

    summary = {
        "url": client.url,
        "passed": runner.passed,
        "failed": runner.failed,
        "total": len(runner.results),
        "failures": [r for r in runner.results if not r["ok"]],
        "results": runner.results,
    }
    print(
        f"\n{runner.passed}/{len(runner.results)} passed"
        + (f", {runner.failed} failed" if runner.failed else ""),
        file=sys.stderr,
    )
    return summary, (EXIT_FAILED if runner.failed else 0)
