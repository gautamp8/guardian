# Command reference

88 commands. Shared flags — `--profile`, `--url`, `--table`, `--timeout` — work
before or after the subcommand and are omitted from the tables below.

Arguments in `<angle brackets>` are positional unless preceded by a flag.
Anything that deletes or publishes requires `--yes`.

## Session

| Command | What it does |
|---|---|
| `gdn login --username <username> --password <password> --user-id <user_id>` | authenticate and store a session |
| `gdn logout` | discard the stored session |
| `gdn whoami` | show the authenticated account |
| `gdn profiles` | list configured instances |
| `gdn use <name>` | make a configured profile the current one |
| `gdn about` | report the instance's Guardian version |
| `gdn ping` | report what the instance exposes and what this account may use |
| `gdn task <task_id> --wait <wait>` | read an asynchronous task |
| `gdn raw <method> <path> --data <data> --param <param>` | call any endpoint directly |
| `gdn selftest --write --bundle <bundle> --workbook <workbook> --keep` | exercise every command against the instance and report pass/fail |

## Schemas

| Command | What it does |
|---|---|
| `gdn schema list --topic <topic> --policy <policy> --limit <limit>` | list schemas; all of them unless a topic is named |
| `gdn schema show <schema_id>` | show one schema |
| `gdn schema tree <schema_id>` | show a schema and its sub-schemas |
| `gdn schema sample <schema_id>` | generate an example document for a schema |
| `gdn schema preview <file>` | validate a workbook without importing |
| `gdn schema import <file> --topic <topic> --policy <policy> --dry-run` | import a workbook into a policy topic |
| `gdn schema export <schema_id> --out <out>` | export a schema as a workbook |
| `gdn schema template --out <out>` | download the empty import workbook |
| `gdn schema publish <schema_id> --version <version>` | publish a schema |
| `gdn schema delete <schema_id> --yes` | delete a draft schema |

## Policies

| Command | What it does |
|---|---|
| `gdn policy list --limit <limit>` | list policies |
| `gdn policy show <policy_id>` | show one policy |
| `gdn policy create --name <name> --description <description> --role <role>` | create a draft policy |
| `gdn policy update <policy_id> <file>` | replace a policy's configuration from a file |
| `gdn policy import <file>` | import a .policy bundle or .xlsx |
| `gdn policy import-message <message_id>` | import a published policy by Hedera message id |
| `gdn policy preview <file>` | inspect a bundle without importing it |
| `gdn policy validate <file> --full` | validate a policy config file; exits 1 when invalid |
| `gdn policy export <policy_id> --out <out> --xlsx` | export a policy bundle |
| `gdn policy delete <policy_id> --yes --no-wait` | delete a draft policy |
| `gdn policy dry-run <policy_id>` | switch a policy into dry run |
| `gdn policy draft <policy_id>` | return a policy to draft |
| `gdn policy publish <policy_id> --version <version> --yes --no-wait` | publish a policy to Hedera |
| `gdn policy discontinue <policy_id> --date <date> --yes` | discontinue a published policy |
| `gdn policy restart <policy_id>` | reset dry run state |
| `gdn policy artifacts <policy_id>` | documents produced during dry run |
| `gdn policy transactions <policy_id>` | simulated Hedera transactions from the dry run |
| `gdn policy documents <policy_id> --type <type> --include --limit <limit>` | documents the policy holds |
| `gdn policy navigation <policy_id>` | the policy's navigation, per role |
| `gdn policy groups <policy_id>` | role groups in the policy |
| `gdn policy tokens <policy_id>` | tokens the policy mints |
| `gdn policy categories` | methodology categories this instance knows |

## Virtual users

| Command | What it does |
|---|---|
| `gdn user create <policy_id>` | create a virtual user |
| `gdn user list <policy_id>` | list virtual users |
| `gdn user login <policy_id> <did>` | act as a virtual user |
| `gdn user role <policy_id> <role>` | put the current virtual user into a policy role |

## Blocks

| Command | What it does |
|---|---|
| `gdn block about <block_type> --names` | the block types this instance knows |
| `gdn block tree <policy_id>` | the whole block tree of a policy |
| `gdn block map <policy_id>` | every tag in the policy against its block id |
| `gdn block show <policy_id> <tag>` | resolve a block by tag and read its state |
| `gdn block send <policy_id> <tag> <file>` | submit a document to a block by tag |
| `gdn block history <policy_id> <tag>` | what a block has seen during the dry run |
| `gdn block external <policy_id> <tag> <file>` | push external measurement data to a block |

## Savepoints

| Command | What it does |
|---|---|
| `gdn savepoint list <policy_id>` | list savepoints |
| `gdn savepoint create <policy_id> --name <name> --path <path>` | freeze the current dry run state |
| `gdn savepoint restore <policy_id> <savepoint_id>` | rewind the dry run to a savepoint |
| `gdn savepoint rename <policy_id> <savepoint_id> --name <name>` | rename a savepoint |
| `gdn savepoint delete <policy_id> <savepoint_id> --yes --force` | delete a savepoint |

## Recording and replay

| Command | What it does |
|---|---|
| `gdn record status <policy_id>` | is this policy recording or replaying |
| `gdn record start <policy_id>` | start recording |
| `gdn record stop <policy_id> --out <out>` | stop recording and save the file |
| `gdn record actions <policy_id>` | the actions recorded so far |
| `gdn record replay <policy_id> <file>` | replay a recording against this policy |
| `gdn record replay-stop <policy_id>` | stop a replay in progress |
| `gdn record results <policy_id>` | the result of the last replay |
| `gdn record details <policy_id>` | step-by-step detail of the last replay |

## Recorded tests

| Command | What it does |
|---|---|
| `gdn test list <policy_id>` | list tests attached to a policy |
| `gdn test add <policy_id> <file>` | attach a recorded test |
| `gdn test start <policy_id> <test_id>` | replay a recorded test |
| `gdn test stop <policy_id> <test_id>` | stop a running test |
| `gdn test details <policy_id> <test_id>` | read a test result; exits 1 on failure |
| `gdn test delete <policy_id> <test_id> --yes` | remove a test |

## Tools

| Command | What it does |
|---|---|
| `gdn tool list --limit <limit>` | list tools |
| `gdn tool show <tool_id>` | show one tool |
| `gdn tool import <file>` | import a tool bundle |
| `gdn tool export <tool_id> --out <out>` | export a tool bundle |
| `gdn tool validate <file>` | validate a tool config; exits 1 when invalid |

## Modules

| Command | What it does |
|---|---|
| `gdn module list --limit <limit>` | list modules |
| `gdn module show <uuid>` | show one module |
| `gdn module import <file>` | import a module bundle |
| `gdn module export <uuid> --out <out>` | export a module bundle |

## Artifacts

| Command | What it does |
|---|---|
| `gdn artifact list --policy <policy>` | list artifacts |
| `gdn artifact upload <parent_id> <file>` | attach a file to a policy or tool |
| `gdn artifact delete <artifact_id> --yes` | remove an artifact |

## Tokens

| Command | What it does |
|---|---|
| `gdn token list --limit <limit>` | list tokens |
| `gdn token show <token_id>` | show one token |

## Trust chains

| Command | What it does |
|---|---|
| `gdn trustchain list --limit <limit>` | list trust chains |
| `gdn trustchain show <hash>` | show one trust chain |

<!-- 88 commands -->

## Worked examples

### Digitize a methodology

```bash
gdn policy create --name "VM0033 v2.1" --description "Tidal wetland restoration" \
    --role "Project Proponent" --role VVB
gdn schema preview pdd.xlsx                       # always preview first
gdn schema import pdd.xlsx --policy <policyId>
gdn policy validate policy.json                   # exits 1 when invalid
gdn policy dry-run <policyId>
```

### Drive a dry run

```bash
gdn user create <policyId>                        # a virtual user
gdn user login <policyId> <did>
gdn user role <policyId> "Project Proponent"
gdn block map <policyId>                          # every tag, in one call
gdn schema sample <schemaId> > document.json      # a document with the right keys
gdn block send <policyId> create_pdd document.json
gdn policy artifacts <policyId>                   # what came out
```

### Turn a working dry run into a regression test

```bash
gdn savepoint create <policyId> --name "before submission"
gdn record start <policyId>
# ... drive the policy ...
gdn record stop <policyId> --out session.record
gdn test add <policyId> session.record
gdn test start <policyId> <testId>
gdn test details <policyId> <testId>              # exits 1 when the test failed
```

`gdn test details` sets the exit code from the result, so it gates a pipeline
without anything having to read the JSON.

### Write a policy configuration

```bash
gdn block about --names                           # every block type available
gdn block about requestVcDocumentBlock            # its inputs, events, children
gdn policy export <policyId> --out base.policy    # start from a known-good one
```

### Anything not covered

```bash
gdn raw GET /policies --param pageSize=5
gdn raw POST /policies/validate --data policy.json
gdn raw PUT /policies/<id>/draft --data '{}'
```

`--data` takes a file path or inline JSON. The path is relative to `/api/v1`.
