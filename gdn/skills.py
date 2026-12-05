"""The agent skills that ship with gdn, and installing them where an agent reads them.

The skills live in the repository's `skills/` directory. A wheel carries them as
`gdn/_skills/` (hatch_build.py copies them in); a clone reads `skills/` directly.

    gdn skills list
    gdn skills install [--agent claude-code|codex|agents] [--global] [--dest DIR] [--force]

Install copies each skill into `<dest>/<name>/` and records the SHA-256 of every
file it wrote in `<dest>/<name>/.gdn-skill.json`. On the next install, a skill
whose files still match that record is updated in place. A skill edited since,
or one gdn did not install, is kept unless `--force` is given, so an install
never discards someone's changes without being told to.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from typing import Dict, List, Optional, Tuple

from .errors import GuardianError, UsageError

MANIFEST = ".gdn-skill.json"

# Project-scope directory (relative to the current directory) and user-scope
# directory for each agent. Codex reads `.agents/skills` in every directory from
# where it starts up to the repository root, and `$HOME/.agents/skills` for the
# user (https://developers.openai.com/codex/skills). `agents` is the same
# cross-agent directory under its own name.
AGENT_DIRS: Dict[str, Tuple[str, str]] = {
    "claude-code": (os.path.join(".claude", "skills"), os.path.join("~", ".claude", "skills")),
    "codex": (os.path.join(".agents", "skills"), os.path.join("~", ".agents", "skills")),
    "agents": (os.path.join(".agents", "skills"), os.path.join("~", ".agents", "skills")),
}
DEFAULT_AGENT = "claude-code"


def source_dir() -> Optional[str]:
    """Where the bundled skills are: inside the installed package, else beside it in a clone."""
    here = os.path.dirname(os.path.abspath(__file__))
    for candidate in (os.path.join(here, "_skills"), os.path.join(os.path.dirname(here), "skills")):
        if os.path.isdir(candidate) and any(
            os.path.isfile(os.path.join(candidate, entry, "SKILL.md")) for entry in os.listdir(candidate)
        ):
            return candidate
    return None


def _no_skills() -> GuardianError:
    return GuardianError(
        "this gdn carries no agent skills",
        0,
        hint="gdn from PyPI carries them (`uv tool install gdn`); this one was built from a "
        "checkout without the repository's skills/ directory",
    )


def _frontmatter(path: str) -> Dict[str, str]:
    """`key: value` lines of a SKILL.md front matter block, read as leniently as agents read them."""
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    out: Dict[str, str] = {}
    key = ""
    for line in text[3:end].splitlines():
        if line.startswith((" ", "\t")) and key:
            out[key] = (out[key] + " " + line.strip()).strip()
            continue
        name, sep, value = line.partition(":")
        if sep and name.strip():
            key = name.strip()
            value = value.strip()
            if value in (">", "|", ">-", "|-"):
                value = ""
            out[key] = value.strip('"').strip("'")
    return out


def bundled() -> List[Dict[str, str]]:
    """Each bundled skill: name, description and the directory it is read from."""
    root = source_dir()
    if root is None:
        raise _no_skills()
    out = []
    for entry in sorted(os.listdir(root)):
        skill_md = os.path.join(root, entry, "SKILL.md")
        if not os.path.isfile(skill_md):
            continue
        meta = _frontmatter(skill_md)
        out.append({
            "name": meta.get("name") or entry,
            "description": " ".join((meta.get("description") or "").split()),
            "path": os.path.join(root, entry),
        })
    return out


def destination(agent: Optional[str] = None, global_: bool = False, dest: Optional[str] = None) -> str:
    """The skills directory to install into. `dest` wins over agent and scope."""
    if dest:
        return os.path.abspath(os.path.expanduser(dest))
    agent = agent or DEFAULT_AGENT
    if agent not in AGENT_DIRS:
        raise UsageError(f"unknown agent {agent!r}", "choose one of: " + ", ".join(AGENT_DIRS))
    project, home = AGENT_DIRS[agent]
    return os.path.abspath(os.path.expanduser(home) if global_ else project)


def _files(directory: str) -> Dict[str, str]:
    """Relative path -> SHA-256 for every file under a directory, the manifest excepted."""
    out = {}
    for base, dirs, files in os.walk(directory):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(files):
            if name == MANIFEST or name.endswith((".pyc", ".pyo")):
                continue
            full = os.path.join(base, name)
            with open(full, "rb") as handle:
                digest = hashlib.sha256(handle.read()).hexdigest()
            out[os.path.relpath(full, directory).replace(os.sep, "/")] = digest
    return out


def _recorded(target: str) -> Optional[Dict[str, str]]:
    path = os.path.join(target, MANIFEST)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    files = data.get("files") if isinstance(data, dict) else None
    return files if isinstance(files, dict) else None


def _copy(source: str, target: str, version: str) -> None:
    # `npx skills add` links a skill into an agent's directory rather than
    # copying it. Replacing one removes the link, never what it points to.
    if os.path.islink(target) or os.path.isfile(target):
        os.remove(target)
    elif os.path.isdir(target):
        shutil.rmtree(target)
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", MANIFEST))
    with open(os.path.join(target, MANIFEST), "w", encoding="utf-8") as handle:
        json.dump({"installedBy": "gdn", "gdnVersion": version, "files": _files(target)}, handle, indent=1)
        handle.write("\n")


def install(dest_dir: str, force: bool = False, version: str = "") -> List[Dict[str, str]]:
    """Install every bundled skill into `dest_dir`. Returns one row per skill.

    status is one of: installed, updated, unchanged, replaced (with --force),
    kept (edited since it was installed, or not installed by gdn).
    """
    skills = bundled()
    os.makedirs(dest_dir, exist_ok=True)
    rows = []
    for skill in skills:
        target = os.path.join(dest_dir, skill["name"])
        row = {"name": skill["name"], "path": target}
        if not os.path.lexists(target):
            _copy(skill["path"], target, version)
            row["status"] = "installed"
        else:
            current = _files(target) if os.path.isdir(target) else {}
            if current == _files(skill["path"]):
                row["status"] = "unchanged"
            elif not os.path.islink(target) and os.path.isdir(target) and current == _recorded(target):
                _copy(skill["path"], target, version)
                row["status"] = "updated"
            elif force:
                _copy(skill["path"], target, version)
                row["status"] = "replaced"
            else:
                row["status"] = "kept"
        rows.append(row)
    return rows
