"""Offline check that docs/gdn/command-reference.md matches the argument parser.

  fresh      the committed reference is what gdn/scripts/command_reference.py writes now
  complete   every command and every argument has help text, so the reference and
             `gdn <command> --help` say what each one is for

The reference sits outside the gdn package, so the check is skipped when the
package is tested without the rest of the repository.

Run: python3 gdn/tests/test_reference.py, or pytest gdn/tests
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gdn.cli import build_parser  # noqa: E402

SCRIPT = os.path.join(ROOT, "gdn", "scripts", "command_reference.py")


def _load():
    spec = importlib.util.spec_from_file_location("command_reference", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _commands(parser, path):
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            helps = {a.dest: a.help for a in action._choices_actions}
            for name, sub in action.choices.items():
                yield path + [name], helps.get(name), sub
                yield from _commands(sub, path + [name])


def test_reference_is_fresh():
    module = _load()
    if not os.path.exists(module.REFERENCE):
        raise unittest.SkipTest("docs/gdn/command-reference.md is not in this checkout")
    with open(module.REFERENCE, encoding="utf-8") as fh:
        current = fh.read()
    assert current == module.render(), "stale reference; run python3 gdn/scripts/command_reference.py"


def test_every_command_and_argument_has_help():
    missing = []
    for path, help_text, parser in _commands(build_parser(), []):
        if not help_text:
            missing.append(" ".join(path))
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction) or action.dest == "help":
                continue
            if not action.help:
                missing.append(f"{' '.join(path)} {action.option_strings or action.dest}")
    assert not missing, missing


if __name__ == "__main__":
    from _runner import run

    raise SystemExit(run(globals()))
