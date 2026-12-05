---
name: guardian-methodology-analysis
description: Analyze a carbon credit methodology to extract all equations, parameters, and calculation structure needed to digitize it into a Guardian policy. Use this skill when starting to digitize a new methodology, given a PDF from a standards body (Verra, Gold Standard, CDM, etc.), or when determining what schemas and calculations a new policy requires. Handles both test artifact Excel (primary) and PDF-only (fallback) paths.
---

# Guardian Methodology Analysis

This is the first step in digitizing a methodology into a Guardian policy. Its outputs feed `guardian-schema-builder`, `guardian-calculations`, and `guardian-policy-builder` (detailed under Outputs of This Skill).

## Guardian Docs Reference

Paths under `docs/`, `Methodology Library/`, and the service directories are in the Guardian repository. If the working directory is not a checkout of that repository, run `gdn source fetch` once (it takes seconds), then run `gdn source path` and read each path under the directory in its `path` field.

- Block documentation: `docs/guardian/workspace/policies/policy-creation/introduction/`
- Policy API: `docs/developer-tools-and-resources/api-reference/policy-creation-using-the-guardian-apis/`
- Schema API: `docs/guardian/workspace/schemas/` (the Excel format is documented in `import-and-export-excel-file-user-guide.md`)
- Methodology handbook: `docs/methodology-digitalization/methodology-digitization-handbook/`
- VM0033 reference markdown: `docs/VM0033-methodology-pdf-parsed/VM0033-Methodology.md`
- `gdn` (the command-line client these skills use to reach Guardian): the `gdn` skill and `gdn --help`

## Step 0: Check for a Test Artifact Excel File First

Before doing anything else, ask the user:

> "Does the standards body provide a test artifact Excel file for this methodology? Verra, Gold Standard, and others often publish one alongside the methodology PDF. It contains sample project data, embedded formulas for Emission Reductions (ER) calculations, and expected output values."

- **If yes, follow Section A (primary path):** the test artifact is the authoritative representation of the methodology's calculations.
- **If no, follow Section B (fallback):** start from the methodology PDF.

## Section A: Test Artifact Excel Analysis

Start here whenever the standards body provides a test artifact Excel file, because it is what the standards body validates against.

### What to Extract

1. **Map the sheet structure:** each sheet typically corresponds to one calculation domain:
   - Project inputs and details
   - Baseline Emissions (BE), often split by source (soil CO2, soil CH4, N2O, biomass)
   - Project Emissions (PE)
   - Leakage (LE), which is zero for some methodologies
   - Net Emission Reductions / VCU totals
   - Tool sheets (AR-Tool14, CDM Tool 03, etc.)

2. **Classify every row and column in each sheet:**

   | Cell type | How to identify | Schema implication |
   |-----------|----------------|-------------------|
   | Input cell | No formula (entered by the user) | Required field in PDD or Monitoring Report (MR) schema |
   | Formula cell | Has an `=...` formula | Auto-Calculate field or customLogicBlock calculation |
   | Constant/default | Hardcoded value with no formula | Default value field (pre-filled) |
   | Lookup | References another sheet or table | Embedded default or artifact lookup table in customLogicBlock |

3. **Build the parameter table:** extract parameters from the sheet columns and rows using the Parameter Table Template below.

4. **Trace the ER formula backwards:** find the final VCU/ER cell and follow cell references recursively to the leaf inputs. This follows the same decomposition process as Section B, Step 3, using Excel cell references instead of methodology prose.

5. **Record the expected output:** treat the final ER number in the artifact as your validation benchmark, and compare customLogicBlock output against it during dry-run testing.

6. **Keep the sample input data:** use the test values from the artifact to validate the Guardian policy with the customLogicBlock Test button.

## Section B: PDF Analysis (Fallback)

### Step 1: Convert PDF to Markdown

```bash
export TORCH_DEVICE=cpu
GOOGLE_API_KEY=$GEMINI_API_KEY marker_single "/path/to/methodology.pdf" \
  --use_llm --format_lines --output_format markdown --paginate_output
```

Save the output to `docs/[methodology-code]-pdf-parsed/`. For a completed example, see `docs/VM0033-methodology-pdf-parsed/VM0033-Methodology.md`.

### Step 2: Read in This Order

1. **Applicability Conditions:** confirms that this methodology applies to the project type.
2. **Quantification of GHG Emission Reductions:** contains the core equations (read this section most carefully).
3. **Monitoring Requirements:** specifies which parameters are measured and at what frequency.
4. **Project Boundary:** defines which emission sources, sinks, and reservoirs are in scope.
5. **Baseline Scenario:** defines the reference against which emission reductions are measured.

### Step 3: Recursive Equation Decomposition

Start from the final ER formula and work backwards recursively until every variable resolves to a leaf value rather than another equation:

```
Final ER: NERRWE = GHGBSL - GHGWPS + FRP - GHGLK
  ↳ GHGBSL = sum of GHG_BSL_soil_i_t + GHG_BSL_biomass_t over t
      ↳ GHG_BSL_soil_i_t = A_i_t x GHGBSL_soil_CO2_i_t + ...
            ↳ A_i_t  [MONITORED: stratum area, ha]
            ↳ GHGBSL_soil_CO2_i_t = -(44/12) x delta_C_BSL_soil_i_t
                  ↳ delta_C_BSL_soil_i_t [DEFAULT: IPCC table or field data]
  ↳ GHGWPS = ...
  ↳ FRP    [DEFAULT: 0 for most wetland restoration projects]
  ↳ GHGLK  [DEFAULT or CALCULATED from leakage formula]
```

### Step 4: Identify Referenced Tools

Treat any referenced tool or module (such as "CDM Tool XX", "AR-Tool YY", or "VCS Module ZZ") as a separate digitization task. For each tool, record:

- Tool name and version
- Input parameters it consumes
- Output parameters it produces

In Guardian, tools integrate using the pattern `extractDataBlock (get) → customLogicBlock (calc) → extractDataBlock (set)`.

Before treating a tool as new work, check whether it is already digitized. Run `gdn tool list --table` to list the tools on the instance, and run `gdn tool preview <messageId>` to inspect a tool published by another instance, using its Hedera message id. The Methodology Library in this repository holds digitized tools as well.

## Parameter Table Template

| Parameter | Field Key | Classification | Unit | Source | Notes |
|-----------|-----------|---------------|------|--------|-------|
| Stratum area | `stratum_area_i_t` | Monitored | ha | Field measurement | Per stratum per year |
| Crediting period | `crediting_period` | User-input | years | Project decision | Fixed at project start |
| GWP CH4 | `gwp_ch4` | Default | None | IPCC AR5 | Default: 28 (use the GWP set the methodology names) |
| Baseline soil CO2 | `GHGBSL_soil_CO2_i_t` | Calculated | tCO2e/yr | Eq. 8.1.1 | customLogicBlock |

Each classification maps to a schema or calculation role:

- **Monitored:** required field in the Monitoring Report schema.
- **User-input:** required field in the PDD schema.
- **Default:** pre-filled default value field (can be overridden).
- **Calculated:** computed by customLogicBlock.

## Outputs of This Skill

Hand off these outputs to the downstream skills:

- **`guardian-schema-builder`:** parameter table, schema groupings, and conditional logic identified.
- **`guardian-calculations`:** full recursive equation tree, test benchmark values, and test artifact Excel path.
- **`guardian-policy-builder`:** tool list and whether the policy needs dMRV or external data flow.
