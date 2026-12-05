"""Offline cases for `gdn skills`: listing the bundled skills and installing them.

  list         names and descriptions come from each SKILL.md; a gdn without skills exits 1
  destination  claude-code installs to .claude/skills, codex and agents to .agents/skills,
               --global under the home directory, --dest anywhere
  install      a new skill is installed; the same files again are unchanged; a newer
               bundle updates an untouched install; an edited one is kept (exit 1) until
               --force replaces it; a linked skill is replaced by removing the link only

Every case works in temporary directories. Run: python3 gdn/tests/test_skills.py, or pytest gdn/tests
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile
from typing import Iterator

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _support import isolated, run_main  # noqa: E402

from gdn import skills  # noqa: E402

SKILL = """---
name: {name}
description: {description}
---

# {name}

Body of {name}.
"""


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


@contextlib.contextmanager
def bundle(*names: str) -> Iterator[str]:
    """A temporary directory standing in for the bundled skills, with one skill per name."""
    saved = skills.source_dir
    with tempfile.TemporaryDirectory() as root:
        for name in names:
            _write(os.path.join(root, name, "SKILL.md"),
                   SKILL.format(name=name, description=f"Use {name}: it does one thing. Then more."))
            _write(os.path.join(root, name, "reference", "notes.md"), f"notes for {name}\n")
        skills.source_dir = lambda: root
        try:
            yield root
        finally:
            skills.source_dir = saved


@contextlib.contextmanager
def workdir() -> Iterator[str]:
    """A temporary current directory and home directory."""
    cwd, home = os.getcwd(), os.environ.get("HOME")
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "project"))
        os.makedirs(os.path.join(tmp, "home"))
        os.chdir(os.path.join(tmp, "project"))
        os.environ["HOME"] = os.path.join(tmp, "home")
        try:
            yield os.path.realpath(tmp)
        finally:
            os.chdir(cwd)
            if home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = home


def _statuses(out: str):
    return {row["name"]: row["status"] for row in json.loads(out)["skills"]}


def test_list_reads_names_and_descriptions():
    with isolated(), bundle("alpha", "beta"):
        code, out, err = run_main(["skills", "list"])
        assert code == 0, err
        data = json.loads(out)
        assert data["count"] == 2 and [s["name"] for s in data["skills"]] == ["alpha", "beta"], data
        assert data["skills"][0]["description"] == "Use alpha: it does one thing. Then more.", data


def test_frontmatter_reads_folded_and_quoted_descriptions():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "SKILL.md")
        _write(path, '---\nname: "quoted"\ndescription: >\n  first line\n  second line\n---\nbody\n')
        assert skills._frontmatter(path) == {"name": "quoted", "description": "first line second line"}


def test_a_gdn_without_skills_says_so_and_exits_1():
    saved = skills.source_dir
    skills.source_dir = lambda: None
    try:
        with isolated(), workdir() as tmp:
            for argv in (["skills", "list"], ["skills", "install"]):
                code, out, err = run_main(argv)
                assert code == 1 and "carries no agent skills" in err and out == "", (argv, err)
            assert not os.path.exists(os.path.join(tmp, "project", ".claude")), "nothing is created"
    finally:
        skills.source_dir = saved


def test_destination_per_agent_and_scope():
    with workdir() as tmp:
        project, home = os.path.join(tmp, "project"), os.path.join(tmp, "home")
        assert os.path.realpath(skills.destination()) == os.path.join(project, ".claude", "skills")
        assert os.path.realpath(skills.destination("codex")) == os.path.join(project, ".agents", "skills")
        assert os.path.realpath(skills.destination("agents")) == os.path.join(project, ".agents", "skills")
        assert os.path.realpath(skills.destination("claude-code", True)) == os.path.join(home, ".claude", "skills")
        assert os.path.realpath(skills.destination("codex", True)) == os.path.join(home, ".agents", "skills")
        assert skills.destination("codex", True, os.path.join(tmp, "x")) == os.path.join(tmp, "x"), "--dest wins"


def test_install_reports_where_each_skill_went():
    with isolated(), bundle("alpha", "beta"), workdir() as tmp:
        code, out, err = run_main(["skills", "install"])
        assert code == 0, err
        data = json.loads(out)
        dest = os.path.join(tmp, "project", ".claude", "skills")
        assert (data["agent"], data["scope"], os.path.realpath(data["dest"])) == ("claude-code", "project", dest)
        assert _statuses(out) == {"alpha": "installed", "beta": "installed"}
        assert os.path.isfile(os.path.join(dest, "alpha", "reference", "notes.md"))
        manifest = json.load(open(os.path.join(dest, "alpha", skills.MANIFEST), encoding="utf-8"))
        assert manifest["installedBy"] == "gdn" and set(manifest["files"]) == {"SKILL.md", "reference/notes.md"}

        code, out, err = run_main(["skills", "install", "--agent", "codex", "--global"])
        assert code == 0 and json.loads(out)["scope"] == "global", err
        assert os.path.isfile(os.path.join(tmp, "home", ".agents", "skills", "beta", "SKILL.md"))


def test_reinstall_is_unchanged_then_updates_an_untouched_install():
    with isolated(), bundle("alpha") as root, workdir():
        assert run_main(["skills", "install"])[0] == 0
        code, out, _ = run_main(["skills", "install"])
        assert code == 0 and _statuses(out) == {"alpha": "unchanged"}
        _write(os.path.join(root, "alpha", "SKILL.md"), SKILL.format(name="alpha", description="newer"))
        code, out, _ = run_main(["skills", "install"])
        assert code == 0 and _statuses(out) == {"alpha": "updated"}
        with open(os.path.join(".claude", "skills", "alpha", "SKILL.md"), encoding="utf-8") as handle:
            assert "newer" in handle.read()


def test_an_edited_skill_is_kept_until_force():
    with isolated(), bundle("alpha") as root, workdir():
        assert run_main(["skills", "install"])[0] == 0
        installed = os.path.join(".claude", "skills", "alpha", "SKILL.md")
        _write(installed, "my own edits\n")
        _write(os.path.join(root, "alpha", "SKILL.md"), SKILL.format(name="alpha", description="newer"))
        code, out, err = run_main(["skills", "install"])
        assert code == 1 and _statuses(out) == {"alpha": "kept"} and "--force" in err, err
        assert open(installed, encoding="utf-8").read() == "my own edits\n", "the edit survives"
        code, out, err = run_main(["skills", "install", "--force"])
        assert code == 0 and _statuses(out) == {"alpha": "replaced"}, err
        assert "newer" in open(installed, encoding="utf-8").read()


def test_a_skill_gdn_did_not_install_is_kept():
    with isolated(), bundle("alpha"), workdir():
        _write(os.path.join(".claude", "skills", "alpha", "SKILL.md"), "someone else's alpha\n")
        code, out, _ = run_main(["skills", "install"])
        assert code == 1 and _statuses(out) == {"alpha": "kept"}


def test_force_replaces_a_link_without_touching_its_target():
    with isolated(), bundle("alpha"), workdir() as tmp:
        elsewhere = os.path.join(tmp, "elsewhere", "alpha")
        _write(os.path.join(elsewhere, "SKILL.md"), "linked copy\n")
        os.makedirs(os.path.join(".claude", "skills"))
        os.symlink(elsewhere, os.path.join(".claude", "skills", "alpha"))
        code, out, _ = run_main(["skills", "install"])
        assert code == 1 and _statuses(out) == {"alpha": "kept"}
        code, out, err = run_main(["skills", "install", "--force"])
        assert code == 0 and _statuses(out) == {"alpha": "replaced"}, err
        assert not os.path.islink(os.path.join(".claude", "skills", "alpha"))
        assert open(os.path.join(elsewhere, "SKILL.md"), encoding="utf-8").read() == "linked copy\n"


def test_dest_overrides_agent_and_scope():
    with isolated(), bundle("alpha"), workdir() as tmp:
        target = os.path.join(tmp, "custom")
        code, out, err = run_main(["skills", "install", "--dest", target])
        assert code == 0, err
        data = json.loads(out)
        assert (data["agent"], data["scope"], data["dest"]) == (None, "dest", target)
        assert os.path.isfile(os.path.join(target, "alpha", "SKILL.md"))


def test_the_repository_skills_parse_when_present():
    """On a branch that carries skills/, every SKILL.md has a name and a description."""
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "skills")
    if not os.path.isdir(root):
        import unittest
        raise unittest.SkipTest("this branch carries no skills/ directory")
    saved = skills.source_dir
    skills.source_dir = lambda: root
    try:
        rows = skills.bundled()
    finally:
        skills.source_dir = saved
    assert rows, "skills/ holds no skill"
    for row in rows:
        assert row["name"] == os.path.basename(row["path"]) and row["description"], row


if __name__ == "__main__":
    from _runner import run

    raise SystemExit(run(globals()))
