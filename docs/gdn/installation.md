# Installing gdn

The `guardian-gdn` package installs the `gdn` command. You can install it with uv, with pipx, or from a local clone.

## Requirements

* Python 3.8 or later. gdn uses only the standard library, so there are no extra Python packages to install. The offline tests run on Python 3.8 to 3.15.
* [uv](https://docs.astral.sh/uv/) or [pipx](https://pipx.pypa.io/) to install gdn as a command. Both keep gdn in its own environment, separate from other Python packages, and uv can also download a suitable Python if your machine does not have one.
* git, because the package is installed from the Guardian repository.
* A Guardian instance to connect to, and an account on it. Neither is needed to install gdn.

gdn has been used on macOS and Linux. The `gdn` command that uv and pipx create should also work on Windows, but that has not been tested.

## Install with uv

```bash
uv tool install "git+https://github.com/gautamp8/guardian@feat/gdn-cli#subdirectory=gdn"
gdn --version
```

uv fetches the full history of the Guardian repository to build the package. With an empty uv cache, this took about 9 minutes on 4 December 2026 and left about 2 GB in uv's cache. [Installing from a clone](#install-from-a-clone) fetches only the `gdn` directory and takes seconds.

If your shell reports `gdn: command not found`, the directory where uv installs commands is not on `PATH` yet. Run `uv tool update-shell` to add it, then open a new terminal.

To install a fixed version instead of the latest commit on `feat/gdn-cli`, replace the branch name with a commit id:

```bash
uv tool install "git+https://github.com/gautamp8/guardian@<commit>#subdirectory=gdn"
```

## Install with pipx

```bash
pipx install "git+https://github.com/gautamp8/guardian@feat/gdn-cli#subdirectory=gdn"
gdn --version
```

pipx installs through pip, which clones the full history of the Guardian repository before building gdn. In testing on 4 December 2026 this took about 15 minutes. [Installing from a clone](#install-from-a-clone) is much faster, and `pipx install ./gdn` works there too.

If pipx's command directory is not on `PATH`, run `pipx ensurepath` to add it.

## Install from a clone

Clone the `feat/gdn-cli` branch and install from its `gdn` directory. The clone below fetches only the latest commit (`--depth 1`) and checks out only the `gdn` directory (`--sparse` and `sparse-checkout`), a few megabytes in all. On 4 December 2026 the clone and the install together took 5 seconds:

```bash
git clone --depth 1 --filter=blob:none --sparse --branch feat/gdn-cli https://github.com/gautamp8/guardian.git
git -C guardian sparse-checkout set gdn
cd guardian
uv tool install ./gdn          # or: pipx install ./gdn
```

In an existing checkout of the repository, run `uv tool install ./gdn` from its root.

To run gdn directly from the checkout without installing it, add `gdn/bin` to `PATH`. The script in `gdn/bin` finds the package next to it and runs it with the `python3` on your `PATH`:

```bash
export PATH="$(pwd)/gdn/bin:$PATH"
gdn --version
```

This is convenient when changing gdn itself, because every edit takes effect immediately. Running `python3 -m gdn` from the repository root has the same effect.

## Check the installation

```bash
gdn --version            # gdn 0.2.0
gdn --help               # the command groups
gdn ping --url https://guardian.example.org
```

`gdn ping` needs no account. It reports whether the instance responds and which parts of the API require a session. [Logging in](authentication.md) is the next step.

## Upgrade

With uv:

```bash
uv tool upgrade guardian-gdn
```

uv records the branch the tool came from, so this fetches the latest commit on `feat/gdn-cli` and reinstalls it.

With pipx, run the install command again with `--force`:

```bash
pipx install --force "git+https://github.com/gautamp8/guardian@feat/gdn-cli#subdirectory=gdn"
```

With a local clone, run `git pull`. If you installed the package from the clone rather than running `gdn/bin` directly, install again with `--reinstall`, because uv otherwise reports the tool as already installed and keeps the old build:

```bash
uv tool install --reinstall ./gdn
```

Stored profiles and sessions are kept across upgrades.

## Uninstall

```bash
uv tool uninstall guardian-gdn     # or: pipx uninstall guardian-gdn
```

Uninstalling leaves your profiles and sessions in `~/.guardian/` (or in the directory set by `GUARDIAN_CONFIG_DIR`). To remove them as well, delete that directory:

```bash
rm -r ~/.guardian
```

Deleting the directory removes the stored tokens from this machine only. Neither deleting it nor running `gdn logout` ends a session on the Guardian side. The tokens stop working when they expire.
