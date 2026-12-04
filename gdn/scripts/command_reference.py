"""Write docs/gdn/command-reference.md from gdn's own argument parser.

The reference is generated so that it cannot drift from the commands: every
command, argument and help string comes from `gdn.cli.build_parser()`. Run it
after adding or changing a command:

    python3 gdn/scripts/command_reference.py            # rewrite the reference
    python3 gdn/scripts/command_reference.py --check    # exit 1 if it is stale

`gdn/tests/test_reference.py` runs the check with the offline tests.
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
REFERENCE = os.path.join(ROOT, "docs", "gdn", "command-reference.md")

# Flags every command accepts; documented once in the introduction.
SHARED = {"help", "profile", "url", "table", "timeout"}

INTRO = """\
# Command reference

This page is generated from gdn's argument parser by
`gdn/scripts/command_reference.py`, so it lists exactly the commands gdn has.
`gdn <command> --help` prints the same information in the terminal.

Every command also accepts four shared flags, before or after the command name:

| Flag | Effect |
|---|---|
| `--profile NAME` | use this named profile instead of the current one |
| `--url URL` | send this one call to another instance URL |
| `--table` | print a table for people instead of JSON |
| `--timeout SECONDS` | how long to wait for a response (default 60; imports and exports use 600) |

In a synopsis, `<name>` is a positional argument, `[...]` is optional, and `...`
after an option means it can be repeated. Commands that delete, publish or
discontinue refuse to run without `--yes`. Exit codes are listed in the
[gdn overview](README.md#output-and-exit-codes).
"""


# Where a shared flag means something more for one command, say so under it.
NOTES = {
    ("login",): "For `login`, `--url` is the instance to sign in to and is saved in the profile, and "
                "`--profile` names the profile the session is saved under (default: `GUARDIAN_PROFILE`, "
                "or `default`). The profile you log in to becomes the current one.",
}


def _subparsers(parser: argparse.ArgumentParser) -> Tuple[Dict[str, argparse.ArgumentParser], Dict[str, str]]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            helps = {a.dest: a.help or "" for a in action._choices_actions}
            return dict(action.choices), helps
    return {}, {}


def _options(parser: argparse.ArgumentParser) -> List[argparse.Action]:
    return [a for a in parser._actions if a.dest not in SHARED
            and not isinstance(a, argparse._SubParsersAction)]


def _value(action: argparse.Action) -> str:
    return action.metavar or action.dest.upper()


def _synopsis(path: List[str], parser: argparse.ArgumentParser) -> str:
    parts = ["gdn"] + path
    for action in _options(parser):
        if not action.option_strings:
            name = f"<{action.metavar or action.dest}>"
            parts.append(f"[{name}]" if action.nargs == "?" else name)
            continue
        flag = action.option_strings[-1]
        if action.nargs == 0:
            text = flag
        elif action.nargs == "?":
            text = f"{flag} [{_value(action)}]"
        else:
            text = f"{flag} {_value(action)}"
        if isinstance(action, argparse._AppendAction):
            parts.append(f"[{text}]...")
        elif action.required:
            parts.append(text)
        else:
            parts.append(f"[{text}]")
    return " ".join(parts)


def _argument_line(action: argparse.Action) -> str:
    if action.option_strings:
        flag = action.option_strings[-1]
        name = flag if action.nargs == 0 else f"{flag} {_value(action)}"
    else:
        name = f"<{action.metavar or action.dest}>"
    notes = []
    if action.help:
        notes.append(action.help)
    if action.choices:
        notes.append("one of " + ", ".join(str(c) for c in action.choices))
    if action.option_strings and action.required:
        notes.append("required")
    if isinstance(action, argparse._AppendAction) and "repeatable" not in (action.help or ""):
        notes.append("repeatable")
    default = action.default
    if default not in (None, False, argparse.SUPPRESS) and action.nargs != 0:
        notes.append(f"default {default}")
    if action.nargs == "?" and action.const is not None and action.option_strings:
        notes.append(f"{action.const} when given without a value")
    return f"* `{name}`" + (": " + "; ".join(notes) if notes else "")


def _command(path: List[str], parser: argparse.ArgumentParser, help_text: str) -> List[str]:
    lines = [f"### gdn {' '.join(path)}", "", (help_text[:1].upper() + help_text[1:]).rstrip(".") + ".", "",
             "```", _synopsis(path, parser), "```", ""]
    # A positional with nothing to say beyond its name adds only noise.
    args = [a for a in _options(parser) if a.option_strings or a.help or a.choices]
    if args:
        lines += [_argument_line(a) for a in args] + [""]
    if tuple(path) in NOTES:
        lines += [NOTES[tuple(path)], ""]
    return lines


def _anchor(path: List[str]) -> str:
    return "gdn-" + "-".join(path)


def render() -> str:
    root = __import__("gdn.cli", fromlist=["build_parser"]).build_parser()
    top, top_help = _subparsers(root)

    # Commands that sit directly under `gdn` are grouped by where they appear:
    # those before the first group are about the session and the instance, the
    # rest are utilities.
    sections: List[Tuple[str, str, List[Tuple[List[str], argparse.ArgumentParser, str]]]] = []
    session: List[Tuple[List[str], argparse.ArgumentParser, str]] = []
    utilities: List[Tuple[List[str], argparse.ArgumentParser, str]] = []
    seen_group = False
    for name, parser in top.items():
        subs, sub_help = _subparsers(parser)
        if subs:
            seen_group = True
            sections.append((name, top_help[name], [([name, s], p, sub_help[s]) for s, p in subs.items()]))
        else:
            (utilities if seen_group else session).append(([name], parser, top_help[name]))
    sections.insert(0, ("Session and instance", "", session))
    sections.append(("Utilities", "", utilities))

    total = sum(len(cmds) for _, _, cmds in sections)
    out = [INTRO, f"gdn {_version()} has {total} commands.", "", "| Group | Commands |", "|---|---|"]
    for title, _, cmds in sections:
        links = " ".join(f"[`{' '.join(p)}`](#{_anchor(p)})" for p, _, _ in cmds)
        out.append(f"| {title if title[0].isupper() else '`' + title + '`'} | {links} |")
    out.append("")
    for title, help_text, cmds in sections:
        heading = title if title[0].isupper() else f"{title}: {help_text}"
        out += [f"## {heading}", ""]
        for path, parser, cmd_help in cmds:
            out += _command(path, parser, cmd_help)
    return "\n".join(out).rstrip() + "\n"


def _version() -> str:
    from gdn import __version__

    return __version__


def main(argv: List[str]) -> int:
    sys.path.insert(0, ROOT)
    text = render()
    if "--check" in argv:
        try:
            with open(REFERENCE, encoding="utf-8") as fh:
                current = fh.read()
        except OSError:
            current = ""
        if current != text:
            print(f"{os.path.relpath(REFERENCE, ROOT)} is stale; run python3 gdn/scripts/command_reference.py",
                  file=sys.stderr)
            return 1
        return 0
    with open(REFERENCE, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(f"wrote {os.path.relpath(REFERENCE, ROOT)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
