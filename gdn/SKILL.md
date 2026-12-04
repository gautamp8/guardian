---
name: gdn
description: Operate a Hedera Guardian instance from the command line with `gdn`. Use this skill for any Guardian task, such as logging in to a self-hosted or hosted instance, listing and importing schemas, creating and validating policies, running a policy in dry run, submitting documents to workflow blocks by tag, recording and replaying sessions, and reading what a dry run produced. Covers authenticated operations and unauthenticated capability probing.
---

# gdn: Guardian from the command line

`gdn` is a command-line client for a running Guardian instance. It covers most of what the policy editor does, so most Guardian tasks need no browser. It is separate from the TypeScript Guardian CLI in `guardian-cli/`, which manages a Guardian deployment.

Command output is JSON on stdout. Errors go to stderr, with the next action on a second line, and set an exit code. Parse the JSON rather than scraping human-readable table output.

| Exit | Meaning |
|---|---|
| 0 | Success |
| 1 | The operation failed, or the server refused it |
| 2 | The caller made a mistake, or is not authenticated |
| 3 | The instance could not be reached |

Exit 2 means changing the command will help. Exit 1 means it will not.

## Before anything else

Check that `gdn` is installed by running `gdn --version`. If that fails, install it (requires Python 3.8 or later, with no other dependencies):

```bash
uv tool install "git+https://github.com/gautamp8/guardian@feat/gdn-cli#subdirectory=gdn"
# or, from a clone of the repository: export PATH="$PWD/gdn/bin:$PATH"
```

Next, check whether a session already exists. Do not prompt for a password if one does.

```bash
gdn whoami          # exits 2 when no session is stored
gdn profiles        # which instances are configured, which is current, and whether each
                    # session is valid / refreshable / expired (read from the token, no network)
gdn ping            # what the instance exposes; works unauthenticated
```

When diagnosing a failure, run `gdn ping` first. It separates an unreachable instance from an account that cannot perform the operation.

## Authenticating

```bash
gdn login --url https://guardian.example.org --username <user> --password -
```

Passing `--password -` reads `GUARDIAN_PASSWORD` if it is set, and otherwise prompts. In a non-interactive shell, it refuses to prompt instead of hanging. Never pass a password as a literal argument, because it lands in shell history and the process table.

**Hosted instances (Managed Guardian Service):** Log in with an email address instead of a username. `gdn` picks the login route automatically from the credential. When one email matches several accounts, `gdn` lists them and exits 2. Pass `--user-id` with the account you want, and do not read that exit 2 as a rejected password.

Logging in makes that profile current. Switch back explicitly, or select another profile for a single call:

```bash
gdn use default
gdn --profile staging policy list    # or address one for a single call
```

For an unattended run, set `GUARDIAN_URL`, `GUARDIAN_USERNAME`, and `GUARDIAN_TOKEN`. A token in the environment is used as-is and is never silently replaced by a stored session, so a scoped token stays scoped.

## Discovering a policy before touching it

```bash
gdn policy list                       # id, name, status
gdn policy show <policyId>            # the whole configuration
gdn block map <policyId>              # every tag against its block id
gdn block tree <policyId>             # the block hierarchy
gdn policy navigation <policyId>      # what each role sees
gdn policy lifecycle <policyId>       # the run it expects, per role, including every required assign
```

Use `block map` when you need block ids. Resolving tags one at a time takes a separate request for each tag, whereas `block map` fetches all of them in one request.

## Writing a policy configuration

```bash
gdn block about --names               # every block type this instance knows
gdn block about requestVcDocumentBlock  # its inputs, events, children, controls
gdn policy export <policyId> --out base.policy   # start from a known-good one
gdn policy fingerprint <policyId> --bundle x.policy  # is the live policy this bundle? exits 1 when not
gdn policy validate policy.json       # exits 1 when invalid
gdn policy preview bundle.policy      # what a bundle holds, and any tool this instance cannot resolve
gdn policy import bundle.policy       # import; --tool <oldMessageId>=<newMessageId> remaps a tool
```

`gdn policy validate` is the cheapest check available. Run it after any edit and before importing. The verdict is returned in `isValid` and reflected in the exit code.

## Schemas

```bash
gdn schema list --policy <policyId>   # that policy's schemas
gdn schema preview design.xlsx        # validate a workbook, no topic needed
gdn schema import design.xlsx --policy <policyId>
gdn schema sample <schemaId>          # an example document with the right keys
gdn schema sample <name> --bundle <file.policy> --fill-blanks fx.json --subtree <key> --out fx.json
                                      # fill a test document's blank text fields (offline), so every mapping is exercised
gdn schema template --out blank.xlsx  # the instance's own import template
gdn schema export <schemaId> --out s.xlsx   # an existing schema as a workbook
```

Schemas belong to a policy topic, not to the registry account topic. The account topic returned by `gdn whoami` is not a schema container, so `gdn schema import` requires `--policy` or `--topic` and exits 2 without one.

Always run `preview` before `import`. `gdn schema preview` exits 1 when Guardian reports any error in the workbook (warnings alone do not fail it) and lists every problem under `errors`. A workbook that fails preview will also fail import, and an import cannot be reversed without deleting the schema. Importing schemas into a policy also adds scaffolding blocks for the new schemas at the start of the policy's flow.

`gdn schema sample <schemaId>` is the fastest way to find out what a block will accept. Every Guardian schema sets `additionalProperties: false`, so a document carrying an undeclared field is rejected, sometimes silently.

In a schema workbook, each schema is a sheet containing a header block (schema name, description, type, and tool linkage when the schema belongs to a tool) followed by a table of fields. Guardian 3.8 uses these field column names:

```
Key | Description | Type | Required Field | Visibility | Parameter |
Allow Multiple Answers | Test Value | Default Value | Suggest Value
```

Optional columns include `Updatable Field` and `Advisory Text`. Workbooks with the older column names (`Field Type`, `Question`, `Answer`, `Default`, `Suggest`) still import. Enum values live in one shared `Enums` sheet with the columns `Enum Name`, `Loaded to IPFS`, and `Value`, and an enum field's `Parameter` names its `Enum Name`. A `Visibility` condition refers to the controlling field by its `Test Value` cell, as in `EXACT(L7,"Yes")`. Start from `gdn schema template` or `gdn schema export` so the columns match the instance. The full format is documented in `docs/guardian/workspace/schemas/import-and-export-excel-file-user-guide.md`.

## Dry run

Dry run executes the policy without writing to Hedera, so no operator account or token is consumed. This is the correct mode for testing.

```bash
gdn policy dry-run <policyId>         # exits 1 and lists errors if it refuses;
                                      # already in dry run: exit 0, "changed": false
gdn user create <policyId>            # a virtual user
gdn user login <policyId> <did|username|id>
gdn user role <policyId> "Project Proponent"
gdn block send <policyId> <tag> document.json   # a form takes {"document": {...}, "ref": null}
gdn block history <policyId> <tag>    # what a block has seen in this dry run
gdn policy artifacts <policyId>       # documents produced so far
gdn policy transactions <policyId>    # simulated Hedera calls
gdn policy restart <policyId>         # reset state
gdn policy draft <policyId>           # leave dry run
```

Every dry run starts with one virtual user, `Administrator`, which is the Standard Registry itself. Run `gdn user login <policyId> Administrator` to switch back to it. Block state is read as the active virtual user.

Once the run has produced documents, check that no role is unable to see them:

```bash
gdn policy visibility <policyId>      # every documents grid as every role; exits 1 on an asymmetry
```

Savepoints make iterative testing cheap. Freeze a state, try a change, and rewind if something breaks:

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

`gdn test details` sets the exit code from the test result, so you can use it to gate a pipeline directly without inspecting the JSON.

## Anything not covered

For endpoints that do not have a dedicated command, send a raw request:

```bash
gdn raw GET /policies --param pageSize=5
gdn raw POST /policies/validate --data policy.json
gdn raw POST /some/path --data '{"key":"value"}'
```

`--data` accepts a file path or inline JSON. The request path is relative to `/api/v1`.

## Failure modes worth knowing

**Exit 2 "not authenticated":** There is no session for the current profile. Run `gdn login`. This error does not mean the instance is down. Confirm with `gdn ping`.

**Exit 2 "not permitted":** You are authenticated, but with the wrong role. Schema, policy, and token operations need `STANDARD_REGISTRY`.

**Exit 2 "needs a running policy":** Block state, virtual users, savepoints, recording, and navigation are served by the running policy instance. A draft policy has none, so put the policy in dry run first.

**Exit 3 "no response within Ns":** Guardian returns no response at all for a policy id it does not hold, whether malformed or deleted. A malformed id is caught before the request is sent, whereas a deleted id waits for the full timeout. Check `gdn policy list` before raising `--timeout`.

**Publishing a policy:** Publishing is irreversible, and a published policy cannot be deleted. Only `gdn policy discontinue` retires one. `gdn policy publish` refuses an invalid policy rather than reporting the refusal as success, and returns the Hedera `messageId` and `instanceTopicId` it actually received. The published status string is `PUBLISH`, not `PUBLISHED`.

**Deleting a policy asynchronously:** Returning a task id does not mean the policy has been deleted yet. `gdn policy delete` waits for the task by default. Only `--no-wait` returns early, and `gdn task <taskId> --wait` waits for it to finish.

**Schema UUIDs change on import:** Guardian assigns a fresh UUID to every schema on import, so an IRI does not survive a round trip. Any policy referencing schemas by IRI must be updated after import or matched by title.

**Schema import status mismatches:** A schema import that reports success but produces no schema usually means the workbook's header block is malformed. Run `gdn schema preview` and read the returned field list. `gdn schema import` verifies the result against the topic rather than trusting the status code, because that route sometimes answers 500 after succeeding.

**Paginated list responses:** Lists are paginated, and the response body does not say so. `gdn` reads to the end, whereas `curl` does not. One hosted instance holds 9,978 schemas behind a 100-row page.

**Exit 1 "the block's document validator refused the document":** A `documentValidatorBlock` (for example, a monitoring report checked against its project description) refused the document before anything was saved. `gdn` lists each failing condition, with the ones that matched no source document first. Fix those first. "No source documents matched filter(s)" means the lookup found nothing. Guardian looks up source documents through a field cache that keeps text only under 100 characters, so a filter on a long title never matches.

**File upload content types:** File uploads expect raw bodies typed `binary/octet-stream`, except `gdn artifact upload` and `gdn test add`, which are genuine multipart uploads. Getting this backwards gives 415, 422 `File in body is empty`, or 400 `The request should be a form-data`. `gdn` handles this automatically, so it matters only when using `curl`.

## Verifying the tool itself

```bash
gdn selftest                # read-only, safe on any instance
gdn selftest --write        # adds a create/delete lifecycle, cleans up after itself
```

Run `--write` only on an instance where creating and deleting a draft policy is acceptable. Full documentation is in `docs/gdn/`, with every command's flags in `docs/gdn/command-reference.md`.
