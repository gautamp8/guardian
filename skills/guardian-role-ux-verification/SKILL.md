---
name: guardian-role-ux-verification
description: Verify any Guardian policy end to end from each user role's perspective. Derive the steps from the policy's own blocks, run them as every role via gdn, check that every role can see the documents it should see, and walk the UI as each role. Use after importing or fixing a policy, before marking it done.
---

# Verifying a policy as each role uses it

This procedure is not specific to carbon or to any methodology. You derive everything from the policy's own structure: roles come from `policyRoles`, steps come from block types, and document families come from the schemas that source blocks filter on. A policy for supply-chain attestation or device registration goes through the same procedure.

## Why single-account checks miss visibility bugs

Any check that reads a policy using **one** account (usually the Standard Registry, which sees everything) misses the failure that matters most to a user: a role that cannot see its own documents. In that case, the block returns `200` with an empty list, which is indistinguishable from "nothing submitted yet".

Two consequences follow, and both have caused failures in practice:

- **An "end to end" run that stops at the last form proves only the calculation path:** a run where every document has the same owner never exercises the permission model.
- **A missed hand-off fails silently:** a grid scoped with `onlyAssignDocuments` shows nothing until something writes `assignedTo`. Skip that assignment and the next role's screen stays empty, with no error.

## 1. Derive the steps from the policy

Do not rely on memory to decide which steps to run. Inspect the policy directly:

```
gdn policy lifecycle <policyId>
```

This command reads the policy and returns its roles. For each role, it lists the forms, the hand-offs (`ASSIGN`), the decision buttons with the labels users see, and any mint and report blocks. `assignments_required` gives the count of required assignments that you must not miss.

On one VM0048 policy, this command reported **5** required assignments where the test run had been performing 2. Two of the three missing assignments were the exact ones whose absence left the project proponent looking at empty grids.

**Every `ASSIGN` is a required step with a deadline:** perform each one as soon as the document is created. Assigning a document after another block has re-saved it (for example, after a registry approval) can silently do nothing: the call returns `200`, and on VM0048 it also produced a duplicate document.

## 2. Run the policy headlessly as every role

`gdn` is faster than the UI and returns the ids the next steps need.

```
gdn user create <policyId>          # one virtual user per role
gdn user login  <policyId> "<user>"
gdn user role   <policyId> "<role>"
gdn block send  <policyId> <tag> <fixture.json>
```

Keep two block payload rules in mind:

- **`interfaceActionBlock`:** takes the whole document, not `{documentId, value}`. Read the row from its grid, set the field, and send the row back. `setData` receives the document and triggers its event from it.
- **`buttonBlockAddon`:** takes `{"documentId": "<id>"}`.

## 3. Check document visibility across roles

```
gdn policy visibility <policyId>        # exits 1 if it finds any
```

Run this command **after** the lifecycle has produced documents. Before that, every grid is legitimately empty and the check proves nothing. Run it **before the mint** if you can: the block API returns each grid's full payload with no count-only form, so a verifiable presentation carrying tens of thousands of NFT serials is transferred once per role just to measure its length.

Comparing one grid across roles finds nothing: a role-scoped policy gives each grid to exactly one role, so every other role sees it as "hidden" and there is nothing to compare. What several roles share is the **document**. For that reason, the check groups grids by the schema their sources filter on and compares row counts inside that family. The proponent's, the VVB's, and the registry's views of one document type are three views of one thing, so one role showing zero rows while another shows rows is a finding.

A `403`/`503` response means the policy does not allow that role to see the block. That is a designed boundary, not a finding.

## 4. Walk the UI as each role

Walk **every tab** for **every role**. On each tab, check the controls present versus answered, the tables and their row counts, and any validation errors. Take screenshots of the tabs carrying the policy's substantive content.

Look beyond confirming that a page rendered:

- **Grids empty for this role but populated for another:** the visibility issue from §3, confirmed in the UI.
- **Section numbers that extend their parent:** verify subsection numbering follows its parent (for example, `5.1` under `5`, not `3.3.2`).
- **Fields from the right source document:** a cloned policy shows its parent's fields, and often only the form reveals it.
- **Dropdown options:** open every dropdown and read the options. A `<select>` that renders does not guarantee it accepts your value. VM0048 declared a module that the registry's own dropdown did not offer, so the row could never bind.
- **Prescribed fields left blank:** check for fields prescribed by the source document that appear blank, which means every user must retype the standard by hand.

## 5. Cross-check automated counts against screenshots

A counting script can be wrong in ways that hide completed work. Guardian and Project Hub both render narrative fields as custom widgets rather than `<textarea>`:

- Project Hub uses `div.custom-editor .content-preview`, so a selector counting `input, textarea` reports a fully answered section as empty.
- Counting radio buttons by `.checked` scores every unselected option in a group as blank.

In one example, a first sweep of a tab reported **2 of 50 filled**, while the true figure was **88 of 88**. Cross-check any automated count against a screenshot before reporting it as a finding.

## 6. Verify the final outputs and document ownership

The run is finished when:

- The mint produced a token with serials, and the amount matches the verified figure.
- The report block returns the document lineage.
- The chain carries **more than one DID**. A chain whose documents share one owner means one account played every role, which is the most common way a "successful end-to-end test" proves nothing.

Report the numbers: totals, serial range, token id, and the distinct DIDs.

## Notes

- Do not run `gdn policy visibility` while a lifecycle script is running. Both switch the active virtual user and will corrupt each other.
- Browser sessions are per-profile. If a tab lands on a sign-in page, check which browser your browser tool is connected to (in Claude in Chrome, `list_connected_browsers`) before concluding the session expired. A second connected Chrome browser with no session looks exactly like a logout.
