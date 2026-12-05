---
name: guardian-calculations
description: Implement emission reduction calculations in Guardian's customLogicBlock JavaScript engine. Use this skill when writing or debugging JavaScript calculation code for baseline emissions (BE), project emissions (PE), leakage (LE), or net ER calculations inside a Guardian policy's customLogicBlock. Also covers tool integration (extractDataBlock pattern), artifact lookup tables, and testing via the Test button.
---

# Guardian Calculations

Use `customLogicBlock` to write JavaScript emission reduction calculations, including baseline emissions (BE), project emissions (PE), leakage (LE), and net ER, inside a Guardian policy.

## Guardian Docs Reference

Paths under `docs/`, `Methodology Library/`, and the service directories are in the Guardian repository. If the working directory is not a checkout of that repository, run `gdn source fetch` once (it takes seconds), then run `gdn source path` and read each path under the directory in its `path` field.

- **`customLogicBlock` docs:** `docs/guardian/workspace/policies/policy-creation/introduction/customlogicblock.md`
- **`calculateContainerBlock` and `mathAddon` docs:** `docs/guardian/workspace/policies/policy-creation/introduction/calculatecontainerblock-and-calculatemathaddonblock.md`
- **`VM0033` production code:** `docs/methodology-digitization-handbook/_shared/artifacts/er-calculations.js`
- **Test artifact:** `docs/methodology-digitization-handbook/_shared/artifacts/VM0033_Allcot_Test_Case_Artifact.xlsx`
- **Sample PDD VC:** `docs/methodology-digitization-handbook/_shared/artifacts/final-PDD-vc.json`

## All Available Variables in customLogicBlock

A `customLogicBlock` script runs inside a sandbox with the following variables and functions:

```javascript
done(result, final)   // REQUIRED — return result and pass to next block
user                  // PolicyUser — active user (.did, .username, .role)
documents             // PolicyDocument[] — ingress VC documents (main input)
mathjs                // mathjs library — math functions
artifacts             // Object[] — attached JSON artifacts in order added
formulajs             // formulajs library — Excel-compatible functions (SUMPRODUCT, VLOOKUP, IF...)
sources               // PolicyDocument[] — additional VCs from child add-on blocks
table                 // Helper for reading Table fields
debug(message)        // Debug logger — visible in Test UI Logs tab and dry-run
```

`console.log`, `console.warn`, and `console.error` route to `debug`. Beyond the names above, the sandbox exposes only standard JavaScript globals such as `JSON`, `Math`, `Date`, `Map`, and `Set`. Both `eval` and `new Function` are disabled, and execution stops after 30 seconds.

## Accessing Document Data

Read input values from `documents[0].document.credentialSubject[0]`. Field keys match the `"term"` value in each field's schema `$comment`. You can read nested sub-schemas, loop over arrays such as strata and annual data, or look up a record by key:

```javascript
const cs = documents[0].document.credentialSubject[0];

// Direct field access (matches field key in schema $comment "term")
const area = cs.stratum_area_i_t;
const period = cs.crediting_period ?? 40;

// Nested sub-schema
const be = cs.baseline_sub?.GHGBSL_total_i_t ?? 0;

// Array iteration (strata, annual data)
for (const yearRec of cs.annual_data ?? []) {
  for (const stratum of yearRec.strata ?? []) {
    // process
  }
}

// Find record by key
const yr2023 = (cs.annual_data ?? []).find(r => String(r.year_t) === "2023");
```

## Output Modes

Choose an output mode based on whether the block updates incoming VCs or creates a new one.

**Pass Original: ON** modifies the existing VC documents and returns the updated array through `done()`:
```javascript
const updated = documents.map(doc => {
  const cs = doc?.document?.credentialSubject?.[0];
  if (!cs) return doc;
  cs.GHGBSL_total = cs.GHGBSL_soil + cs.GHGBSL_biomass;
  return doc;
});
done(updated);
```

**Pass Original: OFF** builds a new VC against `outputSchema`. Every key passed to `done()` must match the `outputSchema` field keys exactly:
```javascript
done({
  monitoring_period: cs.monitoring_period,
  total_ER_t: calculateTotalER(cs),
  calculation_date: new Date().toISOString()
  // Fields must match outputSchema field keys exactly
});
```

## Standard BE / PE / LE / ER Structure

Organize calculations into separate functions for baseline emissions (BE), project emissions (PE), leakage (LE), and net ER. The example below computes baseline emissions across yearly data and strata, calculates net ER, and writes the rounded total to `cs.total_VCU`:

```javascript
const C2CO2 = 44 / 12;  // Carbon to CO2

function calcBaselineEmissions(cs) {
  for (const yearRec of cs.baseline_emissions?.yearly_data ?? []) {
    let yearTotal = 0;
    for (const stratum of yearRec.strata ?? []) {
      stratum.GHGBSL_soil_CO2 = -(C2CO2 * (stratum.delta_C_soil ?? 0)) * stratum.area_ha;
      stratum.GHGBSL_CH4 = stratum.IPCC_ch4_factor * stratum.area_ha * (cs.gwp_ch4 ?? 28);
      stratum.GHGBSL_total_i_t = stratum.GHGBSL_soil_CO2 + stratum.GHGBSL_CH4;
      yearTotal += stratum.GHGBSL_total_i_t;
    }
    yearRec.GHG_BSL = yearTotal;
  }
}

function calcNetER(cs) {
  let totalVCU = 0;
  for (const yearRec of cs.net_er?.yearly_data ?? []) {
    const bsl = getYearBSL(cs, yearRec.year_t);
    const wps = getYearWPS(cs, yearRec.year_t);
    yearRec.NERRWE = bsl - wps;
    totalVCU += yearRec.NERRWE;
  }
  cs.total_VCU = Number(totalVCU.toFixed(5));
}
```

## Tool Integration (3-block pattern)

Tool integration uses a 3-block sequence: an `extractDataBlock` to read tool inputs, a `customLogicBlock` to run the calculation, and a second `extractDataBlock` to write tool outputs.

```
extractDataBlock (tag: get_tool_input)
    ↓
customLogicBlock (tag: calc_ar_tool_14)
    ↓
extractDataBlock (tag: set_tool_output)
```

Read tool results from the credential subject, for example `cs.tool_ar_tool_14?.delta_C_TREE ?? 0`.

## Artifacts (Lookup Tables)

Attached JSON artifacts are available in `artifacts` in the order they were added, which lets you query lookup tables such as emission factors:

```javascript
const emissionFactors = artifacts[0];   // First JSON artifact

function getEmissionFactor(stratum_type) {
  return (emissionFactors ?? [])
    .find(r => r.stratum === stratum_type)?.factor ?? 0;
}
```

## Unit Conversion Constants

Define conversion constants at the top of the script. The default GWP values below are from IPCC AR5. Use the GWP set that the methodology names.

```javascript
const CARBON_TO_CO2 = 44 / 12;   // tC → tCO2e
const CO2_TO_CARBON = 12 / 44;   // tCO2e → tC
const GWP_CH4_DEFAULT = 28;      // IPCC AR5 (use the GWP set the methodology names)
const GWP_N2O_DEFAULT = 265;     // IPCC AR5
```

## Testing

To test a script in the UI, open the Policy editor, select the `customLogicBlock`, switch to the Code tab, and click the Test button in the bottom right.

- **Input:** Paste VC JSON from `gdn policy artifacts <policyId>` (the documents produced by a dry run) or use the sample in `final-PDD-vc.json`.
- **Output tab:** Shows the value returned by `done()`.
- **Logs tab:** Shows `debug()` output.
- **Errors tab:** Shows exceptions.

Add `debug()` calls inside the script to inspect intermediate counts and totals:

```javascript
debug("Year data count", cs.annual_data?.length);
debug("Final ER", cs.total_VCU);
```

To validate against the test artifact benchmark, compare `cs.total_VCU` against the expected ER value.

To run the same test without a browser, call the route behind the Test button, `POST /policies/{policyId}/dry-run/block`, through `gdn raw`. Guardian accepts it while the policy is in draft or dry run. Copy the `customLogicBlock`'s object out of the policy configuration (`gdn policy show <policyId>`) into a request body:

```json
{"block": {"blockType": "customLogicBlock", "...": "the block's configuration"},
 "data": {"type": "json", "input": "RunEvent", "output": "RunEvent", "document": {"...": "the input VC"}}}
```

```bash
gdn --timeout 120 raw POST /policies/<policyId>/dry-run/block --data test.json
```

The response contains the input and output documents, logs, and errors shown in the Test button's tabs. Guardian gives the block up to 60 seconds to run, which is also gdn's default deadline. Pass a longer `--timeout` as shown above, or gdn can stop waiting first and exit with code 3.

On 5 December 2026, every request to this route on Managed Guardian Service (Guardian 3.7.1) failed after about 60 seconds with `Timeout exceed (policy-event-dry-run-block)` and exit code 1, including a request for the example block in Guardian's API documentation. The route has not yet been tried on a self-hosted instance. The Test button sends the same request, so it may fail the same way. When that happens, test the calculation in a dry run instead. Submit an input document with `gdn block send` to the block whose event runs the `customLogicBlock`, then read the resulting document with `gdn policy documents <policyId> --include` or `gdn policy artifacts <policyId>`.

## Schema Conformance

Every Guardian schema is generated with `additionalProperties: false`, so every populated field that `done()` writes must exist in the output schema's `$ref` graph. If the output contains an undeclared field, Guardian silently rejects the document at submit time with no calculation error, and the issued VC never appears. This is one of the most common reasons a calculation looks right while the document never shows up.

### Three Discipline Rules

1. **Write only schema-canonical names:** Reading input fields with aliases is allowed, but every field you write must use its schema-canonical name.
   ```javascript
   // OK — accepts both legacy v1.2 and current v2.0 field names on INPUT
   const ncv = firstNumber(v?.ncv_b_i, v?.netCalorificValueTJPerTonne_NCVb_fuel, 1);

   // NOT OK — writes a field the schema doesn't declare
   case1.efb_for_back_calc = efbInput;   // ← internal helper; case1 schema rejects it

   // OK — write the canonical field, then strip the helper before done()
   case1.EFb_input = safeToFixed(efbInput, 7);   // declared on case2 / case3 schemas
   ```
   Input aliases are dead code in production because Guardian's submit-layer schema check strips unknown input fields before `customLogicBlock` runs. Keep them only while a stable rename path is in flight.

2. **Strip internal helpers before calling `done()`:** Remove internal helper fields with an explicit cleanup function before passing the result to `done()`.
   ```javascript
   function cleanupCredentialSubjectForSchema(cs) {
       // Internal calc helpers — schemas have additionalProperties:false
       if (cs?.case1) {
           delete cs.case1.efb_for_back_calc;
           delete cs.case1.EFb_input;        // case1 schema doesn't have it; case2 does
       }
       if (cs?.case3) {
           delete cs.case3.efb_for_back_calc;
           delete cs.case3.EG_p_input_y;     // Method-3-specific helper, not in schema
       }
       if (cs?.emission_reduction) {
           delete cs.emission_reduction.qualifies_for_crediting;   // not in ER sub-schema
       }
       return cs;
   }
   // ...
   cleanupCredentialSubjectForSchema(credentialSubject);
   done(adjustValues(credentialSubject));
   ```
   Build the list of fields to delete by running the calculation on representative fixtures and comparing the populated paths against the schema graph with the script below.

3. **Validate output against the schema graph during testing:** Run schema validation as part of testing rather than waiting for a submit failure. You can check every path with a 30-line Node script:
   ```javascript
   // schema-conformance.js — load all schemas, walk the $ref graph for the
   // outputSchema IRI, run the calc on representative fixtures, and assert
   // every populated path is accepted.
   const fs = require('fs'), path = require('path');
   const schemaByIri = {};
   for (const f of fs.readdirSync(SCHEMA_DIR)) {
       const s = JSON.parse(fs.readFileSync(path.join(SCHEMA_DIR, f), 'utf8'));
       const doc = typeof s.document === 'string' ? JSON.parse(s.document) : (s.document || {});
       schemaByIri[s.iri] = doc;
   }
   function expandPaths(iri, prefix = '', acc = new Set()) {
       const props = schemaByIri[iri]?.properties || {};
       for (const [k, def] of Object.entries(props)) {
           const here = prefix ? prefix + '.' + k : k;
           acc.add(here);
           const ref = def.$ref || def.oneOf?.[0]?.$ref;
           const itemRef = def.items?.$ref || def.items?.oneOf?.[0]?.$ref;
           if (ref && schemaByIri[ref]) expandPaths(ref, here, acc);
           // Array sub-schemas — use [] suffix so calc paths like foo[0].bar match.
           if (itemRef && schemaByIri[itemRef]) expandPaths(itemRef, here + '[]', acc);
       }
       return acc;
   }
   const accepted = expandPaths(OUTPUT_SCHEMA_IRI);
   // Walk the calc result, normalize foo[3] → foo[], compare against `accepted`.
   ```
   Because `additionalProperties: false` is set on all standard Guardian-generated schemas, any path outside the schema graph is a real bug.

### When Designing a New Calculation

- Decide which schema receives the output before writing any equations.
- Read the schema's `properties` list and treat it as the complete set of fields you can write. If you need an intermediate result that is not in the schema, either add the field to the schema (with `tool linkage` if appropriate, as described in `guardian-schema-builder`) or keep it in a local variable and discard it before calling `done()`.
- Exclude `@context`, `type`, `policyId`, `ref`, and `guardianVersion` from "missing required" checks, because Guardian populates these fields itself when issuing the VC.
- Use schema-canonical field names in test fixtures. A fixture that uses an input alias accepted only by the calculation will pass tests without representing real production input, because Guardian strips unknown fields at the submit layer first.

## customLogicBlock vs calculateContainerBlock

Use `customLogicBlock` for complex logic, loops, artifacts, or tool integration. Use `calculateContainerBlock` with `MathAddon` for simple linear math and individual field calculations.

| `customLogicBlock` | `calculateContainerBlock` + `MathAddon` |
|---|---|
| Complex logic, loops, and arrays | Simple linear math |
| Artifacts and external data | Field mapping and formulas |
| Tool integration | Simple multiplications and additions |
| Aggregated document building | Individual field computation |
