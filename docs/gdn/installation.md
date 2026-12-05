# Installing gdn

gdn is a community tool maintained by CarbonMarketsHQ and is not an official Hashgraph package. The `gdn` package on PyPI installs the `gdn` command.

## Requirements

* Python 3.8 or later. gdn uses only the standard library, so there are no extra Python packages to install. The offline tests run on Python 3.8 to 3.15.
* [uv](https://docs.astral.sh/uv/) or [pipx](https://pipx.pypa.io/) to install gdn as a command. Both keep gdn in its own environment, separate from other Python packages, and uv can also download a suitable Python if your machine does not have one.
* An account on a Guardian instance, either the Managed Guardian Service at `https://guardianservice.app` (which gdn uses by default) or a self-hosted Guardian. You do not need an account to install gdn.
* git, needed only if you install from the repository or fetch Guardian's source with `gdn source fetch`.

gdn has been used on macOS and Linux. The `gdn` command that uv and pipx create should also work on Windows, but that has not been tested.

## Install from PyPI

```bash
uv tool install gdn          # or: pipx install gdn
gdn --version
```

If your shell reports `gdn: command not found`, the directory where uv or pipx installs commands is not on `PATH` yet. Run `uv tool update-shell` (or `pipx ensurepath` for pipx) to add it, then open a new terminal.

The package already includes the agent skills, so nothing else is needed to log in and install them in the next two steps:

```bash
gdn login                    # the Managed Guardian Service, by email
gdn skills install           # the skills, for Claude Code in this project
```

Alternatively, `gdn setup` runs these steps in turn and can also fetch Guardian's docs and source for an agent to read. See [Setting up gdn for an agent](setup.md).

## Install the latest from the branch

The PyPI package is the latest release. To run the latest commit instead, install from the repository.

Installing from a clone is much faster than installing directly from the repository URL. The clone below fetches only the latest commit (`--depth 1`) and checks out only the `gdn` and `skills` directories (`--sparse` and `sparse-checkout`), a few megabytes in all. On 4 December 2026 the clone and the install together took 5 seconds:

```bash
git clone --depth 1 --filter=blob:none --sparse --branch feat/guardian-agent-skills https://github.com/gautamp8/guardian.git
git -C guardian sparse-checkout set gdn skills
cd guardian
uv tool install ./gdn          # or: pipx install ./gdn
```

You can also install directly from the repository with either uv or pipx, though both fetch the full history of the Guardian repository to build the package. With an empty uv cache, the uv install took about 9 minutes on 4 December 2026 and left about 2 GB in uv's cache, and the pipx install took about 15 minutes.

```bash
uv tool install "git+https://github.com/gautamp8/guardian@feat/guardian-agent-skills#subdirectory=gdn"
pipx install "git+https://github.com/gautamp8/guardian@feat/guardian-agent-skills#subdirectory=gdn"
```

To install a fixed version, replace the branch name with a commit id.

Either way, the build copies the repository's `skills/` directory into the package, so the installed gdn carries the skills. If you build from a branch without `skills/`, the install still works, and `gdn skills install` reports that this gdn carries no agent skills.

## Run from a checkout

To run gdn directly from a checkout of the repository without installing it, add `gdn/bin` to `PATH`. This is convenient when changing gdn itself, because every edit takes effect immediately. The script in `gdn/bin` finds the package next to it and runs it with the `python3` on your `PATH`:

```bash
export PATH="$(pwd)/gdn/bin:$PATH"
gdn --version
```

Running `python3 -m gdn` from the repository root has the same effect. When run from a checkout, `gdn skills` reads the skills from the checkout's `skills/` directory.

## Check the installation

```bash
gdn --version                                  # gdn 0.3.0
gdn --help                                     # the command groups
gdn skills list                                # the bundled agent skills
gdn ping                                       # the Managed Guardian Service
gdn ping --url https://guardian.example.org    # a self-hosted instance
```

`gdn ping` needs no account. It reports whether the instance responds and which parts of the API require a session. [Logging in](authentication.md) is the next step.

## Upgrade

For a PyPI install:

```bash
uv tool upgrade gdn          # or: pipx upgrade gdn
```

If you installed directly from the repository, uv records the branch it came from, so `uv tool upgrade gdn` fetches the latest commit and reinstalls it. With pipx, run the install command again with `--force`.

If you installed from a clone, run `git pull` and then install again with `--reinstall`. Without `--reinstall`, uv reports the tool as already installed and keeps the old build:

```bash
uv tool install --reinstall ./gdn
```

Upgrading keeps your stored profiles and sessions and does not touch the skills already installed for an agent. Run `gdn skills install` again to update them. It replaces only the skills you have not edited.

### Moving from guardian-gdn

Before version 0.3.0, the package was named `guardian-gdn` and was installed only from the repository. Because it installs the same `gdn` command, uninstall `guardian-gdn` before installing `gdn`:

```bash
uv tool uninstall guardian-gdn     # or: pipx uninstall guardian-gdn
uv tool install gdn
```

Profiles and sessions in `~/.guardian/` carry over.

## Uninstall

```bash
uv tool uninstall gdn     # or: pipx uninstall gdn
```

Uninstalling leaves behind:

* your profiles and sessions in `~/.guardian/` (or in the directory set by `GUARDIAN_CONFIG_DIR`)
* Guardian's source, if you fetched it, in `~/.guardian/source/` or the directory you passed to `gdn source fetch --dest`
* the skills you installed, in `.claude/skills/`, `.agents/skills/` or the directory you passed to `gdn skills install --dest`

To remove your profiles, sessions and the default source copy as well, delete `~/.guardian`:

```bash
rm -r ~/.guardian
```

Deleting the directory removes the stored tokens from this machine only. Neither deleting it nor running `gdn logout` ends a session on the Guardian side. The tokens stop working when they expire.
