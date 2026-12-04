# Guardian agent skills

These skills teach a coding agent to digitise an environmental methodology into a Guardian policy and test it, using [gdn](../gdn/README.md) for every step that touches a Guardian instance. Each skill is a directory containing one `SKILL.md` file with a short description that tells the agent when to load it, followed by the instructions it follows.

## The skills

| Skill | What it does |
|---|---|
| [`gdn`](gdn/SKILL.md) | Operates a Guardian instance from the command line: logging in, importing schemas and policies, running dry runs, submitting documents to blocks, and recording tests. The other skills call `gdn` for anything that reads or changes the instance. |
| [`guardian-methodology-analysis`](guardian-methodology-analysis/SKILL.md) | Reads a methodology from its test artifact workbook when one is available, or from the PDF otherwise, and extracts every equation and parameter along with the calculation structure the policy needs. |
| [`guardian-schema-builder`](guardian-schema-builder/SKILL.md) | Designs the schemas (project description, monitoring report, validation and verification reports, onboarding forms, and calculation sub-schemas) and produces the Excel workbooks that Guardian imports. |
| [`guardian-policy-builder`](guardian-policy-builder/SKILL.md) | Wires the workflow blocks: the roles and their steps, the schema each block uses, the events between blocks, and any external MRV data feed. |
| [`guardian-calculations`](guardian-calculations/SKILL.md) | Writes the `customLogicBlock` JavaScript that computes baseline emissions, project emissions, leakage, and net emission reductions. |
| [`guardian-debug`](guardian-debug/SKILL.md) | Finds why a document does not appear in a grid, a calculation gives a wrong or missing value, or a block does not fire. |
| [`guardian-role-ux-verification`](guardian-role-ux-verification/SKILL.md) | Runs a finished policy as every role, checks that each role can see the documents it should, and steps through the UI as each role. |

## Order of use

To build and test a policy, use the skills in this order:

1. `guardian-methodology-analysis` produces the parameter table and calculation structure.
2. `guardian-schema-builder` turns those into schemas and import workbooks.
3. `guardian-policy-builder` places the schemas on blocks and wires the workflow.
4. `guardian-calculations` writes the calculation code inside the policy.
5. `guardian-role-ux-verification` runs the finished policy as every role before it is considered complete.

Use `guardian-debug` whenever something in steps 3 to 5 does not behave as expected, and `gdn` throughout. Each skill states what it needs from the previous one. For example, `guardian-policy-builder` needs the schema ids produced when the schemas are imported.

One additional skill, `methodology-registry-parity`, checks that a policy's documents match the document template of the registry it submits to, such as Verra Project Hub or Gold Standard. It is not in this directory because it depends on `dgz`, the methodology digitisation toolkit, and ships in `CarbonMarketsHQ/dgz`.

## Before you start

* Install `gdn` and log in to a Guardian instance. [Installing gdn](../docs/gdn/installation.md) and [Logging in](../docs/gdn/authentication.md) cover both a self-hosted instance and Managed Guardian Service.
* The skills cite documentation in this repository, such as `docs/guardian/workspace/policies/policy-creation/introduction/customlogicblock.md`. They work best when a checkout of this repository is in the agent's working directory or available to it.
* The skills follow Guardian 3.8, the version on this repository's `develop` branch.

## Installing the skills

### With the skills CLI

The [skills CLI](https://github.com/vercel-labs/skills) installs skills for Claude Code, Codex, and most other coding agents. Run it from the project directory the agent works in:

```bash
npx skills add "gautamp8/guardian#feat/guardian-agent-skills" --skill '*' -a claude-code -y
```

Flags:

* `-a`: chooses the agent (`claude-code` installs into `.claude/skills/`, and `codex` installs into `.agents/skills/`). Repeat `-a` to install for several agents at once.
* `-g`: installs for your user account instead of the current project.
* `--list`: lists the skills without installing them.
* `--copy`: copies the files instead of linking them.

Run `npx skills update` later to fetch newer versions.

By default, the CLI sends anonymous usage data and security-audit requests. Set `DO_NOT_TRACK=1` to turn both off.

### By copying the files

Because each skill is a directory holding one `SKILL.md` file, copying the directories is enough. The Guardian repository is large, so the clone below fetches only the latest commit (`--depth 1`) and checks out only the `skills` directory (`--sparse` and `sparse-checkout`):

```bash
git clone --depth 1 --filter=blob:none --sparse --branch feat/guardian-agent-skills https://github.com/gautamp8/guardian.git guardian-skills
git -C guardian-skills sparse-checkout set skills
mkdir -p .claude/skills
cp -R guardian-skills/skills/gdn guardian-skills/skills/guardian-* .claude/skills/
```

Those commands install the skills for Claude Code in the current project. For another agent or for every project under your user account, copy the directories to the corresponding location:

| Agent | This project | Every project |
|---|---|---|
| Claude Code | `.claude/skills/` | `~/.claude/skills/` |
| Codex | `.agents/skills/` | `~/.agents/skills/` |

For other agents, see the [skills CLI agent table](https://github.com/vercel-labs/skills/blob/main/docs/agents.md).

### For agents that do not load skills

An agent that does not load skills can still use them. Point its instructions file, such as `AGENTS.md`, at the `SKILL.md` files and ask it to read the relevant one before each task.

## Verifying the installation

Start a new agent session after installing, then ask the agent which skills it has to confirm that it found them.
