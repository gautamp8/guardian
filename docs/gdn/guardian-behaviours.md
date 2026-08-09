# Guardian behaviours worth knowing

Everything here was found against a live instance and is handled by `gdn`. It
is written down because it matters when reaching for `curl`, when reading a
response by hand, or when a command fails and the reason is not where you would
look for it.

## Guardian does not answer for an identifier it does not hold

`GET /policies/<id>` for an id that is malformed, or well-formed but deleted,
returns nothing at all. Not 400, not 404 — the connection stays open until the
client gives up. The instance log shows `Block Timeout` some time later.

`gdn` handles this from both ends. Every request carries a deadline (60
seconds, 600 for imports and exports), and an identifier that is not 24
hexadecimal characters is rejected before anything is sent:

```
$ gdn policy show not-an-objectid
gdn: 'not-an-objectid' is not a policy id
  → expected 24 hexadecimal characters. Guardian does not answer for malformed
    ids, so this would have hung until the timeout
```

A well-formed id that no longer exists still costs the full deadline, and the
timeout message says so rather than blaming the network.

## Many routes need a running policy, not a stored one

Block state, the block tree, navigation, role groups, documents, virtual users,
savepoints and recording are served by the **running policy instance**. A draft
has no instance, so these routes answer `500 Policy does not exist` — or, for
the block tree and navigation, do not answer at all.

`gdn` reads the policy status first and refuses, rather than spending the
deadline finding out:

```
$ gdn block map <draftPolicyId>
gdn: the tag map needs a running policy, and this one is DRAFT
  → put it into dry run first with `gdn policy dry-run <policyId>`
```

Affected: `block map`, `block tree`, `block show`, `block send`,
`block history`, `block external`, `policy navigation`, `policy groups`,
`policy documents`, `policy artifacts`, `policy transactions`,
`policy restart`, `user *`, `savepoint *`, `record *`.

## Validation reports its verdict one level down

`POST /policies/validate` answers:

```json
{ "results": { "isValid": false, "errors": [...], "blocks": [...] }, "policy": {...} }
```

There is no top-level `isValid`. Reading one and defaulting to `true` when it
is absent means every policy validates, including the ones the same response
lists errors for. `gdn policy validate` reads `results.isValid` and exits 1
when it is false.

## Dry run refuses without saying so in the status code

`PUT /policies/{id}/dry-run` returns **HTTP 200** on an invalid policy, with
`isValid: false` and the errors in the body, and leaves the policy in draft.
Every subsequent dry-run call then fails with `Policy is not in Dry Run`,
several steps away from the cause.

`gdn policy dry-run` reads `isValid`, then re-reads the policy to confirm it
reached `DRY-RUN`, and exits 1 with the validation errors otherwise.

## Publishing refuses the same way dry run does

`PUT /policies/push/{id}/publish` runs an asynchronous task that **completes
successfully** with `isValid: false` when the policy fails validation, leaving
it in draft and writing nothing to Hedera. The task did not fail; the publish
did. Verified on testnet: an empty policy produced a completed task, exit 0
from a naive client, and a policy still in `DRAFT`.

`gdn policy publish` checks `isValid`, then re-reads the policy to confirm it
reached `PUBLISH`, and reports the message and topic ids it actually got:

```json
{
  "policyId": "6a7732db58e3a6f0065c8b79",
  "status": "PUBLISH",
  "version": "1.0.0",
  "messageId": "1786196798.671329447",
  "topicId": "0.0.9975173",
  "instanceTopicId": "0.0.9975189"
}
```

The published state is `PUBLISH`, not `PUBLISHED`.

## A published policy can never be deleted

`deletePolicy` throws `Policy is not in draft status` for anything that is not
`DRAFT` or `DEMO`. There is no route that withdraws a published policy, and its
Hedera messages are permanent regardless. `gdn policy discontinue` retires it;
that is the only option.

`gdn policy delete` reads the status first and says so immediately rather than
failing partway through an asynchronous task.

## What a publish costs and writes

Publishing a four-block policy to testnet spent **1.86 ℏ** and produced five
messages on the policy topic:

| Message | Type |
|---|---|
| create-topic | `Topic` |
| publish-system-schemas | `Schema-Package` |
| publish-schemas | `Schema-Package` |
| publish-policy | `Instance-Policy`, carries the IPFS CID |
| create-topic | `Topic` (the instance topic) |

A real methodology publishes one schema message per schema, so budget
accordingly.

## A policy references its tools by Hedera message id, not by embedding them

A `.policy` bundle does not contain the tools it uses. It names each one by the
Hedera message id of that tool's **publish** message, which is why only a
published tool can be referenced at all — publishing is what creates the
message.

Resolving one on the importing instance takes two steps, and only the second
can fail across instances:

1. **Read the Hedera message.** It carries
   `{type: "Tool", action: "publish-tool", cid, name, owner, topicId}`. Two
   instances on the same network can both read it; ownership is irrelevant.
2. **Fetch the file from IPFS by that `cid`.** This is where a cross-instance
   import actually breaks — see the IPFS gateway section below.

`gdn policy preview` reports the position before you commit to an import:

```json
{
  "name": "VM0048",
  "schemas": 379,
  "tools": [
    { "name": "VMD0055 v1.1 (version 7)",
      "messageId": "1786014217.259565467",
      "available": true }
  ],
  "toolsUnavailable": []
}
```

Anything in `toolsUnavailable` will stop the import. Three ways forward:

```bash
gdn tool check <messageId>                    # exits 1 when unresolvable
gdn tool import --message <messageId>         # pull the published tool in first
gdn policy import bundle.policy --tool <oldId>=<localId>   # remap the reference
```

The remap travels to `POST /policies/import/file-metadata` as a `metadata` part
beside the bundle — `{"tools": {"<oldId>": "<newId>"}}` — which is the one
import route that is multipart rather than a raw body.

{% hint style="warning" %}
Exporting a tool, importing it, and republishing it locally also works, and is
the usual manual workaround. It has a cost: the republished tool gets a **new**
Hedera message id and a timestamp appended to its name
(`VMD0055 v1.1 (version 7)_1786257095378`). Two policies that nominally use the
same tool then reference different ids. Prefer letting the import resolve the
original, and keep the workaround for when the source instance is unreachable.
{% endhint %}

## Importing by message id needs IPFS reads, not just Hedera

`POST /policies/import/message` resolves the Hedera message, then fetches the
policy file from the CID that message carries. An instance that can write to
IPFS but not read it back fails with
`Cannot read properties of null (reading 'type')` — a server-side null that
names neither IPFS nor the CID.

This is a deployment fault, and the fix is more particular than it looks.
`IPFS_PUBLIC_GATEWAY` must satisfy two things at once:

* **The placeholder is `${cid}`, not `{cid}`.** The worker substitutes with
  `.replace('${cid}', cid)`. Drop the `$` and no substitution happens, and
  Guardian requests a URL with a literal `{cid}` in it.
* **The gateway must resolve the public IPFS network, not just your own
  provider.** This is what governs cross-instance imports.

Measured against one CID published by another Guardian instance:

| Gateway | Own content | Another instance's content |
|---|---|---|
| `https://ipfs.filebase.io/ipfs/${cid}` | 200 | fails — provider-specific |
| `https://${cid}.ipfs.w3s.link` | 301 | 301 |
| `https://ipfs.io/ipfs/${cid}` | 200 | 200, but 403 from some hosts (rate limit) |
| `http://ipfs-node:8080/ipfs/${cid}` | 200 | 200 |

The last one is the local Kubo node that ships in Guardian's own compose stack.
It resolves the DHT, is not rate limited, and the worker already declares
`depends_on: ipfs-node: service_healthy`. Writes still go to `IPFS_PROVIDER`;
only reads go through it.

A provider-specific gateway is the subtle failure: everything works until you
import somebody else's policy, and then the error names neither IPFS nor the
tool.

```bash
gdn raw GET /ipfs/file/<cid>          # what the instance can read
curl -sI https://ipfs.io/ipfs/<cid>   # what the world can read
```

When a public gateway serves the CID and the instance does not, the instance is
the fault.

## Deleting a policy is asynchronous

Guardian only exposes `DELETE /policies/push/{id}`, which answers immediately:

```json
{ "taskId": "80d1db9f-...", "expectation": 3, "action": "Delete policy" }
```

The policy is not gone yet, and it may never be. Poll `GET /tasks/{taskId}`
until `info.completed`, and check `error`, which is where a failure lands:

```json
{ "error": { "code": 500, "message": "Policy does not exist." }, "info": null }
```

`gdn policy delete` waits by default. `--no-wait` returns the task id, and
`gdn task <taskId> --wait` follows it. The same applies to `policy publish`.

## Uploads are raw bodies, except the two that are not

Guardian's gateway registers a raw body parser for the exact content type
`binary/octet-stream`, and the handlers take `@Body() ArrayBuffer`.
`application/octet-stream` gives 415, and multipart form data gives 422
`File in body is empty`.

Two routes are the other way round and take genuine multipart:

| Route | Field name |
|---|---|
| `POST /artifacts/{parentId}` | `artifacts` |
| `POST /policies/{policyId}/test` | `tests` |

Sending a raw body to those gives `400 The request should be a form-data`.

## Lists are paginated and the body does not say so

`GET /schemas` returns at most one page. The true size is in the
`x-total-count` header only. On one hosted instance that is 9,978 schemas
against a 100-row body — treating the body as the whole set is wrong by two
orders of magnitude and looks like a working command.

`gdn` reads to the end, 500 rows at a time, and reports progress on stderr so a
long read is not mistaken for a hang. `--limit` stops early on purpose.

## Schemas live in a policy topic

The registry account topic reported by `gdn whoami` is not a schema container.
Listing it returns an empty array; importing into it puts the schema somewhere
unusable. `gdn schema import` requires `--policy` or `--topic` and exits 2
without one.

## Schema import can return 500 after succeeding

`POST /schemas/{topicId}/import/xlsx` sometimes answers 500 `FileNotFound`
after the schema has been created, because a follow-up read of the staged file
fails. The status is not a reliable signal.

`gdn schema import` snapshots the topic before and after and reports on what
actually appeared, demoting the server error to a `warning` field.

## Guardian assigns a fresh UUID to every schema on import

A policy that references schemas by IRI has to be updated after import, or
matched by title. An IRI does not survive a round trip.

## Every schema sets `additionalProperties: false`

A document carrying a field the schema does not declare is rejected at
submission, and the rejection is not always surfaced. When a document does not
appear for the next role, compare the submitted keys against the schema's
property list first. `gdn schema sample <schemaId>` generates a document with
exactly the right keys.

## Creating a policy returns the whole catalogue

`POST /policies` answers with every policy the account owns, not the one just
created. `gdn policy create` finds the new one by name and creation date and
returns that.

## Routes with required arguments Swagger calls optional

`GET /policies/{id}/documents` documents `type` as optional and answers
`500 Unknown type: undefined` without it. `gdn policy documents` defaults it to
`VC`.

`POST /policies/{id}/savepoints` needs `{ name, savepointPath }`; omitting the
name gives `500 Value for DryRunSavepoint.name is required`. Hence
`gdn savepoint create --name`.

`POST /policies/{id}/savepoints/delete` takes `savepointIds` as an array, not
a single `savepointId`.

## Redirects

`gdn` does not follow them. A 301 on a POST is rewritten as a GET by most HTTP
clients, so an import silently becomes a read and reports success having
imported nothing; and the bearer token would be carried to whatever host the
redirect names. Both are worse than failing, so a redirect is an error that
names the target.
