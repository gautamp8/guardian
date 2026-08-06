---
name: guardian-cli
description: Operate a Hedera Guardian instance from the command line with `gdn`. Use this skill for any Guardian task, including logging in, listing and importing schemas, creating and validating policies, running a policy in dry run, submitting documents to workflow blocks by tag, and replaying recorded policy tests. Covers both authenticated operations and unauthenticated capability probing.
---

# Guardian CLI

`gdn` is the command line interface to a Guardian instance. Every operation
that the policy editor performs has a command here, so no Guardian task
requires driving a browser.

Output is JSON on stdout. Errors go to stderr and set an exit code. Parse the
JSON; do not scrape the human table.

| Exit | Meaning |
|---|---|
| 0 | success |
| 1 | the request failed or the server refused it |
| 2 | usage error, missing file, or not authenticated |

## Before anything else

Check whether a session already exists. Do not prompt for a password if one
does.

```bash
gdn whoami          # exits 2 when no token is stored
gdn profiles        # which instances are configured, and which is current
gdn ping            # which routes the instance exposes; works unauthenticated
```

`gdn ping` is safe to run at any time and is the right first call when
diagnosing a failure, because it separates "the instance is unreachable" from
"this account cannot do that".

## Authenticating

```bash
gdn login --url https://guardian.example.org --username <user> --password -
```

`--password -` reads from `GUARDIAN_PASSWORD` if set, and otherwise prompts.
Never pass a password as a literal argument in a shared environment; it lands
in the shell history and the process table.

The token is written to `~/.guardian/credentials.json` with owner-only
permissions. `gdn logout` discards it.

For an unattended run, set `GUARDIAN_URL`, `GUARDIAN_USERNAME` and
`GUARDIAN_TOKEN` in the environment. Environment values take precedence over
the stored profile, so no state is required on disk.

Several instances are handled with named profiles:

```bash
gdn --profile staging login --url https://staging.example.org --username sr
gdn --profile staging policy list
```

## Schemas

```bash
gdn schema list                                  # every schema visible to the account
gdn schema list --policy <policyId>              # just that policy's schemas
gdn schema preview design.xlsx                   # validate a workbook, no topic needed
gdn schema import design.xlsx --policy <policyId>
gdn schema export <schemaId> --out s.xlsx
```

**Schemas belong to a policy topic, not to the registry account topic.** The
account topic from `gdn whoami` is not a schema container; listing it returns
an empty array and importing into it puts the schema somewhere unusable.
`gdn schema import` therefore requires `--policy` or `--topic` and exits 2
without one.

Always `preview` before `import`. A workbook that fails preview will fail
import, and import is not reversible without deleting the schema.

`gdn schema import` reads the topic back after importing and reports the
schemas that appeared. Guardian sometimes returns HTTP 500 with
`FileNotFound` from this route after the schema has in fact been created, so
the raw status is not a reliable signal. When the schema landed, the command
exits 0 and puts the server error in a `warning` field.

The import workbook contract is ten columns:

```
Required Field | Field Type | Parameter | Visibility | Question |
Allow Multiple Answers | Answer | Default | Suggest | Key
```

with a header block above it giving the schema name, description, schema type,
and tool linkage where the schema belongs to a tool. Enum fields name an enum
sheet in the `Parameter` column, and that sheet must exist in the workbook.

## Policies

```bash
gdn policy list
gdn policy show <policyId>
gdn policy create --name "MECD v2.0" --description "..." --role "Project Proponent" --role VVB
gdn policy import bundle.policy          # .policy bundle or .xlsx
gdn policy validate policy.json          # exits 1 when the config is invalid
gdn policy export <policyId> --out out.policy
```

`gdn policy validate` is the cheapest check available and should be run after
any edit to a policy configuration, before import.

## Dry run

Dry run executes the policy without writing to Hedera, so no operator account
or token is consumed. This is the correct mode for testing.

```bash
gdn policy dry-run <policyId>            # switch into dry run
gdn user create <policyId>               # create a virtual user
gdn user list <policyId>
gdn user login <policyId> <did>          # act as that user
gdn policy artifacts <policyId>          # documents produced so far
gdn policy restart <policyId>            # reset state
gdn policy draft <policyId>              # leave dry run
```

## Workflow blocks

Blocks are addressed by tag, which is stable across imports. Block ids are not.

```bash
gdn block show <policyId> <tag>              # resolve the tag and read block state
gdn block send <policyId> <tag> document.json
```

The document file holds what the block expects. For a `requestVcDocumentBlock`
that is `{"document": {...}, "ref": null}`.

## Recorded tests

```bash
gdn test list <policyId>
gdn test add <policyId> recording.record
gdn test start <policyId> <testId>
gdn test details <policyId> <testId>      # exits 1 when the test failed
```

`gdn test details` sets a non-zero exit code on failure, so it can gate a
pipeline directly without inspecting the JSON.

## Anything not covered

```bash
gdn raw GET /policies
gdn raw POST /policies/validate --data policy.json
gdn raw POST /some/path --data '{"key":"value"}'
```

`--data` accepts a file path or inline JSON. The path is relative to
`/api/v1`.

## Failure modes worth knowing

**Exit 2 with "not authenticated"** means no token is stored for the current
profile. Run `gdn login`. It does not mean the instance is down; confirm with
`gdn ping`.

**Exit 1 with "not permitted"** means the account authenticated but lacks the
role. Schema and policy operations require the Standard Registry role.

**A schema import that returns success but produces no schema** usually means
the workbook's header block is malformed. Run `gdn schema preview` and read
the returned field list.

**Guardian assigns a fresh UUID to every schema on import.** A policy that
references schemas by IRI has to be updated after import, or matched by title.
Do not assume an IRI survives a round trip.

**A malformed policy id never returns.** `GET /policies/<not-an-object-id>`
hangs rather than answering 400 or 404, so every command carries a 60 second
deadline and reports the timeout. Raise it with `--timeout` for a large policy
import or export, which legitimately take longer.

**Dry run does not report refusing to start.** `gdn policy dry-run` returns
success on a policy whose configuration is empty or invalid, but the policy
stays in draft and every later dry-run call fails with "Policy is not in Dry
Run". Confirm the state with `gdn policy show` before creating virtual users.

**File uploads use `binary/octet-stream`.** Guardian's gateway registers a raw
body parser for that exact string. `application/octet-stream` is rejected with
415 and multipart form data with 422 `File in body is empty`, because the
handlers take the body as an `ArrayBuffer` rather than a form field. The CLI
handles this; it matters when reaching for `curl` directly.

**Every Guardian schema sets `additionalProperties: false`.** A document
carrying a field the schema does not declare is rejected at submission and the
rejection is not always surfaced. When a document does not appear for the next
role, compare the submitted keys against the schema's property list first.
