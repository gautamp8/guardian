# gdn

Command line interface to a Hedera Guardian instance. Authenticates once
against a named instance and exposes the operations that would otherwise
require the policy editor, so a script or an agent can drive Guardian the way
it drives any other cloud tool.

## Install

No packaging step, no third-party dependency. Put `gdn/bin` on `PATH`:

```bash
export PATH="$(pwd)/gdn/bin:$PATH"
gdn --version
```

Requires Python 3.9 or later.

## Use

```bash
gdn login --url https://guardian.example.org --username sr --password -
gdn whoami
gdn policy list --table
gdn schema preview design.xlsx
gdn schema import design.xlsx --policy <policyId>
gdn policy dry-run <policyId>
gdn block map <policyId>
gdn test start <policyId> <testId>
```

Output is JSON on stdout, so it pipes into `jq`. `--table` prints a human
summary instead. Errors go to stderr with the next action on a second line.

| Exit | Meaning |
|---|---|
| 0 | success |
| 1 | the operation failed, or the server refused it |
| 2 | the caller made a mistake, or is not authenticated |
| 3 | the instance could not be reached |

## Commands

88 commands. `gdn --help` lists the groups, `gdn <group> --help` the commands.

| Group | Commands |
|---|---|
| session | `login` `logout` `whoami` `profiles` `use` `about` `ping` |
| `schema` | `list` `show` `tree` `sample` `preview` `import` `export` `template` `publish` `delete` |
| `policy` | `list` `show` `create` `update` `import` `import-message` `preview` `validate` `export` `delete` `dry-run` `draft` `publish` `discontinue` `restart` `artifacts` `transactions` `documents` `navigation` `groups` `tokens` `categories` |
| `block` | `about` `tree` `map` `show` `send` `history` `external` |
| `user` | `create` `list` `login` `role` |
| `savepoint` | `list` `create` `restore` `rename` `delete` |
| `record` | `status` `start` `stop` `actions` `replay` `replay-stop` `results` `details` |
| `test` | `list` `add` `start` `stop` `details` `delete` |
| `tool` | `list` `show` `import` `export` `validate` |
| `module` | `list` `show` `import` `export` |
| `artifact` `token` `trustchain` | `list` `show`, plus `upload` and `delete` for artifacts |
| escape hatch | `task` `raw` `selftest` |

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

A hosted instance (Managed Guardian Service) authenticates an email rather than
a username, and one email can address several accounts. `gdn` detects this,
lists the accounts, and takes `--user-id`.

Named profiles address several instances. Logging in makes that profile
current; `gdn use <name>` switches back.

```bash
gdn --profile staging login --url https://staging.example.org --username sr
gdn use default
```

For CI or an agent sandbox, set `GUARDIAN_URL`, `GUARDIAN_USERNAME` and
`GUARDIAN_TOKEN`. Environment values take precedence over the stored profile,
so nothing needs to be written to disk.

No instance is built in. A profile carries its own URL once `gdn login --url`
has been run; `GUARDIAN_DEFAULT_URL` sets one for a fresh profile.

## Testing

```bash
gdn selftest                    # read-only, safe on any instance
gdn selftest --write            # adds a create/delete lifecycle
gdn selftest --write --bundle base.policy --workbook schemas.xlsx
```

Every check runs through the real argument parser and takes the real exit code.
An empty answer counts as a failure, not a pass. The write pass deletes
everything it creates, including after a failure.

## Documentation

`SKILL.md` is the agent-facing contract: the command surface, the workbook
column format, and the Guardian behaviours that cost time when they are not
known in advance. Point a coding agent at that file and it can operate Guardian
without further instruction.

Long-form documentation is in [`docs/gdn/`](../docs/gdn/README.md), including
[Guardian behaviours worth knowing](../docs/gdn/guardian-behaviours.md), which
is worth reading before reaching for `curl`.

## Layout

```
gdn/errors.py     the one exception type, and how a failure becomes a sentence
gdn/transport.py  HTTP: retries, deadlines, redirects, pagination, task polling
gdn/client.py     the REST surface, one method per operation
gdn/cli.py        the command tree
gdn/selftest.py   the live harness
gdn/SKILL.md      agent contract
gdn/bin/gdn       shim; put this directory on PATH
```
