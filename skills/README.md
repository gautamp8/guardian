# Guardian agent skills

These skills teach a coding agent to digitise an environmental methodology into a Guardian policy and test it. They use the [gdn](../gdn/README.md) command-line tool for every step that touches a Guardian instance. Each skill is a directory containing one `SKILL.md` file, with a short description that tells the agent when to load it followed by the instructions to carry out.

## The skills

To build and test a policy, work through steps 1 to 5 in order. Use `gdn` throughout, and use `guardian-debug` whenever something in steps 3 to 5 does not behave as expected.

| When to use | Skill | What it does |
|---|---|---|
| Step 1 | [`guardian-methodology-analysis`](guardian-methodology-analysis/SKILL.md) | Reads a methodology from its test artifact workbook when one is available, or from the PDF otherwise, and extracts every equation and parameter into the parameter table and calculation structure the policy needs. |
| Step 2 | [`guardian-schema-builder`](guardian-schema-builder/SKILL.md) | Designs the schemas (project description, monitoring report, validation and verification reports, onboarding forms, and calculation sub-schemas) from that parameter table and calculation structure, and produces the Excel workbooks that Guardian imports. |
| Step 3 | [`guardian-policy-builder`](guardian-policy-builder/SKILL.md) | Places the schemas on workflow blocks and wires the roles and their steps, the events between blocks, and any external MRV data feed. |
| Step 4 | [`guardian-calculations`](guardian-calculations/SKILL.md) | Writes the `customLogicBlock` JavaScript inside the policy to compute baseline emissions, project emissions, leakage, and net emission reductions. |
| Step 5 | [`guardian-role-ux-verification`](guardian-role-ux-verification/SKILL.md) | Runs the finished policy as every role, checks that each role sees the documents it should, and steps through the UI before treating the policy as complete. |
| Steps 3 to 5 | [`guardian-debug`](guardian-debug/SKILL.md) | Finds why a document does not appear in a grid, a calculation gives a wrong or missing value, or a block does not fire. |
| All steps | [`gdn`](gdn/SKILL.md) | Operates a Guardian instance from the command line: logging in, importing schemas and policies, running dry runs, submitting documents to blocks, and recording tests. The other skills call `gdn` for anything that reads or changes the instance. |

Each skill states what it needs from the previous one. For example, `guardian-policy-builder` needs the schema ids produced when the schemas are imported.

One additional skill, `methodology-registry-parity`, checks that a policy's documents match the document template of the registry it submits to, such as Verra Project Hub or Gold Standard. It is not in this directory because it depends on `dgz`, the methodology digitisation toolkit, and ships in `CarbonMarketsHQ/dgz`.

## Installing the skills

### With gdn

The skills ship inside the gdn package, so installing gdn and running one command installs them:

```bash
uv tool install gdn          # or: pipx install gdn
gdn skills install           # Claude Code, this project: ./.claude/skills/
```

Run `gdn skills install` from the project directory the agent works in.

Flags for `gdn skills install`:

* `--global`: installs for every project under your user account.
* `--agent codex` or `--agent agents`: installs into `.agents/skills/`.
* `--dest <dir>`: installs into any other agent's skills directory.
* `--force`: overwrites a skill you have edited. Without it, edited skills are never overwritten.

Run `gdn skills list` to see the bundled skills. To update the skills, upgrade gdn (`uv tool upgrade gdn`) and run `gdn skills install` again. [Setting up gdn for an agent](../docs/gdn/setup.md#agent-skills) covers the options and what each status in the output means.

### With the skills CLI

The [skills CLI](https://github.com/vercel-labs/skills) installs skills for Claude Code, Codex, and most other coding agents, and finds the skills in this directory. It clones the repository it installs from, and the Guardian repository is large. On 4 December 2026, installing straight from GitHub took about 7 minutes, longer than the CLI's default clone timeout of 5 minutes. Fetching only the `skills` directory first takes seconds. Run these commands from the project directory the agent works in:

```bash
git clone --depth 1 --filter=blob:none --sparse --branch feat/guardian-agent-skills https://github.com/gautamp8/guardian.git guardian-skills
git -C guardian-skills sparse-checkout set skills
npx skills add ./guardian-skills --skill '*' -a claude-code -y
```

The clone fetches only the latest commit (`--depth 1`) and checks out only the `skills` directory (`--sparse` and `sparse-checkout`). The CLI copies the skills from `guardian-skills` into the project, so you can delete `guardian-skills` afterwards or keep it for updating later.

To install straight from GitHub instead, raise the clone timeout to 15 minutes:

```bash
SKILLS_CLONE_TIMEOUT_MS=900000 npx skills add "gautamp8/guardian#feat/guardian-agent-skills" --skill '*' -a claude-code -y
```

Flags for the `add` command:

* `-a`: chooses the agent. With `claude-code`, the skills are installed in `.agents/skills/` and `.claude/skills/` links to them. With `codex`, they are installed in `.agents/skills/`. Repeat `-a` to install for several agents at once.
* `-g`: installs for your user account instead of the current project.
* `--list`: lists the skills without installing them.
* `--copy`: copies the files into each agent's directory instead of linking them.

The CLI records what it installed in `skills-lock.json` in the project. To update later, run `npx skills update` if you installed straight from GitHub, or pull the sparse clone (`git -C guardian-skills pull`) and run the `add` command again.

By default, the CLI sends anonymous usage data and security-audit requests. Set `DO_NOT_TRACK=1` to turn both off.

### By copying the files

You can also install the skills by copying their directories directly from the sparse clone above:

```bash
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

If your agent does not load skills, point its instructions file, such as `AGENTS.md`, at the `SKILL.md` files and ask it to read the relevant one before each task.

## Verifying the installation

After installing, start a new agent session. Ask the agent which skills it has, and confirm that it found them.

## Before you start

Log in to a Guardian instance with `gdn login`. It uses Managed Guardian Service unless you pass `--url` for a self-hosted instance. [Logging in](../docs/gdn/authentication.md) covers both.

The skills follow Guardian 3.8, the latest release. They cite Guardian's documentation and code by their paths in the Guardian repository, such as `docs/guardian/workspace/policies/policy-creation/introduction/customlogicblock.md`. An agent working in a checkout of the repository reads those paths directly. Outside a repository checkout, the skills tell the agent to run `gdn source fetch`, which downloads the documentation, the policy engine code, and the API specification in seconds. The agent then reads those paths under the directory reported by `gdn source path`. Running `gdn setup --source` does the same during setup.
