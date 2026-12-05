# Troubleshooting

Every error from gdn has two lines: the first says what went wrong, and the second (after `→`) says what to try next. Start with the second line. The sections below cover installation issues, the most common errors (grouped by exit code) and a few non-error surprises, giving the background those two lines leave out.

Two commands answer most initial questions:

```bash
gdn profiles    # which instance and account commands go to, and whether the session is usable
gdn ping        # whether the instance answers, and which routes this account may use
```

Set `GDN_TRACE=1` to print the Python traceback behind an error. You only need this when reporting a problem in gdn itself.

## Installing

### `gdn: command not found` after installing

The directory where uv or pipx installs commands is not on `PATH`. Run `uv tool update-shell` or `pipx ensurepath`, then open a new terminal.

### `gdn --version` shows an old version after an upgrade

Another copy of `gdn` comes first on `PATH`, often from a checkout's `gdn/bin` directory that was added earlier. Run `which -a gdn` to list all copies on `PATH` in order.

### Installing `gdn` fails because the `gdn` command already exists

An earlier installation of the `guardian-gdn` package provides the same command. Run `uv tool uninstall guardian-gdn` (or `pipx uninstall guardian-gdn`), then install `gdn` again. See [Moving from guardian-gdn](installation.md#moving-from-guardian-gdn).

## Exit 2: change the command or log in

### `no session for profile 'default' at https://...`

No session is stored for this profile. Run `gdn login`. If you expected a different profile to be active, check `gdn profiles` and switch with `gdn use <name>`.

### `the stored session has expired and could not be renewed`

Both the session and its refresh token have expired. Run `gdn login` again. Because gdn does not store your password, it cannot log in for you.

### `not authenticated for /...`

The instance refused the access token, and no refresh token could replace it. If `GUARDIAN_TOKEN` is set, the instance refused that token instead, and gdn deliberately does not fall back to the stored session (see [Logging in](authentication.md#environment-variables)). If `GUARDIAN_TOKEN` is not set, log in again.

### `the username or password was not accepted by this instance`

Check your credentials. On Managed Guardian Service, log in with the account's email address rather than a username.

### `this email addresses 2 accounts on this instance`

The password was accepted, but this email matches multiple accounts on the instance. Pick an account from the list and repeat the login with `--user-id <id>`.

### `no password`

`gdn login` could not prompt for a password because it ran without a terminal, and `GUARDIAN_PASSWORD` was not set. Set `GUARDIAN_PASSWORD`, or run `gdn login` in a terminal.

### `this account is not permitted to call /...`

This account is logged in, but its role does not allow it to call this route. Schema, policy and token commands need a `STANDARD_REGISTRY` account. Run `gdn whoami` to see the account's role.

### `'abc' is not a policy id`

A policy id is 24 hexadecimal characters. gdn checks this before sending the request, because Guardian never answers a request with a malformed id. Run `gdn policy list` to see the policy ids.

### `the tag map needs a running policy, and this one is DRAFT`

Block state, the tag map, virtual users, savepoints and recordings exist only while a policy is running. Start a dry run with `gdn policy dry-run <policyId>`.

### `refusing to touch policy ... without --yes`

Deleting, publishing and discontinuing a policy require `--yes` so you cannot run them by mistake.

### `git is not installed, or not on PATH`

`gdn source fetch` and `gdn source update` run git to fetch Guardian's source code. Install Git from https://git-scm.com/downloads and run the command again. Nothing else in gdn needs git.

### `... already holds a Git checkout`

`gdn source fetch` found an existing copy in the target directory, using a different mode or ref. Run `gdn source update` to bring that copy up to date, pass `--dest` to fetch a second copy elsewhere, or delete the directory.

## Exit 1: the operation failed

### `schemas.xlsx has 3 error(s). The first, in sheet '...', row 5: ...`

Guardian found errors in the workbook, and all of them appear under `errors` in the JSON output. Fix the errors and preview the workbook again before importing.

### `schemas.xlsx previewed without producing a single schema`

This usually means the header block at the top of a sheet is malformed. The header block must include the schema name, description and type above the table of fields. Compare your sheet with one from `gdn schema template`.

### `importing x.policy produced no policy`, or an import hint that lists tools

The policy bundle refers to methodology tools by Hedera message id, and this instance cannot read one of them. Run `gdn policy preview <file>` to list the tools the bundle needs. Then either import and publish each tool on this instance first, or map the reference to a tool this instance already has with `gdn policy import <file> --tool <oldId>=<newId>`.

### `the block's document validator refused the document`

A validator block checked the document against earlier documents, and some conditions failed. gdn lists each failing condition, placing any that matched no source document at the top. Fix those first.

### `this gdn carries no agent skills`

This installation of gdn was built from a checkout without the repository's `skills/` directory. The PyPI package includes the skills, so run `uv tool install gdn` to get them. To keep this build, add the skills with `npx skills add` instead.

### `gdn: kept <skill>` from `gdn skills install`

gdn left the installed copy of that skill untouched because it was edited after gdn installed it, or because something other than gdn put it there. Keep your copy, or pass `--force` to replace it with the bundled version. See [Agent skills](setup.md#agent-skills).

### `git checkout failed: error: Your local changes to the following files would be overwritten by checkout`

`gdn source update` stopped because a file in the fetched copy was edited and the newer commit changes it. The fetched copy is for reading, so discard the local edits with `git -C <path> checkout -- .`, then run `gdn source update` again.

### `Policy does not exist`

Either the policy id belongs to another instance (check with `gdn profiles`), or the route needs a running policy and this policy is still in draft.

### `no such route: /...`

This Guardian version does not have that route. Run `gdn about` to check the version.

### `Guardian failed internally on /...: ...`

Guardian answered with a server error, and the text after the colon is Guardian's own message. Whoever runs the instance can find the details in the `guardian-service` or `policy-service` logs.

### `not found on /...: ...`

The route exists and answered, but the object named in the route does not exist or is not visible to this account.

## Exit 3: the instance did not answer

### `cannot resolve the host in https://...`

The host name is wrong, or DNS does not work from this machine.

### `cannot reach https://...: ...`

The instance is down, or the URL points to the wrong host or port. Check with `gdn ping --url <url>`.

### `the certificate for https://... was not accepted`

The instance uses a certificate this machine does not trust, which is common for a self-hosted test instance. Add its certificate authority to this machine's trust store, or set `SSL_CERT_FILE`. gdn does not offer a way to skip certificate verification.

### `no response from /... within 60s`

Guardian sends no answer at all for some ids it does not have, so a deleted or mistyped id looks like a slow server. Check the id and the active profile first. When the operation really is slow, increase `--timeout`.

If the request was a write, such as a submission or an import, the timeout does not mean it failed. Guardian may have completed it after gdn stopped waiting. Check whether it succeeded before repeating the request, or you may create a duplicate.

## Other surprises

### `gdn login` went to the Managed Guardian Service

When there is no `--url`, no `GUARDIAN_URL` and no URL stored in the profile, `gdn login` logs in to Managed Guardian Service and says so on stderr. To log in to a self-hosted instance, pass `--url`. To make another instance the default for every new profile, set `GUARDIAN_DEFAULT_URL`.

### The server returned an HTML page

A JSON route answered with a web page instead of JSON, which means the request never reached Guardian. Either `--url` points to a web front end rather than the instance, or a proxy answered in its place.

### `the upload was rejected as too large`

A proxy in front of Guardian limits the request size. Split the file, or ask whoever runs the instance to raise the limit.

### A list looks shorter than in the UI

Check the active profile first. Because gdn reads every page of a list, a shorter list usually means you are targeting another instance or another account.

---

For behaviours of Guardian's API that are not errors but still cost time, such as routes that answer 200 while refusing a request, see [Guardian behaviours worth knowing](guardian-behaviours.md).
