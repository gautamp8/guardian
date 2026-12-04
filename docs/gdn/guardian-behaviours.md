# Guardian behaviours worth knowing

Each behaviour below was observed against a live Guardian instance, and `gdn` handles all of them. They still matter when you call the API directly with `curl`, inspect a response by hand, or trace a failure whose cause is not obvious.

## Malformed or deleted ids hang without a response

Calling `GET /policies/<id>` with a malformed id, or with a well-formed id that has been deleted, returns no response at all. Instead of returning 400 or 404, Guardian leaves the connection open until the client gives up. The instance log records `Block Timeout` later.

`gdn` guards against this on the client side. Every request carries a deadline (60 seconds, or 600 for imports and exports), and an identifier that is not 24 hexadecimal characters is rejected before anything is sent:

```
$ gdn policy show not-an-objectid
gdn: 'not-an-objectid' is not a policy id
  → expected 24 hexadecimal characters. Guardian does not answer for malformed
    ids, so this would have hung until the timeout
```

A well-formed id that no longer exists still waits through the full deadline, and the timeout message says so rather than blaming the network.

## Policy instance routes require a running policy

Block state, the block tree, navigation, role groups, documents, virtual users, savepoints and recording are served by the **running policy instance**. A draft policy has no running instance, so these routes return `500 Policy does not exist`, except the block tree and navigation routes, which do not respond at all.

`gdn` reads the policy status first and stops immediately rather than waiting through the request deadline:

```
$ gdn block map <draftPolicyId>
gdn: the tag map needs a running policy, and this one is DRAFT
  → put it into dry run first with `gdn policy dry-run <policyId>`, or publish
    it. Guardian serves these routes from the running instance, and a draft has
    none
```

Affected commands: `block map`, `block tree`, `block show`, `block send`, `block history`, `block external`, `policy navigation`, `policy groups`, `policy documents`, `policy artifacts`, `policy transactions`, `policy restart`, `user *`, `savepoint *`, `record *`.

## Policy validation nests `isValid` under `results`

`POST /policies/validate` returns:

```json
{ "results": { "isValid": false, "errors": [...], "blocks": [...] }, "policy": {...} }
```

There is no top-level `isValid` field. A client that checks for a top-level `isValid` and defaults to `true` when it is absent treats every policy as valid, even when the same response lists errors. `gdn policy validate` reads `results.isValid` and exits 1 when it is false.

## Dry run returns HTTP 200 even when validation fails

When a policy is invalid, `PUT /policies/{id}/dry-run` still returns **HTTP 200** with `isValid: false` and the validation errors in the body, leaving the policy in draft. Every subsequent dry-run call then fails with `Policy is not in Dry Run`, several steps away from the original cause.

`gdn policy dry-run` checks `isValid`, then re-reads the policy to confirm it reached `DRY-RUN`. Otherwise, it exits 1 with the validation errors.

## Publishing completes its task even when validation fails

When a policy fails validation, `PUT /policies/push/{id}/publish` runs an asynchronous task that **completes successfully** with `isValid: false`, leaving the policy in draft and writing nothing to Hedera. The task succeeds, even though publishing failed. On testnet, an empty policy produced a completed task, a client that checked only the task exited 0, and the policy stayed in `DRAFT`.

`gdn policy publish` checks `isValid`, re-reads the policy to confirm it reached `PUBLISH`, and reports the message and topic ids it actually received:

```json
{
  "policyId": "65f0c0ffee0000000000abcd",
  "status": "PUBLISH",
  "version": "1.0.0",
  "messageId": "1700000000.000000001",
  "topicId": "0.0.1234567",
  "instanceTopicId": "0.0.1234580"
}
```

The published state is `PUBLISH`, not `PUBLISHED`.

## A published policy can never be deleted

`deletePolicy` throws `Policy is not in draft status` for any policy whose status is not `DRAFT` or `DEMO`. There is no route to withdraw a published policy, and its Hedera messages are permanent regardless. Retiring it with `gdn policy discontinue` is the only option.

`gdn policy delete` reads the policy status first and reports this immediately rather than failing partway through an asynchronous task.

## Publishing cost and Hedera messages

Publishing a four-block policy to testnet spent **1.86 ℏ** and produced five messages on the policy topic:

| Message | Type |
|---|---|
| create-topic | `Topic` |
| publish-system-schemas | `Schema-Package` |
| publish-schemas | `Schema-Package` |
| publish-policy | `Instance-Policy`, carries the IPFS CID |
| create-topic | `Topic` (the instance topic) |

A real methodology publishes one schema message per schema, so budget accordingly.

## Policies reference tools by Hedera message id

A `.policy` bundle does not contain the tools it uses. Instead, it references each tool by the Hedera message id of that tool's **publish** message. Only a published tool can be referenced, because publishing is what creates that message.

Resolving a tool reference on the importing instance takes two steps, and only the second can fail across instances:

1. **Read the Hedera message:** it carries `{type: "Tool", action: "publish-tool", cid, name, owner, topicId}`. Any two instances on the same network can read it, regardless of who owns the tool.
2. **Fetch the file from IPFS by that `cid`:** this is where cross-instance imports fail (see the next section).

`gdn policy preview` checks tool availability before you commit to an import:

```json
{
  "name": "Example methodology",
  "schemas": 42,
  "tools": [
    { "name": "Example tool v1.1",
      "messageId": "1700000000.000000002",
      "available": true }
  ],
  "toolsUnavailable": []
}
```

Anything listed in `toolsUnavailable` stops the import. Three commands help you inspect or resolve missing tools:

```bash
gdn tool check <messageId>                    # exits 1 when unresolvable
gdn tool import --message <messageId>         # pull the published tool in first
gdn policy import bundle.policy --tool <oldId>=<localId>   # remap the reference
```

Remapping sends `{"tools": {"<oldId>": "<newId>"}}` as a `metadata` part alongside the bundle to `POST /policies/import/file-metadata`. This is the one import route that uses multipart form data rather than a raw body.

{% hint style="warning" %}
Exporting a tool, importing it, and republishing it locally also works as a manual workaround, but republishing gives the tool a **new** Hedera message id and appends a timestamp to its name (`Example tool v1.1_1700000000000`). Two policies that nominally use the same tool then reference different ids. Let the import resolve the original tool when possible, and keep this workaround for when the source instance is unreachable.
{% endhint %}

## Importing by message id requires readable IPFS access

`POST /policies/import/message` resolves the Hedera message and then fetches the policy file from the CID that message carries. An instance that can write to IPFS but cannot read it back fails with `Cannot read properties of null (reading 'type')`, a server-side null error that mentions neither IPFS nor the CID.

This is a deployment fault. `IPFS_PUBLIC_GATEWAY` must satisfy two requirements at once:

* **Use `${cid}` as the placeholder, not `{cid}`:** the worker substitutes it with `.replace('${cid}', cid)`. Without the `$`, no substitution happens and Guardian requests a URL containing a literal `{cid}`.
* **Resolve the public IPFS network, not only your own provider:** cross-instance imports depend on reading content published by other instances.

Measured against one CID published by another Guardian instance:

| Gateway | Own content | Another instance's content |
|---|---|---|
| `https://ipfs.filebase.io/ipfs/${cid}` | 200 | fails: serves only the provider's own content |
| `https://${cid}.ipfs.w3s.link` | 301 | 301 |
| `https://ipfs.io/ipfs/${cid}` | 200 | 200, but 403 from some hosts (rate limit) |
| `http://ipfs-node:8080/ipfs/${cid}` | 200 | 200 |

The last entry is the local Kubo node included in Guardian's own compose stack. It resolves the DHT, is not rate limited, and the worker already declares `depends_on: ipfs-node: service_healthy`. Writes still go to `IPFS_PROVIDER`, and only reads use this gateway.

A provider-specific gateway causes a subtle failure: everything works until you import another instance's policy, and the resulting error mentions neither IPFS nor the tool. To check whether the instance's gateway setting is at fault, compare what the instance can read with what a public gateway serves:

```bash
gdn raw GET /ipfs/file/<cid>          # what the instance can read
curl -sI https://ipfs.io/ipfs/<cid>   # what the world can read
```

When a public gateway serves the CID and the instance does not, check the instance's `IPFS_PUBLIC_GATEWAY` setting.

## Deleting a policy is asynchronous

Guardian only exposes `DELETE /policies/push/{id}`, which returns immediately:

```json
{ "taskId": "80d1db9f-...", "expectation": 3, "action": "Delete policy" }
```

The policy is not deleted yet, and the deletion may fail. Poll `GET /tasks/{taskId}` until `info.completed`, and check `error`, where any failure is reported:

```json
{ "error": { "code": 500, "message": "Policy does not exist." }, "info": null }
```

`gdn policy delete` waits for completion by default. Pass `--no-wait` to return the task id immediately, and run `gdn task <taskId> --wait` to follow it. The same applies to `policy publish`.

## Most uploads use raw binary bodies

Guardian's gateway registers a raw body parser for the exact content type `binary/octet-stream`, and the handlers take `@Body() ArrayBuffer`. Sending `application/octet-stream` returns 415, and sending multipart form data returns 422 `File in body is empty`.

Two routes take multipart form data instead:

| Route | Field name |
|---|---|
| `POST /artifacts/{parentId}` | `artifacts` |
| `POST /policies/{policyId}/test` | `tests` |

Sending a raw body to either route returns `400 The request should be a form-data`.

## List endpoints paginate without reporting the total in the body

`GET /schemas` returns at most one page, and the total count appears only in the `x-total-count` response header. On one hosted instance, that header reports 9,978 schemas while the body contains 100 rows. Treating the body as the complete list undercounts by two orders of magnitude while still appearing to succeed.

`gdn` reads all pages, 500 rows at a time, and reports progress on stderr so a long read is not mistaken for a hang. Pass `--limit` to stop early.

## Schemas live in a policy topic

The registry account topic reported by `gdn whoami` is not a schema container. Listing it returns an empty array, and importing into it puts the schema somewhere unusable. `gdn schema import` requires `--policy` or `--topic`, and exits 2 if neither is given.

## Workbook preview returns 200 when it finds errors

`POST /schemas/import/xlsx/preview` returns 200 even when a workbook has errors, listing them in an `errors` array alongside the parsed schemas. Each entry has type `error` or `warning`. A caller that checks only the HTTP status treats a broken workbook as valid.

`gdn schema preview` exits 1 when any entry is an error, prints the first on stderr, and still prints the whole preview on stdout. Warnings alone do not fail the command.

## Schema import can return 500 after succeeding

`POST /schemas/{topicId}/import/xlsx` sometimes returns 500 `FileNotFound` after the schema has been created, because a follow-up read of the staged file fails. The HTTP status is not a reliable signal.

`gdn schema import` snapshots the topic before and after the import, reports what actually appeared, and demotes the server error to a `warning` field.

## Guardian assigns a fresh UUID to every schema on import

A policy that references schemas by IRI must be updated after import, or matched by title. An IRI does not survive a round trip.

## Every schema sets `additionalProperties: false`

A document carrying a field the schema does not declare is rejected on submission, and the rejection is not always reported. When a document does not appear for the next role, compare the submitted keys against the schema's property list first. `gdn schema sample <schemaId>` generates a document with exactly the right keys.

## Creating a policy returns all policies owned by the account

`POST /policies` returns every policy the account owns, not only the one just created. `gdn policy create` finds the new policy by name and creation date and returns that one.

## Required arguments that Swagger marks as optional

* `GET /policies/{id}/documents` marks `type` as optional, but returns `500 Unknown type: undefined` without it. `gdn policy documents` defaults it to `VC`.
* `POST /policies/{id}/savepoints` requires `{ name, savepointPath }`. Omitting the name returns `500 Value for DryRunSavepoint.name is required`. Use `gdn savepoint create --name` to provide it.
* `POST /policies/{id}/savepoints/delete` takes `savepointIds` as an array rather than a single `savepointId`.

## HTTP redirects are treated as errors

`gdn` does not follow HTTP redirects. Most HTTP clients rewrite a 301 response to a POST as a GET, so an import silently becomes a read and reports success without importing anything. Following a redirect would also send the bearer token to whatever host the redirect names. Because both outcomes are worse than failing, `gdn` treats a redirect as an error that names the target.
