# gdn

gdn is a command-line client for a running Hedera Guardian instance. You log in once, and gdn calls Guardian's REST API to work with schemas, policies, dry runs, workflow blocks and recorded tests. Commands output JSON and return distinct exit codes, so people, scripts and coding agents can all use it.

gdn is a community tool maintained by CarbonMarketsHQ and is not an official Hashgraph package. It is also separate from the TypeScript Guardian CLI in `guardian-cli/`, which manages a Guardian deployment. See [the overview](../docs/gdn/README.md#how-gdn-differs-from-guardian-cli) for the difference, and [`docs/gdn/`](../docs/gdn/README.md) for the full documentation.

## Getting started

gdn requires Python 3.8 or later and either [uv](https://docs.astral.sh/uv/) or [pipx](https://pipx.pypa.io/), with no other dependencies.

```bash
uv tool install gdn          # or: pipx install gdn
gdn login                    # the Managed Guardian Service, by email
gdn skills install           # the agent skills, for Claude Code in this project
```

For the Managed Guardian Service, `gdn login` asks for your email and password and stores a session in `~/.guardian/` without saving the password. For a self-hosted Guardian instance, log in with its URL and a username instead:

```bash
gdn login --url https://guardian.example.org --username <username>
```

`gdn setup` runs the same steps in turn and can also fetch Guardian's docs and source for an agent to read (`gdn source fetch`). See [Installing gdn](../docs/gdn/installation.md) to install the latest commit from the repository, [Logging in](../docs/gdn/authentication.md) for profiles, session expiry and environment variables, and [Setting up gdn for an agent](../docs/gdn/setup.md) for the skills and the source.

## Usage

[A first session](../docs/gdn/first-session.md) walks through these commands with a real policy:

```bash
gdn whoami
gdn policy list --table
gdn schema preview schemas.xlsx
gdn schema import schemas.xlsx --policy <policyId>
gdn policy dry-run <policyId>
gdn block map <policyId>
gdn block send <policyId> <tag> document.json
```

Run `gdn --help` to list the command groups, or see the [command reference](../docs/gdn/command-reference.md) for all 100 commands.

Commands return these exit codes:

| Exit code | Meaning |
|---|---|
| 0 | The operation succeeded. |
| 1 | The operation failed, or the server refused it. |
| 2 | The caller made a mistake or is not authenticated. |
| 3 | The instance could not be reached. |

## For coding agents

`gdn skills install` copies the bundled skills that teach a coding agent to operate Guardian with gdn and to digitise a methodology into a policy. By default it places them in `.claude/skills/`. Pass `--agent codex` or `--agent agents` for `.agents/skills/`, or `--global` for your home directory. `gdn skills list` names them.

The skills live in [`skills/`](../skills/README.md). [`skills/gdn/SKILL.md`](../skills/gdn/SKILL.md) covers gdn's commands, the workbook format and the Guardian behaviours that cost time when not known in advance, and the other skills use gdn to digitise a methodology.

[`AGENTS.md`](AGENTS.md) is for an agent that changes gdn itself.

## Layout

```
errors.py       the exception type, and how a failure becomes a sentence
transport.py    HTTP: retries, deadlines, redirects, pagination, task polling
client.py       the REST surface, one method per operation
cli.py          the command tree
config.py       profiles and stored sessions
selftest.py     the live test harness (`gdn selftest`)
samples.py      filling blank fields in test documents
fingerprint.py  comparing a live policy with an exported bundle
skills.py       listing and installing the bundled agent skills
source.py       fetching Guardian's docs and source with git
hatch_build.py  build hooks: bundle ../skills, rewrite README links for PyPI
bin/gdn         runs gdn from a checkout; put bin/ on PATH
scripts/        generates docs/gdn/command-reference.md
tests/          offline tests (pytest, or run each file with python3)
AGENTS.md       notes for changing gdn (CLAUDE.md points here)
```
