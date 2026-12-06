"""Build-time hooks for gdn. Nothing here is imported when gdn runs.

The agent skills live in the repository's `skills/` directory, beside this
package rather than inside it, so that `npx skills add` and a reader browsing
the repository find them where agents expect. The build hook copies them into
the package as `gdn/_skills`, where `gdn skills` reads them. It looks in two
places:

* `../skills`, when building from a clone or a git install with
  `#subdirectory=gdn` (both see the whole repository)
* `_skills/`, when building a wheel from an sdist, which carries the skills
  under that name because an sdist has no parent directory

A branch without `skills/` still builds. The package then carries no skills,
and `gdn skills install` says so.

The metadata hook gives PyPI a README whose links resolve. README.md's links
are relative, which works in the repository: `../docs/gdn/...` climbs to the
repository root, and `AGENTS.md` names a file beside it in gdn/. The published
description rewrites both kinds against `link-base` from pyproject.toml.
"""

from __future__ import annotations

import os
import re

from hatchling.builders.hooks.plugin.interface import BuildHookInterface
from hatchling.metadata.plugin.interface import MetadataHookInterface


def _skills_source(root: str):
    for candidate in (os.path.join(root, "_skills"), os.path.join(root, os.pardir, "skills")):
        candidate = os.path.normpath(candidate)
        if os.path.isdir(candidate) and any(
            os.path.isfile(os.path.join(candidate, entry, "SKILL.md")) for entry in os.listdir(candidate)
        ):
            return candidate
    return None


class SkillsBuildHook(BuildHookInterface):
    PLUGIN_NAME = "custom"

    def initialize(self, version, build_data):
        source = _skills_source(self.root)
        if source is None:
            return
        # The same target serves both distributions: the sdist keeps `_skills/`
        # at its root, and the wheel's `sources` mapping prefixes forced files
        # with `gdn/` as it does every other file, giving `gdn/_skills`.
        build_data["force_include"][source] = "_skills"


class ReadmeMetadataHook(MetadataHookInterface):
    PLUGIN_NAME = "custom"

    def update(self, metadata):
        with open(os.path.join(self.root, "README.md"), encoding="utf-8") as handle:
            text = handle.read()
        base = self.config.get("link-base", "")
        if base:
            text = re.sub(r"\]\(\.\./", "](" + base, text)
            # Whatever is still relative (no scheme, anchor or leading slash) sits in gdn/.
            text = re.sub(r"\]\((?![A-Za-z][A-Za-z0-9+.-]*:|#|/)", "](" + base + "gdn/", text)
        metadata["readme"] = {"content-type": "text/markdown", "text": text}
