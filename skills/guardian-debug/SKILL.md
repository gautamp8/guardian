---
name: guardian-debug
description: Debug Guardian policy workflow issues, including documents not appearing in grids, calculations producing wrong or missing fields, blocks not triggering, or data flow stalling anywhere in the policy. Use this skill when something in the policy is not working as expected. Always trace writes, reads, and events in the policy JSON first, then use the customLogicBlock Test UI for code-specific issues.
---

# Guardian Policy Debugging

Policy issues almost always fall into two categories:

1. **Workflow wiring:** a document is saved but not visible, a block does not trigger, or a document appears in the wrong user's view.
2. **Calculation code:** a `customLogicBlock` produces wrong values, omits fields, or throws silently.

Start with the policy JSON, follow the flow, and find where it breaks.

## Guardian Docs Reference

Paths under `docs/`, `Methodology Library/`, and the service directories are in the Guardian repository. If the working directory is not a checkout of that repository, run `gdn source fetch` once (it takes seconds), then run `gdn source path` and read each path under the directory in its `path` field.

- **Block docs:** `docs/guardian/workspace/policies/policy-creation/introduction/`
- **Events system:** `docs/guardian/workspace/policies/policy-creation/introduction/events.md`
- **Dry-run API:** `docs/guardian/workspace/policies/dry-run/`
- **Policy API:** `docs/developer-tools-and-resources/api-reference/policy-creation-using-the-guardian-apis/`
- **customLogicBlock:** `docs/guardian/workspace/policies/policy-creation/introduction/customlogicblock.md`

## Step 1: Identify Where the Flow Breaks

- **Document saved but not visible in grid:** mismatch between write options and read filters.
- **Block triggered but next block does not execute:** the event is not wired or is stopped.
- **Calculation produced a wrong value:** a code bug or a wrong field path.
- **Field missing from output VC:** an `outputSchema` mismatch or `done()` returning the wrong shape.
- **Nothing happens after form submission:** `stopPropagation`, wrong `permissions`, or event wiring.
- **Document appears for the wrong user:** the wrong `actor` on the event.

## Step 2: Trace Writes, Reads, and Events in the Policy JSON

### When a document does not appear in a grid

1. Find the `sendToGuardianBlock` that saves the document and check these fields:
   - `entityType`: the document label stored in the database.
   - `dataSource`: must be `database` or `auto` (not hedera-only), because grids query the database.
   - `options`: check which status tag is being set.

2. Find the `interfaceDocumentsSourceBlock` or `documentSourceAddon` that displays the document and check these fields:
   - `filters`: confirm `entityType` matches the written value exactly.
   - `status` filter: confirm it matches the value set on write.
   - `permissions`: confirm it includes the viewing user's role.

### When a block does not trigger

1. Find the event connecting the source block to the target block and verify:
   - `disabled: false` is set on the event.
   - No earlier block has `stopPropagation: true` cutting off the flow.
   - The `output` event name matches what the source block actually emits (button options are `"Option 1"`, not `"Approve"`).
   - The `input` event name matches what the target block accepts.

2. Check `actor` on the event:
   - `""`: runs as whoever triggered the event.
   - `"owner"`: runs as the document owner.
   - `"issuer"`: runs as the last signer.

   If the `actor` is wrong, the block runs in the wrong user context, so documents are saved to or read from the wrong scope.

3. Check block `permissions`: a block silently does nothing if the user's role is not listed.

## Step 3: Use the Test Button for Calculation Issues

1. In the policy editor, open the `customLogicBlock`, select the Code tab, and click **Test** in the bottom right.
2. Provide input JSON:
   - Paste a VC from `gdn policy artifacts <policyId>`.
   - Or use `docs/methodology-digitization-handbook/_shared/artifacts/final-PDD-vc.json`.
3. Inspect the result tabs:
   - **Output:** what `done()` returned.
   - **Logs:** all `debug()` calls.
   - **Errors:** thrown exceptions.
4. Without a browser, run the same test through `gdn raw`, as the Testing section of the `guardian-calculations` skill describes.

Common calculation bugs:

| Symptom | Likely cause |
|---------|--------------|
| Field is `undefined` or `0` | Wrong field path. Check the schema `$comment "term"` for the exact key. |
| Output VC is missing fields | The value returned by `done()` does not match the `outputSchema` field keys. |
| Number is `NaN` | Missing null check. Use `?? 0`. |
| Value is off by a factor of 3.67 | Missing C-to-CO2 conversion (`44/12`). |
| Array is not iterated | The field is not actually an array. Check its value with `debug()`. |
| Tool result is missing | The tool block ran in the wrong context. Check `actor` and event wiring. |
| Calculation looks right and submit returns success, but the document never appears in the next user's grid | The calculation emitted a field that the output schema does not declare. Guardian rejects the document at submit because every schema has `additionalProperties: false`. Run the schema-conformance check in Step 3.5 below. |

## Step 3.5: Schema-Conformance Check (Silent Submit Rejections)

When a calculation runs cleanly in the Test UI but the document never appears for the next role, the most common cause is a field in the calculation output that is not declared on the output schema. **Every Guardian schema has `additionalProperties: false`**, so any extra field causes Guardian to reject the document at the submit layer without showing a useful error in most UI paths.

### Symptoms

- `"Submit succeeded"` is returned, but the next-role grid is empty.
- The document appears in `/dry-run/transactions` but not in `/dry-run/artifacts`.
- Adjacent identical projects work, while only the new methodology or new method dispatch path fails.

### How to find the orphan field

1. Locate the output schema: either the `customLogicBlock`'s `outputSchema` IRI, or the schema referenced by the next `requestVcDocumentBlock`.
2. Walk its `$ref` graph to build the complete set of accepted dot-paths (top-level paths plus every transitively referenced sub-schema).
3. Walk the document emitted by the calculation and diff every populated path against the accepted set.
4. Any path that appears only in the calculation output is a candidate: either delete it before `done()`, or add it to the schema.

A self-contained Node validator (≈30 lines) is in `guardian-calculations` (Schema Conformance section). Common orphan fields:

| Field | Why it appears | Fix |
|-------|----------------|-----|
| `efb_for_back_calc`, `EFb_input` (on `case1`) | Internal calculation helpers used for cap math | Delete in `cleanupCredentialSubjectForSchema` |
| `qualifies_for_crediting`, `qualification_reason` | Defensive flags added during development | Add to the schema or delete |
| Legacy alias names such as `ncv_b_i` when the schema has `netCalorificValueTJPerTonne_NCVb_fuel` | The calculation reads via `firstNumber(v?.alias, v?.canonical, …)` and passes the input row through unchanged | Strip the alias from the row before writing, or let Guardian's submit-layer schema check filter it (which already happens for INPUT, but the OUTPUT VC does *not* go through the same filter, so the orphan persists) |
| Method-specific helpers on the wrong case (e.g. `case3.cap_applied`) | Cleanup logic copied across methods | Match the schema's actual `properties` list for each case |

### Quick triage commands

```bash
# Find the output schema referenced by a customLogicBlock by tag
python3 -c "
import json
p = json.load(open('policy.json'))
def walk(n):
    if isinstance(n, dict):
        if n.get('tag') == '<your-tag>':
            print(n.get('outputSchema'))
        for v in n.values(): walk(v)
    elif isinstance(n, list):
        for v in n: walk(v)
walk(p)"

# List a schema's properties (top-level only — recurse for sub-schemas)
python3 -c "
import json
s = json.load(open('schemas/<iri>.json'))
doc = s['document'] if isinstance(s['document'], dict) else json.loads(s['document'])
print(sorted((doc.get('properties') or {}).keys()))"
```

## Step 4: Inspect the Dry Run with gdn

```
gdn policy artifacts <policyId>          All documents created       (GET /policies/{id}/dry-run/artifacts)
gdn policy transactions <policyId>       All mock Hedera transactions (GET /policies/{id}/dry-run/transactions)
gdn block show <policyId> <tag>          Current block state          (GET /policies/{id}/tag/{tag}/blocks)
gdn block history <policyId> <tag>       What a block has seen in this dry run
gdn policy restart <policyId>            Reset state, start over      (POST /policies/{id}/dry-run/restart)
gdn policy lifecycle <policyId>          The run the policy expects, per role, including every required assign
gdn policy visibility <policyId>         Every documents grid read as every role; exits 1 when a role cannot see a document family another role sees
```

`gdn login` handles authentication. Block state is read as the active virtual user (switch users with `gdn user login <policyId> <user>`), so check which user is active before reading a grid. When a document validator refuses a submission, `gdn block send` lists each failing condition.

## Common Failures Quick Reference

| Symptom | Where to look | Fix |
|---------|---------------|-----|
| Document is saved but not in the grid | `sendToGuardianBlock` `options` vs `documentSourceAddon` `filters` | Match `entityType` and `status` exactly |
| Grid shows for Admin, not PP | Event `actor` on the approval step; `gdn policy visibility` | Change `actor` to `"owner"` |
| Form is submitted, but nothing happens | Event chain after `requestVcDocumentBlock` | Check event wiring, `stopPropagation`, and `permissions` |
| Calculation field is wrong | `customLogicBlock` Test button | Check field paths and null handling |
| Field is missing from output VC | `done()` return shape | Align keys with `outputSchema` |
| External MRV is never aggregated | Missing `StartTimerEvent` | Wire project approval to the timer with `actor: "owner"` |
| dMRV only works once | `stepBlock` config | Add `cyclic: true` |
| VVB cannot see project documents | `permissions` on the display block | Add `"VVB"` to the `permissions` array |
| Submit succeeds, but the document is missing from the next-role grid | Calculation emitted a field not in the output schema (`additionalProperties: false`) | Run the schema-conformance walk and strip orphans in `cleanupCredentialSubjectForSchema` |

## If Still Stuck

- Read the relevant block documentation at `docs/guardian/workspace/policies/policy-creation/introduction/[blockname].md`.
- Compare against a working policy: unzip `Methodology Library/Verra/.../VM0033/VM0033.policy`, or export the live policy with `gdn policy export <policyId> --out live.policy`.
- Compare schema field keys against your code by checking the schema `$comment` terms against the code's field paths.
