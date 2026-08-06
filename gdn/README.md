# gdn

Command line interface to a Hedera Guardian instance. Authenticates once
against a named instance and exposes the operations that would otherwise
require the policy editor, so a script or an agent can drive Guardian the way
it drives any other cloud tool.

## Install

No packaging step. Put `gdn/bin` on `PATH`:

```bash
export PATH="$(pwd)/gdn/bin:$PATH"
gdn --version
```

Requires Python 3.9 or later. No third-party dependencies.

## Use

```bash
gdn login --url https://guardian.example.org --username sr --password -
gdn whoami
gdn policy list --table
gdn schema preview design.xlsx
gdn schema import design.xlsx --policy <policyId>
gdn policy dry-run <policyId>
gdn test start <policyId> <testId>
```

Output is JSON on stdout, so it pipes into `jq` or a script. `--table` prints a
human summary instead. Errors go to stderr.

| Exit | Meaning |
|---|---|
| 0 | success |
| 1 | the request failed or the server refused it |
| 2 | usage error, missing file, or not authenticated |

## Commands

| Group | Commands |
|---|---|
| session | `login` `logout` `whoami` `profiles` `ping` |
| schema | `list` `preview` `import` `export` |
| policy | `list` `show` `create` `import` `validate` `export` `delete` `dry-run` `draft` `artifacts` `restart` |
| user | `create` `list` `login` |
| block | `show` `send` |
| test | `list` `add` `start` `details` |
| escape hatch | `raw <METHOD> <path> [--data ...]` |

Shared flags work before or after the subcommand: `--profile`, `--url`,
`--table`, `--timeout`.

## Credentials

`gdn login` exchanges a password for a session and stores the tokens. The
password is never written to disk.

```
~/.guardian/config.json       profiles and the current selection
~/.guardian/credentials.json  access and refresh tokens, mode 0600
```

Access tokens are short-lived. When one expires the refresh token is exchanged
for a new one automatically and the request is retried once, so a long run does
not fail partway through.

Named profiles address several instances:

```bash
gdn --profile staging login --url https://staging.example.org --username sr
gdn --profile staging policy list
```

For CI or an agent sandbox, set `GUARDIAN_URL`, `GUARDIAN_USERNAME` and
`GUARDIAN_TOKEN` in the environment. Environment values take precedence over
the stored profile, so nothing needs to be written to disk.

## For agents

`SKILL.md` is the agent-facing contract: the command surface, the workbook
column format, and the Guardian behaviours that cost time when they are not
known in advance. Point a coding agent at that file and it can operate Guardian
without further instruction.

## Layout

```
gdn/config.py   profiles and credential storage
gdn/client.py   the REST surface
gdn/cli.py      command tree
gdn/SKILL.md    agent contract
gdn/bin/gdn     shim; put this directory on PATH
```
