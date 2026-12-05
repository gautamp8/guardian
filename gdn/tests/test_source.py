"""Offline cases for `gdn source`: fetching Guardian's docs and source with git.

  fetch    a sparse fetch clones one commit without blobs, writes the sparse patterns,
           checks out and records where it went; --full skips the filter and the
           patterns; --ref picks the branch; a second fetch to the same place is a
           no-op; a non-empty or different checkout is refused with exit 2
  path     reports the recorded copy, or where a fetch would go
  update   fetches the recorded ref one commit deep and moves to it
  errors   no git on PATH is exit 2 with an install hint; an unreachable host is exit 3;
           a failed clone leaves nothing behind

git is replaced by a recorder, so nothing touches the network. The one real fetch
runs only with GDN_TEST_NETWORK=1 and downloads about 80 MB into a temporary directory.

Run: python3 gdn/tests/test_source.py, or pytest gdn/tests
"""
from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from typing import Iterator, List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _support import isolated, run_main  # noqa: E402

from gdn import source  # noqa: E402
from gdn.errors import GuardianError  # noqa: E402

COMMITS = iter("%040x" % n for n in range(1, 1000))


class FakeGit:
    """Records each git command and does just enough of what it would do."""

    def __init__(self, fail_on: str = "", stderr: str = ""):
        self.calls: List[List[str]] = []
        self.fail_on = fail_on
        self.stderr = stderr
        self.head = next(COMMITS)

    def __call__(self, args: List[str], cwd: str = None) -> str:
        self.calls.append(list(args))
        verb = args[0] if args[0] != "-c" else args[2]
        if verb == self.fail_on:
            raise GuardianError(f"git {verb} failed: {self.stderr}", 0, hint="h",
                                exit_code=3 if "resolve host" in self.stderr else 1)
        if verb == "clone":
            target = args[-1]
            os.makedirs(os.path.join(target, ".git", "info"))
        elif verb == "read-tree":
            with open(os.path.join(cwd, "swagger.yaml"), "w", encoding="utf-8") as handle:
                handle.write("openapi: 3.0.0\n")
        elif verb == "fetch":
            self.head = next(COMMITS)
        elif verb == "rev-parse":
            return self.head + "\n"
        return ""


@contextlib.contextmanager
def fake_git(git: FakeGit) -> Iterator[FakeGit]:
    saved_run, saved_which = source.run_git, source.shutil.which
    source.run_git = git
    source.shutil.which = lambda name: "/usr/bin/git"
    try:
        yield git
    finally:
        source.run_git, source.shutil.which = saved_run, saved_which


def test_sparse_fetch_clones_one_commit_without_blobs_and_records_it():
    with isolated() as home, fake_git(FakeGit()) as git:
        code, out, err = run_main(["source", "fetch"])
        assert code == 0, err
        data = json.loads(out)
        target = os.path.join(home, "source")
        assert (data["path"], data["mode"], data["ref"], data["fetched"]) == (target, "sparse", "main", True)
        clone = git.calls[0]
        assert clone[:7] == ["clone", "--quiet", "--depth", "1", "--no-checkout", "--branch", "main"], clone
        assert "--filter=blob:none" in clone and clone[-2:] == [source.UPSTREAM, target + ".partial-%d" % os.getpid()]
        assert ["config", "core.sparseCheckout", "true"] in git.calls
        assert ["config", "core.sparseCheckoutCone", "false"] in git.calls
        with open(os.path.join(target, ".git", "info", "sparse-checkout"), encoding="utf-8") as handle:
            patterns = handle.read().splitlines()
        assert patterns == source.SPARSE and "!/docs/.gitbook/assets/" in patterns and "/docs/" in patterns
        assert os.path.isfile(os.path.join(target, "swagger.yaml"))
        assert not [p for p in os.listdir(home) if ".partial-" in p], "the partial directory was renamed"
        with open(os.path.join(home, "source.json"), encoding="utf-8") as handle:
            assert json.load(handle)["commit"] == git.head


def test_full_fetch_takes_the_whole_tree_at_the_ref_asked_for():
    with isolated() as home, fake_git(FakeGit()) as git:
        dest = os.path.join(home, "elsewhere", "guardian")
        code, out, err = run_main(["source", "fetch", "--full", "--ref", "develop", "--dest", dest])
        assert code == 0, err
        data = json.loads(out)
        assert (data["path"], data["mode"], data["ref"]) == (dest, "full", "develop")
        assert "--filter=blob:none" not in git.calls[0] and "develop" in git.calls[0]
        assert not any(c[:2] == ["config", "core.sparseCheckout"] for c in git.calls)
        code, out, _ = run_main(["source", "path"])
        assert code == 0 and json.loads(out)["path"] == dest, "path follows the recorded --dest"


def test_fetching_again_to_the_same_place_is_a_no_op():
    with isolated(), fake_git(FakeGit()) as git:
        assert run_main(["source", "fetch"])[0] == 0
        calls = len(git.calls)
        code, out, err = run_main(["source", "fetch"])
        assert code == 0 and json.loads(out)["fetched"] is False and "update" in json.loads(out)["note"], err
        assert len(git.calls) == calls, "nothing ran"
        code, _, err = run_main(["source", "fetch", "--full"])
        assert code == 2 and "already holds a Git checkout" in err and "gdn source update" in err, err


def test_a_non_empty_directory_is_refused():
    with isolated() as home, fake_git(FakeGit()) as git:
        dest = os.path.join(home, "busy")
        os.makedirs(dest)
        open(os.path.join(dest, "keep.txt"), "w").close()
        code, _, err = run_main(["source", "fetch", "--dest", dest])
        assert code == 2 and "not empty" in err, err
        assert git.calls == []


def test_path_before_any_fetch_says_where_it_would_go():
    with isolated() as home:
        code, out, _ = run_main(["source", "path"])
        data = json.loads(out)
        assert code == 0 and data == {"path": os.path.join(home, "source"), "fetched": False,
                                      "hint": "run `gdn source fetch` to fetch Guardian's docs and source here"}


def test_update_fetches_the_recorded_ref_and_moves_to_it():
    with isolated(), fake_git(FakeGit()) as git:
        assert run_main(["source", "fetch", "--ref", "3.8.0"])[0] == 0
        first = git.head
        code, out, err = run_main(["source", "update"])
        assert code == 0, err
        data = json.loads(out)
        assert data["changed"] is True and data["previous"] == first and data["commit"] == git.head, data
        assert ["fetch", "--quiet", "--depth", "1", "--filter=blob:none", "origin", "3.8.0"] in git.calls
        assert git.calls[-2][-3:] == ["--quiet", "--detach", "FETCH_HEAD"], git.calls[-2]


def test_update_without_a_fetch_is_exit_2():
    with isolated(), fake_git(FakeGit()):
        code, _, err = run_main(["source", "update"])
        assert code == 2 and "gdn source fetch" in err, err


def test_no_git_is_exit_2_with_an_install_hint():
    saved = source.shutil.which
    source.shutil.which = lambda name: None
    try:
        with isolated() as home:
            code, _, err = run_main(["source", "fetch"])
            assert code == 2 and "git is not installed" in err and "git-scm.com" in err, err
            assert not os.path.exists(os.path.join(home, "source"))
    finally:
        source.shutil.which = saved


def test_an_unreachable_host_is_exit_3_and_leaves_nothing():
    git = FakeGit(fail_on="read-tree", stderr="fatal: unable to access: Could not resolve host: github.com")
    with isolated() as home, fake_git(git):
        code, _, err = run_main(["source", "fetch"])
        assert code == 3 and "Could not resolve host" in err, err
        assert os.listdir(home) == [], "neither the partial clone nor a record is left"


def test_run_git_turns_a_failure_into_a_sentence():
    """The real runner, against a real git, on a directory that is not a repository."""
    if not source.shutil.which("git"):
        raise unittest.SkipTest("git is not installed")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            source.run_git(["rev-parse", "HEAD"], cwd=tmp)
        except GuardianError as exc:
            assert exc.exit_code == 1 and exc.hint and str(exc).startswith("git rev-parse failed:"), exc
        else:
            raise AssertionError("rev-parse outside a repository should fail")


def test_real_sparse_fetch():
    """Opt in with GDN_TEST_NETWORK=1: fetch hashgraph/guardian main for real into a temporary directory."""
    if os.environ.get("GDN_TEST_NETWORK") != "1":
        raise unittest.SkipTest("set GDN_TEST_NETWORK=1 to fetch from GitHub")
    with isolated(), tempfile.TemporaryDirectory() as tmp:
        dest = os.path.join(tmp, "guardian")
        result = source.fetch(dest=dest)
        assert result["fetched"] and len(result["commit"]) == 40, result
        for path in ("swagger.yaml", "docs/SUMMARY.md", "interfaces/src",
                     "policy-service/src/policy-engine/blocks"):
            assert os.path.exists(os.path.join(dest, path)), path
        assert not os.path.exists(os.path.join(dest, "docs", ".gitbook", "assets")), "the image store is left out"
        assert not os.path.exists(os.path.join(dest, "frontend")), "the frontend is left out"
        shallow = subprocess.run(["git", "-C", dest, "rev-list", "--count", "HEAD"],
                                 stdout=subprocess.PIPE, universal_newlines=True, check=True).stdout.strip()
        assert shallow == "1", "one commit deep"


if __name__ == "__main__":
    from _runner import run

    raise SystemExit(run(globals()))
