---
name: guardian-cli
description: Operate a Hedera Guardian instance from the command line with `gdn`. Use this skill for any Guardian task — logging in to a self-hosted or hosted instance, listing and importing schemas, creating and validating policies, running a policy in dry run, submitting documents to workflow blocks by tag, recording and replaying sessions, and reading what a dry run produced. Covers authenticated operations and unauthenticated capability probing.
---

# Guardian CLI

`gdn` is the command line interface to a Guardian instance. Every operation the
policy editor performs has a command here, so no Guardian task requires driving
a browser.

Output is JSON on stdout. Errors go to stderr with the next action on a second
line, and set an exit code. Parse the JSON; do not scrape the human table.

| Exit | Meaning |
|---|---|
| 0 | success |
| 1 | the operation failed, or the server refused it |
| 2 | the caller made a mistake, or is not authenticated |
| 3 | the instance could not be reached |

Exit 2 means changing the command will help. Exit 1 means it will not.

## Before anything else

Check whether a session already exists. Do not prompt for a password if one
does.

```bash
gdn whoami          # exits 2 when no session is stored
gdn profiles        # which instances are configured, which is current, and whether each
                    # session is valid / refreshable / expired (read from the token, no network)
gdn ping            # what the instance exposes; works unauthenticated
```

`gdn ping` is the right first call when diagnosing a failure, because it
separates "the instance is unreachable" from "this account cannot do that".

## Authenticating

```bash
gdn login --url https://guardian.example.org --username <user> --password -
```

`--password -` reads `GUARDIAN_PASSWORD` if set, and otherwise prompts. It
refuses to prompt from a non-interactive shell rather than hanging. Never pass
a password as a literal argument: it lands in the shell history and the process
table.

**A hosted instance (Managed Guardian Service) logs in with an email, not a
username.** `gdn` picks the route automatically from the credential. When one
email addresses several accounts it lists them and exits 2; pass `--user-id`
with the one you want. Do not read that as a rejected password.

Logging in makes that profile current. Switch back explicitly:

```bash
gdn use default
gdn --profile staging policy list    # or address one for a single call
```

For an unattended run set `GUARDIAN_URL`, `GUARDIAN_USERNAME` and
`GUARDIAN_TOKEN`. A token in the environment is used as-is and is never
silently replaced by a stored session, so a scoped token stays scoped.

## Discovering a policy before touching it

```bash
gdn policy list                       # id, name, status
gdn policy show <policyId>            # the whole configuration
gdn block map <policyId>              # every tag against its block id
gdn block tree <policyId>             # the block hierarchy
gdn policy navigation <policyId>      # what each role sees
```

**`block map` is the call to reach for.** Resolving tags one at a time is a
request each; the map is one request for all of them.

## Writing a policy configuration

```bash
gdn block about --names               # every block type this instance knows
gdn block about requestVcDocumentBlock  # its inputs, events, children, controls
gdn policy export <policyId> --out base.policy   # start from a known-good one
gdn policy fingerprint <policyId> --bundle x.policy  # is the live policy this bundle? exits 1 when not
gdn policy validate policy.json       # exits 1 when invalid
```

`gdn policy validate` is the cheapest check available. Run it after any edit,
before import. The verdict is in `isValid`; the exit code carries it too.

## Schemas

```bash
gdn schema list --policy <policyId>   # that policy's schemas
gdn schema preview design.xlsx        # validate a workbook, no topic needed
gdn schema import design.xlsx --policy <policyId>
gdn schema sample <schemaId>          # an example document with the right keys
gdn schema sample <name> --bundle <file.policy> --fill-blanks fx.json --subtree <key> --out fx.json
                                      # fill a test document's blank text fields (offline), so every mapping is exercised
gdn schema template --out blank.xlsx  # the instance's own import template
```

**Schemas belong to a policy topic, not to the registry account topic.** The
account topic from `gdn whoami` is not a schema container. `gdn schema import`
requires `--policy` or `--topic` and exits 2 without one.

Always `preview` before `import`. A workbook that fails preview will fail
import, and import is not reversible without deleting the schema.

`gdn schema sample <schemaId>` is the fastest way to find out what a block will
accept. Every Guardian schema sets `additionalProperties: false`, so a document
carrying an undeclared field is rejected — sometimes silently.

The import workbook contract is ten columns:

```
Required Field | Field Type | Parameter | Visibility | Question |
Allow Multiple Answers | Answer | Default | Suggest | Key
```

with a header block above giving the schema name, description, type, and tool
linkage where the schema belongs to a tool. Enum fields name an enum sheet in
`Parameter`, and that sheet must exist in the workbook.

## Dry run

Dry run executes the policy without writing to Hedera, so no operator account
or token is consumed. This is the correct mode for testing.

```bash
gdn policy dry-run <policyId>         # exits 1 and lists errors if it refuses;
                                      # already in dry run: exit 0, "changed": false
gdn user create <policyId>            # a virtual user
gdn user login <policyId> <did>
gdn user role <policyId> "Project Proponent"
gdn block send <policyId> <tag> document.json
gdn policy artifacts <policyId>       # documents produced so far
gdn policy transactions <policyId>    # simulated Hedera calls
gdn policy restart <policyId>         # reset state
gdn policy draft <policyId>           # leave dry run
```

Savepoints make an iterative test loop cheap — freeze a state, break something,
rewind:

```bash
gdn savepoint create <policyId> --name "before submission"
gdn savepoint list <policyId>
gdn savepoint restore <policyId> <savepointId>
```

## Recording a test

```bash
gdn record start <policyId>
# ... drive the policy ...
gdn record stop <policyId> --out session.record
gdn test add <policyId> session.record
gdn test start <policyId> <testId>
gdn test details <policyId> <testId>   # exits 1 when the test failed
```

`gdn test details` sets the exit code from the result, so it gates a pipeline
directly without inspecting the JSON.

## Anything not covered

```bash
gdn raw GET /policies --param pageSize=5
gdn raw POST /policies/validate --data policy.json
gdn raw POST /some/path --data '{"key":"value"}'
```

`--data` takes a file path or inline JSON. The path is relative to `/api/v1`.

## Failure modes worth knowing

**Exit 2 "not authenticated"** — no session for the current profile. Run
`gdn login`. It does not mean the instance is down; confirm with `gdn ping`.

**Exit 2 "not permitted"** — authenticated but the wrong role. Schema, policy
and token operations need `STANDARD_REGISTRY`.

**Exit 2 "needs a running policy"** — block state, virtual users, savepoints,
recording and navigation are served by the running policy instance. A draft has
none. Put the policy in dry run first.

**Exit 3 "no response within Ns"** — Guardian answers nothing at all for a
policy id it does not hold, whether malformed or deleted. A malformed id is
caught before the request; a deleted one costs the full deadline. Check
`gdn policy list` before raising `--timeout`.

**Publishing is irreversible and a published policy cannot be deleted.** Only
`gdn policy discontinue` retires one. `gdn policy publish` refuses an invalid
policy rather than reporting the refusal as success, and returns the Hedera
`messageId` and `instanceTopicId` it actually got. The published status string
is `PUBLISH`, not `PUBLISHED`.

**A deleted policy is not deleted when the command returns a task id.**
`gdn policy delete` waits for the task by default. Only `--no-wait` returns
early, and then `gdn task <taskId> --wait` follows it.

**Guardian assigns a fresh UUID to every schema on import.** A policy
referencing schemas by IRI has to be updated after import, or matched by title.
An IRI does not survive a round trip.

**A schema import that reports success but produces no schema** usually means
the workbook's header block is malformed. Run `gdn schema preview` and read the
returned field list. `gdn schema import` verifies against the topic rather than
trusting the status code, because that route sometimes answers 500 after
succeeding.

**Lists are paginated and the body does not say so.** `gdn` reads to the end;
`curl` does not. One hosted instance holds 9,978 schemas behind a 100-row page.

**Exit 1 "the block's document validator refused the document"** — a
`documentValidatorBlock` (for example a monitoring report checked against its
project description) refused it before anything was saved. `gdn` lists each
failing condition, the ones that matched no source document first; fix those.
"No source documents matched filter(s)" means the lookup found nothing:
Guardian looks sources up through a field cache that keeps text only under 100
characters, so a filter on a long title never matches.

**File uploads are raw bodies typed `binary/octet-stream`**, except
`gdn artifact upload` and `gdn test add`, which are genuine multipart. Getting
this backwards gives 415, 422 `File in body is empty`, or 400 `The request
should be a form-data`. `gdn` handles it; it matters when reaching for `curl`.

## Verifying the tool itself

```bash
gdn selftest                # read-only, safe on any instance
gdn selftest --write        # adds a create/delete lifecycle, cleans up after itself
```
