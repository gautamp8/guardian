# Command reference

This page is generated from gdn's argument parser by
`gdn/scripts/command_reference.py`, so it lists exactly the commands gdn has.
`gdn <command> --help` prints the same information in the terminal.

Every command also accepts four shared flags, before or after the command name:

| Flag | Effect |
|---|---|
| `--profile NAME` | use this named profile instead of the current one |
| `--url URL` | send this one call to another instance URL |
| `--table` | print a table for people instead of JSON |
| `--timeout SECONDS` | how long to wait for a response (default 60; imports and exports use 600) |

In a synopsis, `<name>` is a positional argument, `[...]` is optional, and `...`
after an option means it can be repeated. Commands that delete, publish or
discontinue refuse to run without `--yes`. Exit codes are listed in the
[gdn overview](README.md#output-and-exit-codes).

gdn 0.3.0 has 100 commands.

| Group | Commands |
|---|---|
| Session and instance | [`login`](#gdn-login) [`logout`](#gdn-logout) [`whoami`](#gdn-whoami) [`profiles`](#gdn-profiles) [`use`](#gdn-use) [`about`](#gdn-about) [`ping`](#gdn-ping) |
| `skills` | [`skills list`](#gdn-skills-list) [`skills install`](#gdn-skills-install) |
| `source` | [`source fetch`](#gdn-source-fetch) [`source path`](#gdn-source-path) [`source update`](#gdn-source-update) |
| `schema` | [`schema list`](#gdn-schema-list) [`schema show`](#gdn-schema-show) [`schema tree`](#gdn-schema-tree) [`schema sample`](#gdn-schema-sample) [`schema preview`](#gdn-schema-preview) [`schema import`](#gdn-schema-import) [`schema export`](#gdn-schema-export) [`schema template`](#gdn-schema-template) [`schema publish`](#gdn-schema-publish) [`schema delete`](#gdn-schema-delete) |
| `policy` | [`policy list`](#gdn-policy-list) [`policy show`](#gdn-policy-show) [`policy create`](#gdn-policy-create) [`policy import`](#gdn-policy-import) [`policy import-message`](#gdn-policy-import-message) [`policy update`](#gdn-policy-update) [`policy preview`](#gdn-policy-preview) [`policy validate`](#gdn-policy-validate) [`policy export`](#gdn-policy-export) [`policy fingerprint`](#gdn-policy-fingerprint) [`policy delete`](#gdn-policy-delete) [`policy dry-run`](#gdn-policy-dry-run) [`policy draft`](#gdn-policy-draft) [`policy publish`](#gdn-policy-publish) [`policy discontinue`](#gdn-policy-discontinue) [`policy restart`](#gdn-policy-restart) [`policy lifecycle`](#gdn-policy-lifecycle) [`policy visibility`](#gdn-policy-visibility) [`policy artifacts`](#gdn-policy-artifacts) [`policy transactions`](#gdn-policy-transactions) [`policy documents`](#gdn-policy-documents) [`policy navigation`](#gdn-policy-navigation) [`policy groups`](#gdn-policy-groups) [`policy tokens`](#gdn-policy-tokens) [`policy categories`](#gdn-policy-categories) |
| `user` | [`user create`](#gdn-user-create) [`user list`](#gdn-user-list) [`user login`](#gdn-user-login) [`user role`](#gdn-user-role) |
| `block` | [`block about`](#gdn-block-about) [`block tree`](#gdn-block-tree) [`block map`](#gdn-block-map) [`block show`](#gdn-block-show) [`block send`](#gdn-block-send) [`block history`](#gdn-block-history) [`block external`](#gdn-block-external) |
| `savepoint` | [`savepoint list`](#gdn-savepoint-list) [`savepoint create`](#gdn-savepoint-create) [`savepoint restore`](#gdn-savepoint-restore) [`savepoint rename`](#gdn-savepoint-rename) [`savepoint delete`](#gdn-savepoint-delete) |
| `record` | [`record status`](#gdn-record-status) [`record start`](#gdn-record-start) [`record stop`](#gdn-record-stop) [`record actions`](#gdn-record-actions) [`record replay`](#gdn-record-replay) [`record replay-stop`](#gdn-record-replay-stop) [`record results`](#gdn-record-results) [`record details`](#gdn-record-details) |
| `test` | [`test list`](#gdn-test-list) [`test add`](#gdn-test-add) [`test start`](#gdn-test-start) [`test stop`](#gdn-test-stop) [`test details`](#gdn-test-details) [`test delete`](#gdn-test-delete) |
| `tool` | [`tool list`](#gdn-tool-list) [`tool show`](#gdn-tool-show) [`tool import`](#gdn-tool-import) [`tool check`](#gdn-tool-check) [`tool preview`](#gdn-tool-preview) [`tool export`](#gdn-tool-export) [`tool validate`](#gdn-tool-validate) |
| `module` | [`module list`](#gdn-module-list) [`module show`](#gdn-module-show) [`module import`](#gdn-module-import) [`module export`](#gdn-module-export) |
| `artifact` | [`artifact list`](#gdn-artifact-list) [`artifact upload`](#gdn-artifact-upload) [`artifact delete`](#gdn-artifact-delete) |
| `token` | [`token list`](#gdn-token-list) [`token show`](#gdn-token-show) |
| `trustchain` | [`trustchain list`](#gdn-trustchain-list) [`trustchain show`](#gdn-trustchain-show) |
| `payload` | [`payload keys`](#gdn-payload-keys) |
| Utilities | [`setup`](#gdn-setup) [`task`](#gdn-task) [`raw`](#gdn-raw) [`selftest`](#gdn-selftest) |

## Session and instance

### gdn login

Authenticate and store a session (default instance: the Managed Guardian Service).

```
gdn login [--username USERNAME] [--password PASSWORD] [--user-id USER_ID]
```

* `--username USERNAME`: account email on the Managed Guardian Service, or a username on a self-hosted instance (default: ask)
* `--password PASSWORD`: password, or - to read from GUARDIAN_PASSWORD or the prompt
* `--user-id USER_ID`: which account, when one email addresses several

For `login`, `--url` is the instance to sign in to and is saved in the profile, and `--profile` names the profile the session is saved under (default: `GUARDIAN_PROFILE`, or `default`). The profile you log in to becomes the current one.

### gdn logout

Discard the stored session.

```
gdn logout
```

### gdn whoami

Show the authenticated account.

```
gdn whoami
```

### gdn profiles

List configured instances.

```
gdn profiles
```

### gdn use

Make a configured profile the current one.

```
gdn use <name>
```

* `<name>`: profile name, from `gdn profiles`

### gdn about

Report the instance's Guardian version.

```
gdn about
```

### gdn ping

Report what the instance exposes and what this account may use.

```
gdn ping
```

## skills: the agent skills that ship with gdn

### gdn skills list

List the bundled skills.

```
gdn skills list
```

### gdn skills install

Copy the bundled skills to where an agent reads them.

```
gdn skills install [--agent AGENT] [--global] [--dest DEST] [--force]
```

* `--agent AGENT`: claude-code: .claude/skills; codex and agents: .agents/skills (default: claude-code); one of claude-code, codex, agents; default claude-code
* `--global`: install under your home directory instead of the current directory
* `--dest DEST`: install into this directory instead; overrides --agent and --global
* `--force`: replace a skill that was edited since it was installed, or that gdn did not install

## source: a local copy of Guardian's docs and source, for agents to read

### gdn source fetch

Fetch Guardian's docs and source with git (shallow; sparse unless --full).

```
gdn source fetch [--full] [--ref REF] [--dest DEST]
```

* `--full`: the whole tree (about 1.8 GB on disk) instead of docs, policy engine, interfaces and API spec
* `--ref REF`: branch or tag of hashgraph/guardian (default: main, the latest release)
* `--dest DEST`: directory to fetch into (default: ~/.guardian/source)

### gdn source path

Report where the fetched copy is, and which commit it holds.

```
gdn source path
```

### gdn source update

Bring the fetched copy up to date with its branch or tag.

```
gdn source update [--ref REF]
```

* `--ref REF`: branch or tag of hashgraph/guardian (default: main, the latest release)

## schema: schemas and import workbooks

### gdn schema list

List schemas; all of them unless a topic is named.

```
gdn schema list [--topic TOPIC] [--policy POLICY] [--limit LIMIT]
```

* `--topic TOPIC`: a policy topic id
* `--policy POLICY`: a policy id, whose topic is used
* `--limit LIMIT`: stop after this many rows (default: all of them)

### gdn schema show

Show one schema.

```
gdn schema show <schema_id>
```

* `<schema_id>`: schema id, from `gdn schema list`

### gdn schema tree

Show a schema and its sub-schemas.

```
gdn schema tree <schema_id>
```

* `<schema_id>`: schema id, from `gdn schema list`

### gdn schema sample

Generate an example document for a schema, or fill a test document's blank text fields.

```
gdn schema sample <schema_id> [--fill-blanks FILE] [--subtree SUBTREE] [--bundle BUNDLE] [--out OUT]
```

* `<schema_id>`: schema id (with --bundle: its IRI, name or uuid)
* `--fill-blanks FILE`: a document or fixture whose blank plain-text fields to fill; identifiers, enums, files and inactive branches are left alone
* `--subtree SUBTREE`: only fill under this top-level key
* `--bundle BUNDLE`: read the schema from a .policy file or unzipped bundle, offline
* `--out OUT`: write the filled document here and report what changed

### gdn schema preview

Validate a workbook without importing; exits 1 when it has errors.

```
gdn schema preview <file>
```

* `<file>`: schema import workbook (.xlsx)

### gdn schema import

Import a workbook into a policy topic.

```
gdn schema import <file> [--topic TOPIC] [--policy POLICY] [--dry-run]
```

* `<file>`: schema import workbook (.xlsx)
* `--topic TOPIC`: a policy topic id
* `--policy POLICY`: a policy id, whose topic is used
* `--dry-run`: preview only, no topic needed

### gdn schema export

Export a schema as a workbook.

```
gdn schema export <schema_id> [--out OUT]
```

* `<schema_id>`: schema id, from `gdn schema list`
* `--out OUT`: file to write (default: the name the server suggests)

### gdn schema template

Download the empty import workbook.

```
gdn schema template [--out OUT]
```

* `--out OUT`: file to write (default: the name the server suggests)

### gdn schema publish

Publish a schema.

```
gdn schema publish <schema_id> --version VERSION
```

* `<schema_id>`: schema id, from `gdn schema list`
* `--version VERSION`: version to publish, e.g. 1.0.0; required

### gdn schema delete

Delete a draft schema.

```
gdn schema delete <schema_id> [--yes]
```

* `<schema_id>`: schema id, from `gdn schema list`
* `--yes`: confirm; the command refuses to run without it

## policy: policies and their lifecycle

### gdn policy list

List policies.

```
gdn policy list [--limit LIMIT]
```

* `--limit LIMIT`: stop after this many rows (default: all of them)

### gdn policy show

Show one policy.

```
gdn policy show <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn policy create

Create a draft policy.

```
gdn policy create --name NAME --description DESCRIPTION [--role ROLE]...
```

* `--name NAME`: policy name; required
* `--description DESCRIPTION`: policy description; required
* `--role ROLE`: policy role (default: Project Proponent and VVB); repeatable

### gdn policy import

Import a .policy bundle or .xlsx.

```
gdn policy import <file> [--tool OLD=NEW]...
```

* `<file>`: a .policy bundle, or a policy workbook (.xlsx)
* `--tool OLD=NEW`: remap a tool the bundle references to one published here, by Hedera message id (repeatable)

### gdn policy import-message

Import a published policy by Hedera message id.

```
gdn policy import-message <message_id>
```

* `<message_id>`: Hedera message id of the published policy

### gdn policy update

Replace a policy's configuration from a file.

```
gdn policy update <policy_id> <file>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<file>`: JSON with a `config` block tree

### gdn policy preview

Inspect a bundle, and check the tools it needs resolve here.

```
gdn policy preview <file> [--full]
```

* `<file>`: a .policy bundle
* `--full`: include the whole preview

### gdn policy validate

Validate a policy config file or a policy id; exits 1 when invalid.

```
gdn policy validate <file|policyId> [--full]
```

* `<file|policyId>`: a policy config file (JSON), or the id of a policy on the instance
* `--full`: include the whole validation report

### gdn policy export

Export a policy bundle.

```
gdn policy export <policy_id> [--out OUT] [--xlsx]
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `--out OUT`: file to write (default: the name the server suggests)
* `--xlsx`: export as a workbook instead

### gdn policy fingerprint

Compare a live policy with a local bundle by content; exits 1 when they differ.

```
gdn policy fingerprint <policy_id> --bundle BUNDLE
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `--bundle BUNDLE`: the .policy file (or unzipped directory) it should be; required

### gdn policy delete

Delete a draft policy.

```
gdn policy delete <policy_id> [--yes] [--no-wait]
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `--yes`: confirm; the command refuses to run without it
* `--no-wait`: return the task id without waiting

### gdn policy dry-run

Switch a policy into dry run.

```
gdn policy dry-run <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn policy draft

Return a policy to draft.

```
gdn policy draft <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn policy publish

Publish a policy to Hedera.

```
gdn policy publish <policy_id> --version VERSION [--yes] [--no-wait]
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `--version VERSION`: version to publish, e.g. 1.0.0; required
* `--yes`: confirm; the command refuses to run without it
* `--no-wait`: return the task id without waiting

### gdn policy discontinue

Discontinue a published policy.

```
gdn policy discontinue <policy_id> [--date DATE] [--yes]
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `--date DATE`: discontinue at this ISO 8601 time (default: now)
* `--yes`: confirm; the command refuses to run without it

### gdn policy restart

Reset dry run state.

```
gdn policy restart <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn policy lifecycle

The run this policy expects, in order, derived from its blocks.

```
gdn policy lifecycle <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn policy visibility

Read every documents grid as every role and compare.

```
gdn policy visibility <policy_id> [--all]
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `--all`: also print every grid, not just the asymmetric ones

### gdn policy artifacts

Documents produced during dry run.

```
gdn policy artifacts <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn policy transactions

Simulated Hedera transactions from the dry run.

```
gdn policy transactions <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn policy documents

Documents the policy holds.

```
gdn policy documents <policy_id> [--type TYPE] [--include] [--limit LIMIT]
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `--type TYPE`: kind of document: verifiable credential, presentation or DID; one of VC, VP, DID; default VC
* `--include`: include the document bodies
* `--limit LIMIT`: stop after this many documents; default 100

### gdn policy navigation

The policy's navigation, per role.

```
gdn policy navigation <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn policy groups

Role groups in the policy.

```
gdn policy groups <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn policy tokens

Tokens the policy mints.

```
gdn policy tokens <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn policy categories

Methodology categories this instance knows.

```
gdn policy categories
```

## user: dry run virtual users

### gdn user create

Create a virtual user.

```
gdn user create <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn user list

List virtual users.

```
gdn user list <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn user login

Act as a virtual user.

```
gdn user login <policy_id> <did|username|id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<did|username|id>`: the virtual user, from `gdn user list`

### gdn user role

Put the current virtual user into a policy role.

```
gdn user role <policy_id> <role>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<role>`: role name exactly as the policy defines it

## block: workflow blocks

### gdn block about

The block types this instance knows.

```
gdn block about [<block_type>] [--names]
```

* `<block_type>`: describe one block type
* `--names`: just the names

### gdn block tree

The whole block tree of a policy.

```
gdn block tree <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn block map

Every tag in the policy against its block id.

```
gdn block map <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn block show

Resolve a block by tag and read its state.

```
gdn block show <policy_id> <tag>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<tag>`: block tag, from `gdn block map`

### gdn block send

Submit a document to a block by tag.

```
gdn block send <policy_id> <tag> <file>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<tag>`: block tag, from `gdn block map`
* `<file>`: the request body, as a JSON file. A form block (requestVcDocumentBlock) takes {"document": {...}, "ref": null}

### gdn block history

What a block has seen during the dry run.

```
gdn block history <policy_id> <tag>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<tag>`: block tag, from `gdn block map`

### gdn block external

Push external measurement data to a block.

```
gdn block external <policy_id> <tag> <file>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<tag>`: block tag, from `gdn block map`
* `<file>`: JSON document

## savepoint: dry run savepoints

### gdn savepoint list

List savepoints.

```
gdn savepoint list <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn savepoint create

Freeze the current dry run state.

```
gdn savepoint create <policy_id> --name NAME [--path PATH]...
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `--name NAME`: savepoint name; required
* `--path PATH`: position in the savepoint branch tree (repeatable)

### gdn savepoint restore

Rewind the dry run to a savepoint.

```
gdn savepoint restore <policy_id> <savepoint_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<savepoint_id>`: savepoint id, from `gdn savepoint list`

### gdn savepoint rename

Rename a savepoint.

```
gdn savepoint rename <policy_id> <savepoint_id> --name NAME
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<savepoint_id>`: savepoint id, from `gdn savepoint list`
* `--name NAME`: new name; required

### gdn savepoint delete

Delete a savepoint.

```
gdn savepoint delete <policy_id> <savepoint_id> [--yes] [--force]
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<savepoint_id>`: savepoint id, from `gdn savepoint list`
* `--yes`: confirm; the command refuses to run without it
* `--force`: delete even the currently selected savepoint

## record: record a dry run session and replay it

### gdn record status

Is this policy recording or replaying.

```
gdn record status <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn record start

Start recording.

```
gdn record start <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn record stop

Stop recording and save the file.

```
gdn record stop <policy_id> [--out OUT]
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `--out OUT`: file to write (default: the name the server suggests)

### gdn record actions

The actions recorded so far.

```
gdn record actions <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn record replay

Replay a recording against this policy.

```
gdn record replay <policy_id> <file>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<file>`: a recording, from `gdn record stop`

### gdn record replay-stop

Stop a replay in progress.

```
gdn record replay-stop <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn record results

The result of the last replay.

```
gdn record results <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn record details

Step-by-step detail of the last replay.

```
gdn record details <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

## test: recorded policy tests

### gdn test list

List tests attached to a policy.

```
gdn test list <policy_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`

### gdn test add

Attach a recorded test.

```
gdn test add <policy_id> <file>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<file>`: a recording, from `gdn record stop`

### gdn test start

Replay a recorded test.

```
gdn test start <policy_id> <test_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<test_id>`: test id, from `gdn test list`

### gdn test stop

Stop a running test.

```
gdn test stop <policy_id> <test_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<test_id>`: test id, from `gdn test list`

### gdn test details

Read a test result; exits 1 on failure.

```
gdn test details <policy_id> <test_id>
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<test_id>`: test id, from `gdn test list`

### gdn test delete

Remove a test.

```
gdn test delete <policy_id> <test_id> [--yes]
```

* `<policy_id>`: policy id: 24 hexadecimal characters, from `gdn policy list`
* `<test_id>`: test id, from `gdn test list`
* `--yes`: confirm; the command refuses to run without it

## tool: methodology tools

### gdn tool list

List tools.

```
gdn tool list [--limit LIMIT]
```

* `--limit LIMIT`: stop after this many rows (default: all of them)

### gdn tool show

Show one tool.

```
gdn tool show <tool_id>
```

* `<tool_id>`: tool id, from `gdn tool list`

### gdn tool import

Import a tool bundle, or pull a published one by message id.

```
gdn tool import [<file>] [--message MESSAGE]
```

* `<file>`: a tool bundle file
* `--message MESSAGE`: Hedera message id of a published tool

### gdn tool check

Can this instance resolve a published tool; exits 1 when not.

```
gdn tool check <message_id>
```

* `<message_id>`: Hedera message id of the published tool

### gdn tool preview

Inspect a published tool by Hedera message id.

```
gdn tool preview <message_id>
```

* `<message_id>`: Hedera message id of the published tool

### gdn tool export

Export a tool bundle.

```
gdn tool export <tool_id> [--out OUT]
```

* `<tool_id>`: tool id, from `gdn tool list`
* `--out OUT`: file to write (default: the name the server suggests)

### gdn tool validate

Validate a tool config; exits 1 when invalid.

```
gdn tool validate <file>
```

* `<file>`: a tool config, as JSON

## module: policy modules

### gdn module list

List modules.

```
gdn module list [--limit LIMIT]
```

* `--limit LIMIT`: stop after this many rows (default: all of them)

### gdn module show

Show one module.

```
gdn module show <uuid>
```

* `<uuid>`: module uuid, from `gdn module list`

### gdn module import

Import a module bundle.

```
gdn module import <file>
```

* `<file>`: a module bundle file

### gdn module export

Export a module bundle.

```
gdn module export <uuid> [--out OUT]
```

* `<uuid>`: module uuid, from `gdn module list`
* `--out OUT`: file to write (default: the name the server suggests)

## artifact: files attached to a policy or tool

### gdn artifact list

List artifacts.

```
gdn artifact list [--policy POLICY]
```

* `--policy POLICY`: only this policy's artifacts

### gdn artifact upload

Attach a file to a policy or tool.

```
gdn artifact upload <parent_id> <file>
```

* `<parent_id>`: id of the policy or tool to attach the file to
* `<file>`: the file to attach

### gdn artifact delete

Remove an artifact.

```
gdn artifact delete <artifact_id> [--yes]
```

* `<artifact_id>`: artifact id, from `gdn artifact list`
* `--yes`: confirm; the command refuses to run without it

## token: tokens

### gdn token list

List tokens.

```
gdn token list [--limit LIMIT]
```

* `--limit LIMIT`: stop after this many rows (default: all of them)

### gdn token show

Show one token.

```
gdn token show <token_id>
```

* `<token_id>`: the tokenId `gdn token list` reports

## trustchain: issued credentials and their provenance

### gdn trustchain list

List trust chains.

```
gdn trustchain list [--limit LIMIT]
```

* `--limit LIMIT`: stop after this many rows (default: all of them)

### gdn trustchain show

Show one trust chain.

```
gdn trustchain show <hash>
```

* `<hash>`: the hash or id `gdn trustchain list` reports

## payload: check a registry payload before it is submitted

### gdn payload keys

Report keyed sibling arrays whose rows do not line up.

```
gdn payload keys <payload> [--reference REFERENCE]
```

* `<payload>`: a produced registry payload, as JSON
* `--reference REFERENCE`: a payload known to calculate; only regressions against its row coverage are reported

## Utilities

### gdn setup

Log in, install the agent skills and optionally fetch Guardian's source.

```
gdn setup [--username USERNAME] [--password PASSWORD] [--user-id USER_ID] [--skip-login] [--agent AGENT] [--global] [--source] [--no-source] [--full] [--ref REF] [--yes]
```

* `--username USERNAME`: account email on the Managed Guardian Service, or a username on a self-hosted instance (default: ask)
* `--password PASSWORD`: password, or - to read from GUARDIAN_PASSWORD or the prompt
* `--user-id USER_ID`: which account, when one email addresses several
* `--skip-login`: do not log in
* `--agent AGENT`: install the skills for this agent, or none (default: ask; claude-code without a terminal); one of claude-code, codex, agents, none
* `--global`: install the skills under your home directory instead of the current directory
* `--source`: also fetch Guardian's docs and source (default: ask; no without a terminal)
* `--no-source`: do not fetch Guardian's source
* `--full`: with --source, fetch the whole tree
* `--ref REF`: branch or tag of hashgraph/guardian (default: main, the latest release)
* `--yes`: ask nothing; take each step's flag or its default

### gdn task

Read an asynchronous task.

```
gdn task <task_id> [--wait [WAIT]]
```

* `<task_id>`: task id, as an asynchronous command returns it
* `--wait WAIT`: block until it finishes, up to N seconds; 300 when given without a value

### gdn raw

Call any endpoint directly.

```
gdn raw <method> <path> [--data DATA] [--param PARAM]...
```

* `<method>`: HTTP method, e.g. GET, POST, PUT or DELETE
* `<path>`: path under /api/v1, e.g. /policies
* `--data DATA`: JSON body, inline or a file path
* `--param PARAM`: query parameter, key=value (repeatable)

### gdn selftest

Exercise every command against the instance and report pass/fail.

```
gdn selftest [--write] [--bundle BUNDLE] [--workbook WORKBOOK] [--keep] [--publish]
```

* `--write`: also run the write lifecycle, which creates and deletes a policy
* `--bundle BUNDLE`: a .policy bundle to exercise the import path with
* `--workbook WORKBOOK`: a schema .xlsx to exercise the schema path with
* `--keep`: do not delete what the run created
* `--publish`: also publish to Hedera. Spends HBAR, and the published policy cannot be deleted afterwards, only discontinued
