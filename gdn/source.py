"""A local copy of Guardian's documentation and source, fetched only when asked for.

gdn itself needs none of the Guardian repository. An agent writing a policy does:
the block reference, the schema types, the methodology handbook, the policy
engine's block code and the REST API spec. This fetches those with Git, into a
directory `gdn source path` reports, so an agent can read them without anyone
cloning the 1 GB repository by hand.

    gdn source fetch [--full] [--ref REF] [--dest DIR]
    gdn source path
    gdn source update [--ref REF]

The default fetch is shallow (one commit) and sparse (see SPARSE). `--full` is
the whole tree, still one commit deep. Either way it comes from the upstream
repository, hashgraph/guardian, at its `main` branch unless `--ref` names
another branch or tag. Guardian cuts its releases from `main`, so the default
matches the latest release; `develop` carries the work not yet released.

Where the copy is, and what it holds, is recorded in `~/.guardian/source.json`.
"""

from __future__ import annotations

import datetime
import json
import os
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional

from . import config
from .errors import EXIT_FAILED, EXIT_UNAVAILABLE, GuardianError, UsageError

UPSTREAM = "https://github.com/hashgraph/guardian.git"
DEFAULT_REF = "main"

# Git sparse-checkout patterns (non-cone, gitignore syntax). Chosen by sizing the
# tree on main: the whole of docs/ is 754 MB, of which 733 MB is the GitBook
# image store (docs/.gitbook/assets), and the Methodology Library is 156 MB,
# mostly screenshots, spreadsheets and PDFs. What is left is about 50 MB and is
# what an agent reads.
SPARSE = [
    # files at the top of the repository, swagger.yaml (the REST API spec) among them
    "/*",
    "!/*/",
    # the documentation: block reference, schema types, handbook, API guides
    "/docs/",
    "!/docs/.gitbook/assets/",
    # shared interfaces and enums: block types, schema field types, statuses
    "/interfaces/src/",
    # entities and the schema, document and Hedera helpers
    "/common/src/",
    # the policy engine: each block's implementation, and policy import and dry run
    "/policy-service/src/policy-engine/",
    "/guardian-service/src/policy-engine/",
    # the REST API's routes and request types, behind swagger.yaml
    "/api-gateway/src/",
    # the published methodologies, without their images, PDFs and workbooks
    "/Methodology Library/**/*.policy",
    "/Methodology Library/**/*.md",
    "/Methodology Library/**/*.schema",
    "/Methodology Library/**/*.tool",
]

STATE_NAME = "source.json"


def default_dest() -> str:
    return os.path.join(config.CONFIG_DIR, "source")


def state_path() -> str:
    return os.path.join(config.CONFIG_DIR, STATE_NAME)


def read_state() -> Dict[str, Any]:
    try:
        with open(state_path(), encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(state: Dict[str, Any]) -> None:
    os.makedirs(config.CONFIG_DIR, mode=0o700, exist_ok=True)
    with open(state_path(), "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2, sort_keys=True)
        handle.write("\n")


def git_binary() -> str:
    found = shutil.which("git")
    if not found:
        raise UsageError(
            "git is not installed, or not on PATH",
            "install Git (https://git-scm.com/downloads), then run the command again",
        )
    return found


def run_git(args: List[str], cwd: Optional[str] = None) -> str:
    """Run one git command and return its stdout. Tests replace this function."""
    env = dict(os.environ)
    # Guardian keeps no files in Git LFS today. If it starts to, a reference
    # copy should not pull them down: they are binaries an agent cannot read.
    env["GIT_LFS_SKIP_SMUDGE"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    proc = subprocess.run(
        [git_binary()] + args, cwd=cwd, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
    )
    if proc.returncode != 0:
        verb = next((a for i, a in enumerate(args) if not a.startswith("-") and (i == 0 or args[i - 1] != "-c")),
                    "git")
        # Git spreads one refusal over several lines (the reason, the files,
        # the advice), and the last one alone is often just "Aborting".
        detail = [line.strip() for line in (proc.stderr or proc.stdout or "").splitlines() if line.strip()]
        message = "; ".join(detail[-6:]) if detail else f"git {verb} exited with {proc.returncode}"
        unreachable = any(
            marker in (proc.stderr or "")
            for marker in ("Could not resolve host", "unable to access", "Failed to connect", "timed out")
        )
        if unreachable or verb in ("clone", "fetch"):
            hint = "check the network connection and that the branch or tag exists, then run the command again"
        elif verb == "checkout":
            hint = f"the copy has local edits; discard them with `git -C {cwd} checkout -- .` and run the command again"
        else:
            hint = "run the git command by hand in that directory to see the whole message"
        raise GuardianError(
            f"git {verb} failed: {message}",
            0,
            hint=hint,
            exit_code=EXIT_UNAVAILABLE if unreachable else EXIT_FAILED,
        )
    return proc.stdout


def _size(path: str) -> Dict[str, int]:
    files = total = 0
    git_bytes = 0
    for base, dirs, names in os.walk(path):
        in_git = os.path.relpath(base, path).split(os.sep)[0] == ".git"
        for name in names:
            try:
                size = os.lstat(os.path.join(base, name)).st_size
            except OSError:
                continue
            if in_git:
                git_bytes += size
            else:
                files += 1
                total += size
    return {"files": files, "bytes": total, "gitBytes": git_bytes}


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def _resolve_dest(dest: Optional[str]) -> str:
    return os.path.abspath(os.path.expanduser(dest)) if dest else default_dest()


def fetch(full: bool = False, ref: Optional[str] = None, dest: Optional[str] = None,
          url: str = UPSTREAM) -> Dict[str, Any]:
    ref = ref or DEFAULT_REF
    mode = "full" if full else "sparse"
    target = _resolve_dest(dest)
    state = read_state()

    if os.path.isdir(os.path.join(target, ".git")):
        if state.get("path") == target and state.get("mode") == mode and state.get("ref") == ref:
            return dict(state, fetched=False, note="already fetched; `gdn source update` brings it up to date")
        raise UsageError(
            f"{target} already holds a Git checkout"
            + (f" ({state.get('mode')}, {state.get('ref')})" if state.get("path") == target else ""),
            "run `gdn source update`, pass --dest for a second copy, or delete the directory first",
        )
    if os.path.exists(target) and (not os.path.isdir(target) or os.listdir(target)):
        raise UsageError(f"{target} exists and is not empty", "pass --dest with a new or empty directory")

    git_binary()
    parent = os.path.dirname(target)
    os.makedirs(parent, exist_ok=True)
    partial = f"{target}.partial-{os.getpid()}"
    if os.path.exists(partial):
        shutil.rmtree(partial)
    started = time.time()
    try:
        clone = ["clone", "--quiet", "--depth", "1", "--no-checkout", "--branch", ref]
        if not full:
            # Without the blobs, a clone downloads only the files the sparse
            # patterns select when they are checked out.
            clone += ["--filter=blob:none"]
        run_git(clone + ["--", url, partial])
        if not full:
            # Written by hand rather than with `git sparse-checkout set
            # --no-cone`, which Git before 2.35 does not accept.
            run_git(["config", "core.sparseCheckout", "true"], cwd=partial)
            run_git(["config", "core.sparseCheckoutCone", "false"], cwd=partial)
            info = os.path.join(partial, ".git", "info")
            os.makedirs(info, exist_ok=True)
            with open(os.path.join(info, "sparse-checkout"), "w", encoding="utf-8") as handle:
                handle.write("\n".join(SPARSE) + "\n")
        run_git(["read-tree", "-mu", "HEAD"], cwd=partial)
        commit = run_git(["rev-parse", "HEAD"], cwd=partial).strip()
        if os.path.isdir(target):
            os.rmdir(target)
        os.rename(partial, target)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    seconds = round(time.time() - started, 1)
    record = {
        "path": target, "url": url, "ref": ref, "mode": mode, "commit": commit,
        "fetchedAt": _now(), "seconds": seconds, "size": _size(target),
    }
    write_state(record)
    return dict(record, fetched=True)


def path(dest: Optional[str] = None) -> Dict[str, Any]:
    state = read_state()
    target = _resolve_dest(dest) if dest else state.get("path") or default_dest()
    present = os.path.isdir(os.path.join(target, ".git"))
    out: Dict[str, Any] = {"path": target, "fetched": present}
    if present and state.get("path") == target:
        out.update({k: state.get(k) for k in ("ref", "mode", "commit", "fetchedAt")})
    if not present:
        out["hint"] = "run `gdn source fetch` to fetch Guardian's docs and source here"
    return out


def update(ref: Optional[str] = None, dest: Optional[str] = None) -> Dict[str, Any]:
    state = read_state()
    target = _resolve_dest(dest) if dest else state.get("path") or default_dest()
    if not os.path.isdir(os.path.join(target, ".git")):
        raise UsageError(f"no Guardian source at {target}", "run `gdn source fetch` first")
    known = state if state.get("path") == target else {}
    ref = ref or known.get("ref") or DEFAULT_REF
    mode = known.get("mode") or "sparse"
    git_binary()
    started = time.time()
    before = run_git(["rev-parse", "HEAD"], cwd=target).strip()
    fetch_args = ["fetch", "--quiet", "--depth", "1"]
    if mode == "sparse":
        fetch_args += ["--filter=blob:none"]
    run_git(fetch_args + ["origin", ref], cwd=target)
    # Detached at the fetched commit. Git refuses, and says which files, if a
    # local edit would be overwritten, so nothing written there is lost.
    run_git(["-c", "advice.detachedHead=false", "checkout", "--quiet", "--detach", "FETCH_HEAD"], cwd=target)
    after = run_git(["rev-parse", "HEAD"], cwd=target).strip()
    record = dict(known, path=target, ref=ref, mode=mode, commit=after, fetchedAt=_now(),
                  seconds=round(time.time() - started, 1), size=_size(target))
    record.setdefault("url", UPSTREAM)
    write_state(record)
    return dict(record, previous=before, changed=before != after)
