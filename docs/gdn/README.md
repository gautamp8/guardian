# gdn: Guardian from the command line

`gdn` is a command-line client for a running Guardian instance. It logs in once, keeps the session, and calls Guardian's REST API for you. From a terminal or a script, you can list and import schemas, import and validate policies, put a policy into dry run, submit documents to workflow blocks by tag, record and replay a test, and read what a dry run produced. This lets you digitise and test a methodology without using the policy editor.

It serves two kinds of user: people who would rather work in a shell than click through the browser, and coding agents that need output they can parse and exit codes they can act on. Both get the same commands. For coding agents, it also installs agent skills that teach how to digitise a methodology with gdn, and can fetch Guardian's docs and source for them to read.

By default, gdn connects to Managed Guardian Service at `https://guardianservice.app`, where you log in with an email. It also works with a self-hosted Guardian instance, where you log in with a username. gdn has been used with Guardian 3.7 and 3.8.

gdn is a community tool maintained by CarbonMarketsHQ. It is not an official Hashgraph package.

## How gdn differs from Guardian CLI

The repository already has a [Guardian CLI](../developer-tools-and-resources/guardian-cli.md) in `guardian-cli/`. The two tools do different jobs and can be used side by side.

| | Guardian CLI | gdn |
|---|---|---|
| What it works on | A Guardian deployment: the source checkout, its build, and the Docker or PM2 processes | A Guardian instance that is already running, whoever runs it |
| Typical commands | `create`, `use`, `build`, `start`, `stop`, `destroy`, `publish-policies`, `deploy-contract`, `create-topic` | `login`, `schema import`, `policy import`, `policy dry-run`, `block send`, `test start` |
| What it talks to | The repository, Docker or PM2, Hedera directly for contracts and topics, and Guardian's API to publish a folder of policies | Guardian's REST API only |
| Language and install | TypeScript, built and linked with npm | Python 3.8 or later, standard library only, installed with uv or pipx |

Use Guardian CLI to set up and operate the platform. Use gdn to author and test policies on a running instance.

## Quick start

Install gdn from PyPI, log in to Managed Guardian Service, install the agent skills, and list policies:

```bash
uv tool install gdn          # or: pipx install gdn
gdn login                    # asks for your email and password
gdn skills install           # the agent skills, for Claude Code in this project
gdn policy list --table
```

`gdn login` stores a session, never the password. For a self-hosted Guardian instance, run `gdn login --url https://guardian.example.org --username <username>` instead.

See [Installing gdn](installation.md) for installing the latest commit, upgrades and removal, and [Logging in](authentication.md) for profiles and environment variables. [Setting up gdn for an agent](setup.md) covers the skills, Guardian's source and `gdn setup`.

## Output and exit codes

By default, every command prints JSON on stdout and sends diagnostics to stderr:

```bash
gdn policy list | jq -r '.[] | select(.status=="DRY-RUN") | .id'
```

Use `--table` to print a summary for people instead of JSON. The shared flags `--profile`, `--url`, `--table` and `--timeout` can go before or after the command name.

The outcome is in the exit code, so a script never has to read the diagnostics to know what happened:

| Exit code | Meaning |
|---|---|
| 0 | Success |
| 1 | The operation failed, or the server refused it |
| 2 | The caller made a mistake, or is not authenticated |
| 3 | The instance could not be reached |

Exit codes 1 and 2 are separated so a caller knows how to respond: exit 2 means a different command or a fresh login will help, while exit 1 means repeating the same command will not.

Every error prints what to try next on a second line:

```
$ gdn block map 65f0c0ffee0000000000abcd
gdn: the tag map needs a running policy, and this one is DRAFT
  → put it into dry run first with `gdn policy dry-run <policyId>`, or publish
    it. Guardian serves these routes from the running instance, and a draft has
    none
```

## Commands

gdn has 100 commands. `gdn --help` lists the groups, `gdn <group> --help` lists the commands in a group, and the [command reference](command-reference.md) documents every command with its arguments.

| Group | What it covers |
|---|---|
| session | `login`, `logout`, `whoami`, `profiles`, `use`, `about`, `ping` |
| `skills`, `source`, `setup` | Install the agent skills, fetch Guardian's docs and source, and do both after logging in |
| `schema` | List and inspect schemas, generate a sample document, preview and import a workbook, and export or publish schemas |
| `policy` | The policy lifecycle: create, import, validate, dry run, publish, discontinue, delete, and read what a dry run produced |
| `block` | The catalogue of block types, a policy's block tree, the tag map, and submitting documents and external data |
| `user` | Dry run virtual users and their roles |
| `savepoint` | Save and restore dry run state |
| `record`, `test` | Record a dry run session, replay it and keep it as a test |
| `tool`, `module` | Methodology tools and policy modules |
| `artifact`, `token`, `trustchain` | Attached files, tokens and issued credentials |
| `payload` | Compare a payload's keys with a payload known to work |
| `task`, `raw`, `selftest` | Follow an asynchronous task, call any other API route and test gdn against an instance |

## Pages in this section

* [Installing gdn](installation.md): requirements, installation, upgrades and removal
* [Logging in](authentication.md): Managed Guardian Service and self-hosted logins, profiles, sessions and environment variables
* [Setting up gdn for an agent](setup.md): the agent skills, Guardian's docs and source, and `gdn setup`
* [A first session](first-session.md): from an empty terminal to submitting a document in dry run
* [Command reference](command-reference.md): every command and its arguments, generated from the code
* [Guardian behaviours worth knowing](guardian-behaviours.md): API behaviours gdn handles for you, and what they mean if you call the API yourself
* [Troubleshooting](troubleshooting.md): common errors and what to do about each
* [Testing gdn](testing.md): offline tests and the live self-test
