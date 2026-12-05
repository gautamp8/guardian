# Working on gdn

`gdn` wraps Guardian's REST API. It depends only on the Python standard library, with Python 3.8 as the oldest supported version. Its modules are:

- `errors.py`: the exception type and rules for turning failures into readable sentences.
- `transport.py`: HTTP handling.
- `client.py`: the REST API client.
- `cli.py`: the command tree.
- `selftest.py`: the live test harness.
- `config.py`: profiles and credentials.
- `samples.py` and `fingerprint.py`: the modules backing two commands that work offline.
- `skills.py`: `gdn skills`, which installs the agent skills bundled from the repository's `skills/` directory.
- `source.py`: `gdn source`, which fetches Guardian's docs and source with git.
- `hatch_build.py`: build hooks only. They bundle the skills into the wheel and rewrite the README's links for PyPI.

The version is set once, in `__init__.py`. Update it there before tagging a release (`gdn-v<version>`), and `.github/workflows/gdn-release.yml` publishes the release to PyPI.

To add an endpoint, include:

- one method on `Guardian`
- one `cmd_*` function
- one line in `build_parser`, with help text for every argument
- one check in `selftest.py`
- an updated command reference, regenerated with `python3 gdn/scripts/command_reference.py`

## Rules

### JSON on stdout, diagnostics on stderr

Scripts and agents parse stdout as JSON, so never print progress or advice to stdout. Send pagination progress and selftest results to stderr instead.

### Exit codes carry meaning

A caller must be able to branch on the exit code alone, without reading the message:

- 0: success
- 1: the operation failed
- 2: the caller made a mistake or is not authenticated
- 3: the Guardian instance is unreachable

Exit 2 signals that changing the command will help. Exit 1 signals that it will not.

### Every failure names the next action

`GuardianError` carries a `hint`, which `fail()` prints on a second line. Omit the hint only when the error message already states the next action.

### Never report an empty answer as a success

Guardian returns `[]` for a list that no one is allowed to read, and returns 200 for an import that imported nothing. Passing those responses through makes a failed step look like a success. Use `require()` to guard against this.

### Never let a stack trace reach the user

`main()` catches all exceptions so stack traces never reach the user. When debugging, set `GDN_TRACE=1` to re-raise exceptions instead.

### Never print a secret

Passwords come from a prompt or the environment and are never stored. Tokens are stored in `~/.guardian/credentials.json` with mode 0600 and are never echoed.

### Shared flags use `argparse.SUPPRESS`

Subparsers inherit `--profile`, `--url`, `--table` and `--timeout` through `parents=[common]`. Without `SUPPRESS`, a subparser's default overwrites the value already parsed by the root parser, so `gdn --timeout 8 policy show x` silently drops the 8.

### Every request has a deadline

Guardian never responds for some identifiers, so every request must have a deadline. The default is 60 seconds, and imports and exports use 600 seconds.

### Only GET is retried

Do not retry requests other than GET. If a POST reaches the application and its response is lost, retrying would replay the request, and Guardian has no idempotency key to make that safe.

## Guardian behaviours the code works around

See [`docs/gdn/guardian-behaviours.md`](../docs/gdn/guardian-behaviours.md) for the full write-up. In summary:

- Guardian never responds for identifiers it does not have, so `gdn` validates ids client-side and sets a deadline on every request.
- Block state, virtual users, savepoints, recording and navigation require a running policy, so `_running()` checks the policy status before sending a request.
- `POST /policies/validate` reports `results.isValid` rather than `isValid`.
- `PUT /policies/{id}/dry-run` returns 200 even when it refuses the request. Check `isValid` and re-read the status.
- Deletion and publishing run asynchronously. Follow the task to completion.
- Uploads send raw `binary/octet-stream`, except `/artifacts/{parentId}` (field `artifacts`) and `/policies/{id}/test` (field `tests`), which use multipart.
- List responses are paginated, and the total appears only in `x-total-count`.
- Schemas are stored in a policy topic instead of the account topic.
- `POST /policies` returns the whole catalogue rather than the created policy.
- `GET /policies/{id}/documents` requires `type`.
- `POST .../savepoints` requires `name` and `savepointPath`.
- `POST .../savepoints/delete` takes an array.
- `POST /schemas/import/xlsx/preview` returns 200 with an `errors` array. `gdn schema preview` exits 1 when any entry is an error.

## Testing

`gdn` has two test suites: an offline suite and a live test harness. A change usually needs coverage in both.

The offline tests in `tests/` run `cli.main()` with HTTP replaced by a fake opener. They cover parsing, exit codes, login and profiles, error messages and the local commands. CI runs them on Python 3.8 to 3.15:

```bash
uv run --no-project --with pytest pytest gdn/tests    # from the repository root
python3 gdn/tests/test_cli.py                          # or one file, without pytest
```

`tests/test_reference.py` fails if `docs/gdn/command-reference.md` is out of date or if any argument lacks help text.

The live test harness (`gdn selftest`) runs the commands against a real Guardian instance:

```bash
gdn selftest                                    # read-only, any instance
gdn selftest --write --bundle p.policy --workbook s.xlsx
```

The local commands (`skills`, `source`, `setup` and the offline commands) do not need a Guardian instance and are covered by the offline tests instead. `tests/test_source.py` replaces git with a recorder. Set `GDN_TEST_NETWORK=1` to also run one real sparse fetch from GitHub.

A new command that calls Guardian is not finished until `selftest.py` has a check for it that verifies the content, not only the exit code. Add checks for failure paths too, because an agent branches on them.

Leave no test artefacts behind on a shared instance. The `--write` pass deletes what it created in a `finally` block. When `--keep` is passed, the run reports the ids it kept.