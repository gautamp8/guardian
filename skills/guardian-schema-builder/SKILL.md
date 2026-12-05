---
name: guardian-schema-builder
description: Design Guardian-compatible schemas for a carbon credit methodology, including PDD, Monitoring Report, Validation Report, Verification Report, onboarding forms, and calculation sub-schemas. Use this skill when deciding schema boundaries, field types, sub-schema structure, enum design, tool linkage, or when producing Excel import workbooks for any standard or methodology. Requires output from guardian-methodology-analysis. Does not cover publishing.
---

# Guardian Schema Builder

Schemas define the data structures for Verifiable Credentials (VCs). Every document a user submits or a calculation block writes must validate against one or more schemas.

## Guardian documentation reference

Paths under `docs/`, `Methodology Library/`, and the service directories are in the Guardian repository. If the working directory is not a checkout of that repository, run `gdn source fetch` once (it takes seconds), then run `gdn source path` and read each path under the directory in its `path` field.

- Schema types: `docs/guardian/workspace/schemas/available-schema-types.md`
- Schema API: `docs/guardian/workspace/schemas/` (Excel workbook format is in `import-and-export-excel-file-user-guide.md`)
- Methodology handbook: `docs/methodology-digitalization/methodology-digitization-handbook/part-3/`
- Example PDD schema: `docs/methodology-digitization-handbook/_shared/artifacts/PDD-schema.xlsx`
- Example Monitoring Report (MR) schema: `docs/methodology-digitization-handbook/_shared/artifacts/Monitoring-schema.xlsx`
- Example VC output: `docs/methodology-digitization-handbook/_shared/artifacts/final-PDD-vc.json`
- Commands for previewing, importing, exporting, and sampling schemas: the `gdn` skill

Treat project-specific examples elsewhere in the repository as references, not defaults.

## Scope rule

Keep the schema design process generic across:

- Standards: Gold Standard, Verra, CDM, internal methodologies, and others
- Schema families: onboarding, project description, monitoring, validation, verification, calculation inputs, calculation outputs, and helper or lookup schemas
- Methodology styles: narrative-heavy, parameter-heavy, sampled-monitoring, direct-measurement, dMRV, AFOLU, energy, waste, cookstoves, and removals

Do not hardwire the workflow to a single standard, methodology, report template, or repository artifact.

## Standard schema set

Most methodologies use some combination of the schemas below. Create only the schemas that the methodology and workflow actually need.

| Schema | Who fills it | Contents |
|--------|-------------|---------|
| Account Registration / Onboarding | Project Developer, VVB, other actors | Organization, contacts, role, and approvals |
| Project Details | Project Developer | Boundary, geography, timeline, eligibility, and context |
| PDD | Project Developer | Ex-ante baseline, project, and leakage assumptions, plus design narrative |
| Monitoring Report | Project Developer | Ex-post monitored values for a reporting period |
| Validation Report | Validator / VVB | Assessment of the design document and methodology application |
| Verification Report | Verifier / VVB | Assessment of the monitoring report and monitored results |
| Calculation Input Schema(s) | Project Developer, system, sensors, operators | Parameters used by calculations |
| Calculation Output Schema(s) | Workflow blocks | BE/PE/LE/ER outputs and intermediate results |

## Starting point

Start from the strongest source available, in this order of preference:

1. A test artifact Excel workbook, if one exists
2. The methodology parameter table from `guardian-methodology-analysis`
3. Official document templates or example reports
4. Existing policy schemas with matching business meaning

Before designing fields, classify every source field into one of five roles: user-input, monitored, default value, calculated, or workflow-populated. That classification drives the schema design.

## Architecture rule

Separate narrative and context schemas from calculation schemas. Unless the methodology is truly small, avoid flattening narrative sections and dense equation inputs into one giant schema. The preferred split separates a **Description / narrative schema** from a **Calculation / parameter schema**.

## Schema families

### Human-authored document schemas

These include PDD, Monitoring Report, Validation Report, Verification Report, and onboarding forms. Design them for a clear reviewer flow, section-level traceability, and enough flexibility to handle project variation. Use repeating sub-schemas for findings, evidence, contacts, annual rows, strata, appendices, interview logs, and parameter tables. Capture the important structure and data, and skip cosmetic details of the source document.

### Calculation input schemas

These cover baseline inputs, project emissions inputs, leakage inputs, annual monitoring inputs, and strata-level or device-level inputs. Design them around equation alignment, stable field keys, and a clear distinction between raw inputs and derived values. Use repeatable arrays for years, devices, strata, fuels, surveys, or samples.

### Calculation output and helper schemas

These cover BE/PE/LE/ER result schemas, intermediate result schemas, and helper sub-schemas for lookup or workflow writes. Design them for deterministic block writes instead of narrative readability.

## Field types

Prefer the simplest field type that preserves validation quality. The most commonly used types are:

| Type | Use when |
|------|---------|
| `String` | Free text |
| `Number` | Decimal measurements |
| `Integer` | Whole counts |
| `Enum` | Controlled choices; requires an entry in the `Enums` sheet |
| `Boolean` | Yes/No flags |
| `Postfix` | Quantities with units shown in-field |
| `Date` | Dates and monitoring period bounds |
| `GeoJSON` | Project boundary or geometry |
| `Help Text` | Section headers |
| Sub-schema name | Grouped or repeating data; the `Type` cell names the embedded schema |
| `Auto-Calculate` | Fields computed from other fields |
| `File` | Uploaded supporting documents |

## Field key naming

Field keys appear in schema comments and in block logic. Follow these conventions:

- Use `snake_case`.
- Keep names stable across related schemas.
- Reuse methodology variable names where they are already meaningful.
- In calculation schemas, optimize keys for logic readability.
- In narrative schemas, optimize keys for meaning and traceability.

For example, if VM0033 uses a parameter consistently across PDD, MR, and logic, keep the same key in all three places unless there is a strong reason to diverge.

### Avoid alias-rich field naming

Pick **one** field key per concept. Do not introduce two field names for the same parameter (such as `ncv_b_i` and `netCalorificValueTJPerTonne_NCVb_fuel`) unless you are mid-rename with a deprecation plan.

This matters for two reasons. First, every Guardian schema sets `additionalProperties: false`, so Guardian's submit layer filters out any field name that the schema does not declare. Any alias left out of the schema never reaches production. Second, `customLogicBlock` code that falls back across aliases with `firstNumber(v?.alias_a, v?.alias_b, …)` for backward compatibility leaves dead branches that are exercised only by tests using the unsupported alias.

When a schema rewrite requires changing a field name, perform one atomic rename across the schema, the calculation input reads, and any sub-schema references. Do not add a parallel alias.

## Sub-schema patterns

Use repeating sub-schemas whenever data is naturally tabular or repeated. If a source document contains a repeated table, model it as a repeating sub-schema before considering flat fields.

Common examples include annual data rows, strata rows, device rows, fuel rows, findings logs, evidence reviewed, stakeholder consultation records, SDG or co-benefit rows, parameter tables, and additional project-specific sections.

## Tool handling rule

Most human-authored schemas do **not** need Guardian tools. As a rule of thumb, human-authored schemas need no tool linkage, while workflow-populated schemas usually do.

Leave `Tool` and `Tool Id` blank when the schema covers only narrative document sections, manual report inputs, onboarding data, or reviewer findings and evidence logs.

Populate `Tool` and `Tool Id` only when the schema depends on workflow blocks, such as when:

- `customLogicBlock` writes calculated outputs
- `extractDataBlock` reads from or writes to the schema
- workflow logic populates helper fields
- the schema serves mainly as a calculation output surface

Never invent placeholder `Tool Id` values in Excel artifacts.

## Conditional visibility

Use visibility conditions for true branching logic, not to hide poor schema design. A condition in the `Visibility` column uses the controlling field's `Test Value` cell (column L in exported workbooks) instead of its field key:

| Condition | Expression |
|-----------|-----------|
| Always visible | Blank, or `TRUE` |
| Always hidden | `Hidden` (or `FALSE`) |
| Show if a field equals a value | `EXACT(L7,"value")` |
| Show if a field does not equal a value | `NOT(EXACT(L7,"value"))` |
| Show if both conditions are true | `AND(EXACT(L7,"a"),EXACT(L9,"b"))` |
| Show if either condition is true | `OR(EXACT(L7,"a"),EXACT(L9,"b"))` |
| Calculated field | `Auto`, with the expression in `Parameter` |

Guardian reports anything else as an invalid `Visibility` formula. To see the exact syntax for a specific case, configure the condition once in Guardian's schema editor and export the schema with `gdn schema export <schemaId>`.

## Excel output rule

The final deliverable is usually a Guardian-importable `.xlsx` workbook containing:

- A root schema sheet
- Sub-schema sheets as needed
- One shared `Enums` sheet with the columns `Enum Name`, `Loaded to IPFS`, and `Value`, where each enum field's `Parameter` names its `Enum Name`

Each schema sheet starts with a header block (schema name, description, type, and `Tool` and `Tool Id` where relevant) above the table of fields. Guardian 3.8 uses these field column names:

`Key | Description | Type | Required Field | Visibility | Parameter | Allow Multiple Answers | Test Value | Default Value | Suggest Value`

Optional columns include `Updatable Field`, `Private Field`, `Advisory Text`, and `Read-only Default`. Workbooks with the older column names (`Field Type`, `Question`, `Answer`, `Default`, `Suggest`) still import. To ensure your columns match the target instance, start from the instance's own template (`gdn schema template --out template.xlsx`) or an exported schema (`gdn schema export <schemaId>`). The format is documented in `docs/guardian/workspace/schemas/import-and-export-excel-file-user-guide.md`.

Before importing, validate the workbook with `gdn schema preview <file>`. The command exits 1 when Guardian reports any error and lists every problem under `errors`. Once clean, import the workbook into a policy's topic with `gdn schema import <file> --policy <policyId>`. Importing also adds scaffolding blocks for the new schemas at the start of the policy flow.

If building the workbook by hand would be repetitive, write a task-specific script during the task. Follow the schema design rules here instead of committing to one fixed script.

## JSON exports and submission fixtures

After importing a schema workbook, you will often need to prepare three artifacts:

- Schema JSON exports for review (`gdn schema show <schemaId>`)
- Realistic sample document payloads (`gdn schema sample <schemaId>` gives the exact keys)
- Request JSON files to submit with `gdn block send <policyId> <tag> <file>`

When building fixtures and payloads:

- Wrap request payloads in Guardian's submit shape: `{"document": {...}, "ref": null}`.
- Omit Guardian-managed system fields that Guardian fills automatically, such as `@context`, `type`, `policyId`, and `guardianVersion`.
- Populate sample payloads with real project data whenever source documents exist.
- Use `gdn schema sample <name> --bundle <file.policy> --fill-blanks <fixture.json> --out <fixture.json>` to fill a fixture's blank plain-text fields offline so every mapping is exercised.
- Normalize OCR-corrupted dates or values carefully and record that inference.
- Keep payload keys aligned exactly to the exported schema field keys.
- Represent repeated sections as arrays of row objects matching the exported sub-schema shape.

When validating exported JSON schemas locally, keep in mind that Guardian-exported schemas are not always standards-clean: they may include system-required fields or internal `$ref` and `$id` patterns that need light normalization before running external validators. Validate the non-system, user-supplied payload content, not just the full VC envelope.

Write a small task-specific validator or fixture generator when useful, without locking the workflow to one permanent script.

## Practical workflow

1. Identify which schemas the methodology and workflow need.
2. Classify fields as narrative, monitored, defaulted, calculated, or workflow-populated.
3. Separate narrative and calculation concerns.
4. Group repeated structures into sub-schemas.
5. Define enums only where free text would create ambiguity for reviewers or logic.
6. Decide whether any schema requires tool linkage.
7. Produce the import workbook, preview it (`gdn schema preview`), and import it (`gdn schema import --policy`).
8. Check that field keys are consistent across related schemas.

## Validation checks

Before finalizing a workbook, verify that:

- Every enum field's `Parameter` matches an `Enum Name` in the `Enums` sheet.
- Every sub-schema reference exists.
- Repeating data uses `Allow Multiple Answers = true`.
- Field keys are unique within each schema.
- Visibility expressions reference real fields.
- Tool-linked schemas use only real tool metadata.
- Calculation schemas align with the parameter table and logic needs.

An importable workbook is only the baseline. Policy blocks, calculation code, and reviewers all need the resulting structure to make sense once they start using it.

### Coordinate with the calculator output

Guardian generates schemas with `additionalProperties: false` by default. As a result, **every field that a `customLogicBlock` writes to a `credentialSubject` must be declared somewhere in the output schema's `$ref` graph**, whether as a top-level field, a sub-schema field, or an array item field. Any undeclared field is silently dropped at submit, and the document never appears for the next role.

When finalizing a calculation schema:

1. Walk the schema's `$ref` graph and produce a flat list of accepted dot-paths across top-level fields and every transitively referenced sub-schema, using `[]` for repeating arrays.
2. Cross-check that list against the calculator's intended output. Every field the calculator writes that is missing from the list must either be added to the schema or stripped in the calculator's cleanup function before `done()`.
3. Keep internal calculator helpers (per-method intermediate values used only for cap math, version flags, and debug breadcrumbs) in the calculator's local scope and out of the schema and `credentialSubject`. Keep the schema field set minimal and externally meaningful.

A short Node validator that runs this check end-to-end is in `guardian-calculations` (Schema Conformance section). Run it whenever the schema or the calculator changes.
