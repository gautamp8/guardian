# Working on gdn

`gdn` wraps Guardian's REST API. The standard library is the only dependency, and Python 3.8 is the oldest version supported. Its modules are:

- `errors.py`: the exception type and the rules for turning a failure into a sentence.
- `transport.py`: HTTP handling.
- `client.py`: the REST API surface.
- `cli.py`: the command tree.
- `selftest.py`: the live test harness.
- `config.py`: profiles and credentials.
- `samples.py` and `fingerprint.py`: the modules backing two commands that work offline.
- `skills.py`: `gdn skills`, which installs the agent skills bundled from the repository's `skills/` directory.
- `source.py`: `gdn source`, which fetches Guardian's docs and source with git.
- `hatch_build.py`: build hooks only. They bundle the skills into the wheel and rewrite the README's links for PyPI.

The version is set once, in `__init__.py`. Bump it there before tagging a release (`gdn-v<version>`), and `.github/workflows/gdn-release.yml` publishes it to PyPI.

To add an endpoint, include:

- one method on `Guardian`
- one `cmd_*` function
- one line in `build_parser` with help text for every argument
- one check in `selftest.py`
- a regenerated command reference (`python3 gdn/scripts/command_reference.py`)

## Rules

### JSON on stdout, diagnostics on stderr

Scripts and agents parse stdout as JSON. Never print progress or advice to stdout. Send pagination progress and selftest results to stderr for this reason.

### Exit codes carry meaning

A caller must be able to branch on the exit code without reading the message:

- 0: success
- 1: the operation failed
- 2: the caller made a mistake or is not authenticated
- 3: the instance is unreachable

Exit 2 promises that changing the command will help. Exit 1 promises it will not.

### Every failure names the next action

`GuardianError` carries a `hint`, and `fail()` prints it on a second line. An error without a hint is only acceptable when the message already contains the action.

### Never report an empty answer as a success

Guardian returns `[]` for a list nobody may read and 200 for an import that imported nothing. Passing those responses through makes a broken step look like a working one. Use `require()` to guard against this.

### Never let a stack trace reach the user

`main()` catches all exceptions so stack traces never reach the user. Set `GDN_TRACE=1` when debugging to re-raise them instead.

### Never print a secret

Passwords come from a prompt or the environment and are not stored. Tokens live in `~/.guardian/credentials.json` at mode 0600 and are never echoed.

### Shared flags use `argparse.SUPPRESS`

Subparsers inherit `--profile`, `--url`, `--table` and `--timeout` through `parents=[common]`. Without `SUPPRESS`, the subparser's default overwrites whatever the root parser already read, so `gdn --timeout 8 policy show x` silently loses the 8.

### Every request has a deadline

Guardian does not answer at all for some identifiers, so every request needs a deadline. The default is 60 seconds, and imports and exports use 600 seconds.

### Only GET is retried

Do not retry requests other than GET. If a POST reached the application and its response was lost, retrying would replay it, and Guardian has no idempotency key to make that safe.

## Guardian behaviours the code works around

The full write-up is in [`docs/gdn/guardian-behaviours.md`](../docs/gdn/guardian-behaviours.md). In summary:

- Identifiers that Guardian does not have produce no response at all, so `gdn` validates ids client-side and gives every request a deadline.
- Block state, virtual users, savepoints, recording and navigation require a running policy. `_running()` checks the policy status before sending a request.
- `POST /policies/validate` reports `results.isValid`, not `isValid`.
- `PUT /policies/{id}/dry-run` returns 200 even when it refuses the request. Check `isValid` and re-read the status.
- Deletion and publishing are asynchronous. Follow the task.
- Uploads send raw `binary/octet-stream`, except `/artifacts/{parentId}` (field `artifacts`) and `/policies/{id}/test` (field `tests`), which use multipart.
- Lists are paginated, and the total appears only in `x-total-count`.
- Schemas live in a policy topic, not the account topic.
- `POST /policies` returns the whole catalogue, not the created policy.
- `GET /policies/{id}/documents` requires `type`.
- `POST .../savepoints` requires `name` and `savepointPath`.
- `POST .../savepoints/delete` takes an array.
- `POST /schemas/import/xlsx/preview` returns 200 with an `errors` array. `gdn schema preview` exits 1 when any entry is an error.

## Testing

There are two test suites, and a change usually needs both.

The offline tests in `tests/` drive `cli.main()` with HTTP replaced by a fake opener. They cover parsing, exit codes, login and profiles, error messages and the local commands. CI runs them on Python 3.8 to 3.15:

```bash
uv run --no-project --with pytest pytest gdn/tests    # from the repository root
python3 gdn/tests/test_cli.py                          # or one file, without pytest
```

`tests/test_reference.py` fails if `docs/gdn/command-reference.md` is out of date or if an argument has no help text.

The live test harness runs the commands against a real Guardian instance:

```bash
gdn selftest                                    # read-only, any instance
gdn selftest --write --bundle p.policy --workbook s.xlsx
```

The local commands (`skills`, `source`, `setup` and the offline ones) need no instance and are covered by the offline tests instead. `tests/test_source.py` replaces git with a recorder; set `GDN_TEST_NETWORK=1` to also run one real sparse fetch from GitHub.

A new command that calls Guardian is not finished until it has a check in `selftest.py` that asserts on content rather than only on the exit code. Add checks for failure paths too, because an agent branches on them.

Leave no test artefacts on a shared instance. The write pass deletes what it created in a `finally` block. When `--keep` is passed, the run reports the ids it kept.