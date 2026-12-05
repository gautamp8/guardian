# Setting up gdn for an agent

A coding agent that works on a Guardian policy needs three things besides gdn itself: a session on a Guardian instance, the agent skills that teach it the workflow, and, for some tasks, Guardian's documentation and source to read. gdn has a separate command for each step, and `gdn setup` runs all three in turn.

## Guided setup

```bash
gdn setup
```

In a terminal, `gdn setup` runs these steps, asking before each one:

1. **Log in:** keeps the current profile's working session if one exists, or runs `gdn login` otherwise. `gdn login` connects to the Managed Guardian Service unless you pass `--url` (see [Logging in](authentication.md)).
2. **Install the agent skills:** installs the skills for the agent you name (`claude-code` by default, or `codex`, `agents` or `none`).
3. **Fetch Guardian's docs and source:** fetches them if you answer `y` (the default is no).

`gdn setup` prints one JSON object with the outcome of each step under `login`, `skills` and `source`. The questions go to stderr, so the JSON on stdout stays parseable.

Every question has a flag, so an agent or a script can run the same steps without a terminal:

```bash
gdn setup --agent claude-code --no-source --yes
gdn setup --username you@example.com --agent codex --source --yes     # GUARDIAN_PASSWORD set
gdn setup --skip-login --agent agents --global --yes
```

Without a terminal, or with `--yes`, `gdn setup` asks nothing:

* It logs in only when it has both an account (from `--username`, `GUARDIAN_USERNAME` or the profile's stored account) and a password (from `GUARDIAN_PASSWORD` or `--password`). Otherwise it skips login and says to run `gdn login`.
* It installs the skills for the agent passed to `--agent`, or for `claude-code` if you omit `--agent`.
* It fetches Guardian's docs and source only if you pass `--source`.

The `--global` flag works as in `gdn skills install`, and `--full` and `--ref` work as in `gdn source fetch` below. If login fails, `gdn setup` stops and exits with the login's error and exit code.

## Agent skills

The agent skills are bundled inside the gdn package. List the available skills, then install them where your agent reads skills:

```bash
gdn skills list
gdn skills install                       # Claude Code, this project: ./.claude/skills/
gdn skills install --global              # Claude Code, every project: ~/.claude/skills/
gdn skills install --agent codex         # Codex, this project: ./.agents/skills/
gdn skills install --agent agents        # the cross-agent directory: ./.agents/skills/
gdn skills install --dest path/to/skills # any other agent's directory
```

Codex reads skills from `.agents/skills` (in the directory it starts in and in each parent directory up to the repository root) and from `~/.agents/skills`. Because of that, `--agent codex` and `--agent agents` install to the same location. For an agent not listed, pass its skills directory with `--dest`.

`gdn skills install` prints each skill's path and status:

```json
{
  "agent": "claude-code",
  "scope": "project",
  "dest": "/home/you/project/.claude/skills",
  "skills": [
    {"name": "gdn", "path": "/home/you/project/.claude/skills/gdn", "status": "installed"}
  ]
}
```

| Status | Meaning |
|---|---|
| `installed` | The skill was not present before and has now been installed. |
| `unchanged` | The installed copy already matches the bundled version. |
| `updated` | The installed copy came from an earlier version of gdn and had not been edited, so it was replaced. |
| `kept` | The installed copy was edited after gdn installed it, or was placed there by something other than gdn, so it was left untouched. |
| `replaced` | The installed copy was edited after gdn installed it, or was placed there by something other than gdn, and `--force` replaced it with the bundled version. |

To tell an untouched copy from an edited one, `gdn skills install` records a checksum of every file it writes in `.gdn-skill.json` inside each skill's directory. If any skill is `kept`, the command exits with status 1 and names it. Pass `--force` to replace it with the bundled version. After upgrading gdn, run `gdn skills install` again to pick up newer skills.

The skills are also in the repository's `skills/` directory, where `npx skills add` finds them. If gdn is built from a branch without that directory, it carries no skills, and `gdn skills list` and `gdn skills install` exit with status 1 and say so.

## Guardian's docs and source

gdn needs nothing from the Guardian repository to run, but an agent writing a policy sometimes needs to read parts of it: the policy workflow block reference, the schema types, the methodology digitization handbook, the policy engine code behind each block, and the REST API specification. `gdn source fetch` puts a copy of those files on disk, `gdn source path` prints where they are stored, and `gdn source update` moves the copy to the latest commit:

```bash
gdn source fetch                 # docs, policy engine, interfaces, API spec
gdn source path                  # {"path": "/home/you/.guardian/source", "fetched": true, ...}
gdn source update                # move the copy to the latest commit of its branch
```

`gdn source fetch` uses git, so git must be installed. By default it fetches the `main` branch of the upstream repository, `hashgraph/guardian`. Because Guardian publishes its releases from `main`, that copy matches the latest release. Pass `--ref develop` for work not yet released, or `--ref <tag>` for a specific release. The copy is stored in `~/.guardian/source` unless you pass `--dest`, and `gdn source path` and `gdn source update` remember that location.

By default the fetch is shallow (only the latest commit) and sparse (only these parts of the tree):

| Path | What it holds |
|---|---|
| top-level files | `README.md`, `swagger.yaml` (the REST API specification) and the other files at the top of the repository |
| `docs/`, except `docs/.gitbook/assets/` | the documentation, without its 733 MB store of images |
| `interfaces/src/` | shared types and enums: block types, schema field types, statuses |
| `common/src/` | entities, and the schema, document and Hedera helpers |
| `policy-service/src/policy-engine/` | each workflow block's implementation |
| `guardian-service/src/policy-engine/` | policy import, export and dry run |
| `api-gateway/src/` | the REST API's routes and request types |
| `Methodology Library/` | the published policies, schemas, tools and their READMEs, without images, PDFs and spreadsheets |

Pass `--full` to fetch the whole tree instead, still keeping only the latest commit. On 5 December 2026, fetching `main` gave these measurements:

| Mode | Time | Files | On disk |
|---|---|---|---|
| default (sparse) | 9 and 15 seconds, in two runs | 1,994 | 77 MB, of which 26 MB is git's own data |
| `--full` | 7 minutes 19 seconds | 11,769 | 1.8 GB, of which 754 MB is git's own data |

`gdn source update` fetches and checks out the latest commit of the recorded branch or tag, or of `--ref` if given. The copy is meant to be read, not edited. If an update would overwrite a local edit, git refuses, names the file, and stops the update.

If git is not installed, `gdn source fetch` exits with status 2 and says so. If GitHub cannot be reached, it exits with status 3. A fetch that fails partway leaves nothing behind.
