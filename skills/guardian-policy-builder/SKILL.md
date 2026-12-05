---
name: guardian-policy-builder
description: Wire Guardian policy workflow blocks for a carbon credit methodology by defining actor workflows, connecting schemas to blocks, configuring events, and setting up external MRV data flows. Use this skill when building a new policy from scratch, adapting an existing base policy (for example, a Verra policy from the Methodology Library), connecting schemas to the policy workflow, or integrating automated dMRV and external data ingestion. Requires schema UUIDs from guardian-schema-builder.
---

# Guardian Policy Builder

## Documentation and CLI references

Look up any block in the block documentation first before configuring it:

Paths under `docs/`, `Methodology Library/`, and the service directories are in the Guardian repository. If the working directory is not a checkout of that repository, run `gdn source fetch` once (it takes seconds), then run `gdn source path` and read each path under the directory in its `path` field.

- **Block docs:** `docs/guardian/workspace/policies/policy-creation/introduction/`
  - Reference files: `timerblock.md`, `aggregatedocumentblock.md`, `external-data-workflow-block.md`, `request-workflow-block.md`, `send-workflow-block.md`, `customlogicblock.md`, `switchblock.md`, `mintdocumentblock.md`, `setrelationshipsblock.md`, `reassigningblock.md`, `groupmanagerblock.md`
- **Events system:** `docs/guardian/workspace/policies/policy-creation/introduction/events.md`
- **Policy API:** `docs/developer-tools-and-resources/api-reference/policy-creation-using-the-guardian-apis/`
- **Dry-run API:** `docs/guardian/workspace/policies/dry-run/`
- **CLI commands for importing, validating, and driving a policy:** See the `gdn` skill. Run `gdn block about <blockType>` to print a block type's inputs, events, children, and controls as this instance defines them.

## Starting point

### Adapt an existing Verra policy (recommended for Verra methodologies)

1. Start with a base policy that is close to the target methodology. Use a `.policy` file from the Methodology Library, or export one from an instance with `gdn policy export <policyId> --out base.policy`. Unzip the `.policy` archive (a ZIP containing `policy.json`, `schemas/`, `tools/`, and `proof.json`).
2. Keep the general schemas: Account Registration, Project Details, and Validation/Verification Reports.
3. Replace only the calculation-specific schemas (PDD calculations and MR calculations).
4. Update the `customLogicBlock` code.
5. Validate the edited configuration with `gdn policy validate policy.json`. Before importing, run `gdn policy preview base.policy` to see any tool the instance cannot resolve, then import the bundle with `gdn policy import base.policy`.

### Build from scratch (greenfield)

Use `VM0033` at `Methodology Library/Verra/Verified Carbon Standard (VCS)/VM0033/VM0033.policy` as a reference.

## Policy JSON top-level structure

A `policy.json` file uses these top-level fields:

```json
{
  "name": "...", "version": "1.0.0",
  "policyRoles": ["Project_Proponent", "VVB"],
  "policyNavigation": [],
  "policyTokens": [],
  "config": {},
  "tools": []
}
```

## Standard 3-actor block patterns

A standard policy splits workflow blocks across these roles: Project Developer (`Project_Proponent`), `VVB`, and `Admin` / `OWNER`.

### Project Developer (`Project_Proponent`)

```
policyRolesBlock (role selection)

requestVcDocumentBlock  (schema: PDD UUID)
  → sendToGuardianBlock (hedera, entityType: "pdd")
  → sendToGuardianBlock (database, status: "Waiting for Approval")

interfaceDocumentsSourceBlock (shows approved VVBs)
  → setRelationshipsBlock (links VVB DID to project)

requestVcDocumentBlock  (schema: MR UUID)
  → sendToGuardianBlock (hedera, entityType: "monitoring_report")
  → sendToGuardianBlock (database, status: "Waiting for Verification")
```

### VVB

```
interfaceDocumentsSourceBlock (filter: entityType=pdd, status=Waiting for Approval)
  → requestVcDocumentBlock (schema: Validation Report UUID)
  → sendToGuardianBlock (hedera) → sendToGuardianBlock (database, status: "Validated")
```

### Admin / OWNER

```
interfaceDocumentsSourceBlock (shows PDDs)
  → buttonBlock (Approve / Reject)
  → switchBlock
    → [Approve] sendToGuardianBlock (status: "Registered")
                → reassigningBlock → sendToGuardianBlock (hedera, entityType: "approved_project")
                                   → sendToGuardianBlock (database, entityType: "approved_project")
    → [Reject]  sendToGuardianBlock (status: "Rejected")

customLogicBlock (calculate ER) → mintDocumentBlock
```

## External MRV / dMRV data flow

Add these blocks under the `Project_Proponent` container:

**1. External data step block** (`cyclic: true`, `defaultActive: false`):
```json
{ "blockType": "interfaceStepBlock", "tag": "new_MRV", "cyclic": true, "defaultActive": false,
  "children": [
    { "blockType": "externalDataBlock", "tag": "daily_mrv_source", "schema": "<mrv_schema_uuid>" },
    { "blockType": "sendToGuardianBlock", "tag": "save_daily_mrv_hedera", "dataSource": "hedera", "entityType": "daily_mrv" },
    { "blockType": "sendToGuardianBlock", "tag": "save_daily_mrv", "dataSource": "database", "entityType": "daily_mrv", "stopPropagation": true }
  ]
}
```
Configure `save_daily_mrv` to fire an explicit event: `RunEvent → aggregate_MRV`.

**2. Timer block:**
```json
{ "blockType": "timerBlock", "tag": "MR_aggregation_timer",
  "period": "custom", "periodMask": "* * * * *", "periodInterval": 1,
  "defaultActive": false, "stopPropagation": true }
```
Configure `MR_aggregation_timer` to fire `TimerEvent → aggregate_MRV`.

**3. Aggregate block:**
```json
{ "blockType": "aggregateDocumentBlock", "tag": "aggregate_MRV", "aggregateType": "period" }
```

**4. Post-aggregation chain:**
```
aggregate_MRV → save_aggregated_MRV_db → prepare_monitoring_report → save_monitoring_report
```

**5. Start the timer at project approval:** Add this event to the approval `sendToGuardianBlock`:
```json
{ "source": "save_reassign_project", "target": "MR_aggregation_timer",
  "output": "RunEvent", "input": "StartTimerEvent", "actor": "owner" }
```
Keep `actor: "owner"` on this event. It is required so the event fires in the Project Developer's context.

Send external data with `gdn block external <policyId> <tag> data.json` (`POST /external/{policyId}/{tag}`). For block details, see `docs/guardian/workspace/policies/policy-creation/introduction/externaldatablock.md`.

## Event wiring reference

Full reference: `docs/guardian/workspace/policies/policy-creation/introduction/events.md`.

| Property | Meaning |
|----------|---------|
| `source` / `target` | Tags of the source and target blocks |
| `output` | Event emitted: `RunEvent`, `TimerEvent`, condition name, or button option |
| `input` | Event received: `RunEvent`, `StartTimerEvent`, `TimerEvent`, or `PopEvent` |
| `actor` | Event actor: `""` for the initiator, `"owner"` for the document owner, or `"issuer"` for the last signer |
| `disabled` | Set to `true` to suppress the event without deleting it |

## Operations (do not publish)

Do not publish the policy. The user publishes the policy manually.

| Command | Route | Purpose |
|---------|-------|---------|
| `gdn policy import <file>` | `POST /policies/import/file` | Imports a policy ZIP. |
| `gdn policy validate <file\|policyId>` | `POST /policies/validate` | Validates a policy and exits 1 when invalid. |
| `gdn policy dry-run <policyId>` | `PUT /policies/{id}/dry-run` | Starts a dry run and exits 1 with the errors if Guardian refuses. |
| `gdn policy lifecycle <policyId>` | (reads the policy) | Shows the run the policy expects per role, including every required assign. |
| `gdn block map <policyId>` | `GET /policies/{id}/tag-block-map` | Maps every tag to its block UUID. |
| `gdn block send <policyId> <tag> <file>` | `POST /policies/{id}/tag/{tag}/blocks` | Sends data to a block by tag. A form takes `{"document": {...}, "ref": null}`. |
