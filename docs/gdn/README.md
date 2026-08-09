# gdn — Guardian from the command line

`gdn` drives a Guardian instance over its REST API. Every operation the policy
editor performs has a command, so digitizing a methodology, running it in dry
run, and checking the result can all be scripted.

It is written for two callers: an operator who wants a shell instead of a
browser, and a coding agent that needs machine-readable output and exit codes
it can branch on.

{% hint style="info" %}
Not to be confused with [Guardian CLI](../guardian-cli/GuardianCli.md), which
manages a Guardian **deployment** — cloning the repository, starting
containers. `gdn` talks to a **running** instance over HTTP.
{% endhint %}

## Install

There is no packaging step and no third-party dependency. Put `gdn/bin` on
`PATH`:

```bash
export PATH="$(pwd)/gdn/bin:$PATH"
gdn --version
```

Python 3.9 or later.

## First run

```bash
gdn login --url https://guardian.example.org --username sr --password -
gdn whoami
gdn policy list --table
```

`--password -` reads from `GUARDIAN_PASSWORD` if it is set, and otherwise
prompts. A password passed as a literal argument lands in the shell history and
the process table, so `gdn` will not read one from a non-interactive shell
without `GUARDIAN_PASSWORD`.

See [Authentication](authentication.md) for hosted instances, which use a
different login route.

## Output contract

JSON on stdout, diagnostics on stderr, meaning in the exit code. Parse the
JSON; do not scrape the table.

```bash
gdn policy list | jq -r '.[] | select(.status=="DRY-RUN") | .id'
```

| Exit | Meaning |
|---|---|
| 0 | success |
| 1 | the operation failed, or the server refused it |
| 2 | the caller made a mistake, or is not authenticated |
| 3 | the instance could not be reached |

Exit 1 and exit 2 are worth separating: 2 means changing the command will help,
1 means it will not.

Errors carry the next action on a second line:

```
$ gdn block map 6a683d29c5862acf0cfa44c2
gdn: the tag map needs a running policy, and this one is DRAFT
  → put it into dry run first with `gdn policy dry-run <policyId>`, or publish
    it. Guardian serves these routes from the running instance, and a draft has
    none
```

`--table` prints a human summary instead of JSON. Shared flags — `--profile`,
`--url`, `--table`, `--timeout` — work before or after the subcommand.

## What is covered

88 commands across these groups. Full list in the
[command reference](command-reference.md).

| Group | What it does |
|---|---|
| session | `login` `logout` `whoami` `profiles` `use` `about` `ping` |
| `schema` | list, inspect, generate a sample document, preview and import workbooks, export, publish |
| `policy` | the whole lifecycle: create, import, validate, dry run, publish, discontinue, delete |
| `block` | the block type catalogue, a policy's block tree, tag lookup, document submission, external MRV |
| `user` | dry run virtual users and their roles |
| `savepoint` | freeze and rewind dry run state |
| `record` | record a dry run session and replay it |
| `test` | attach a recording as a test and gate on its result |
| `tool` `module` | methodology tools and policy modules |
| `artifact` `token` `trustchain` | attachments, tokens, issued credentials |
| `task` | poll an asynchronous operation |
| `raw` | any endpoint not covered above |
| `selftest` | exercise the command surface against a live instance |

## Further reading

* [Authentication](authentication.md) — profiles, hosted instances, agents and CI
* [Command reference](command-reference.md) — every command and its arguments
* [Guardian behaviours worth knowing](guardian-behaviours.md) — the API quirks
  that cost an afternoon when you meet them by surprise
* [Testing](testing.md) — the built-in harness
