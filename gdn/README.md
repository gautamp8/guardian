# gdn

gdn is a command line client for a running Hedera Guardian instance. You log in once, and gdn calls Guardian's REST API to work with schemas, policies, dry runs, workflow blocks and recorded tests. Commands output JSON and return distinct exit codes, so people, scripts and coding agents can all use it.

`gdn` is not the TypeScript Guardian CLI in `guardian-cli/`, which manages a Guardian deployment. For the difference between the two, see [the overview](../docs/gdn/README.md#how-gdn-differs-from-guardian-cli). The full documentation is in [`docs/gdn/`](../docs/gdn/README.md).

## Install

gdn requires Python 3.8 or later and either [uv](https://docs.astral.sh/uv/) or [pipx](https://pipx.pypa.io/), with no other dependencies.

```bash
uv tool install "git+https://github.com/gautamp8/guardian@feat/gdn-cli#subdirectory=gdn"
gdn --version
```

The first install fetches the whole Guardian repository, which took about 9 minutes in testing. Installing from a sparse clone takes seconds; see [Installing gdn](../docs/gdn/installation.md#install-from-a-clone). With pipx, pass the same argument: `pipx install "git+https://..."`. From a clone, run `uv tool install ./gdn` to install it, or add `gdn/bin` to `PATH` to run it in place. See [Installing gdn](../docs/gdn/installation.md) to upgrade or remove it.

## Log in

For a self-hosted Guardian instance, log in with a username:

```bash
gdn login --url https://guardian.example.org --username <username>
```

For Managed Guardian Service, log in with the account's email instead:

```bash
gdn --profile mgs login --url https://guardianservice.app --username you@example.com
```

gdn prompts for the password and stores a session in `~/.guardian/` without saving the password. If one email belongs to several accounts, gdn lists them so you can choose one with `--user-id`. See [Logging in](../docs/gdn/authentication.md) for profiles, session expiry and environment variables.

## Use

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

Run `gdn --help` to list the command groups, or see the [command reference](../docs/gdn/command-reference.md) for all 94 commands.

Commands use these exit codes:

| Exit code | Meaning |
|---|---|
| 0 | The operation succeeded. |
| 1 | The operation failed, or the server refused it. |
| 2 | The caller made a mistake, or is not authenticated. |
| 3 | The instance could not be reached. |

## For coding agents

[`SKILL.md`](SKILL.md) teaches a coding agent how to operate Guardian with gdn, covering the commands, the workbook format and the Guardian behaviours that cost time when not known in advance. [`AGENTS.md`](AGENTS.md) is for an agent that changes gdn itself.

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
bin/gdn         runs gdn from a checkout; put bin/ on PATH
scripts/        generates docs/gdn/command-reference.md
tests/          offline tests (pytest, or run each file with python3)
SKILL.md        the agent skill for using gdn
AGENTS.md       notes for changing gdn (CLAUDE.md points here)
```
