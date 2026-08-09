# Working on gdn

`gdn` wraps Guardian's REST API. Five files: `errors.py` holds the exception
type and the rules for turning a failure into a sentence, `transport.py` holds
HTTP, `client.py` holds the REST surface, `cli.py` holds the command tree,
`selftest.py` holds the live harness. `config.py` holds profiles and
credentials.

Adding an endpoint means one method on `Guardian`, one `cmd_*` function, one
line in `build_parser`, and one check in `selftest.py`.

## Rules

**JSON on stdout, diagnostics on stderr.** The output is parsed by scripts and
by agents. Never print progress or advice to stdout — pagination progress and
selftest results go to stderr for this reason.

**Exit codes carry meaning.** 0 success, 1 the operation failed, 2 the caller
made a mistake or is not authenticated, 3 the instance is unreachable. A caller
must be able to branch without reading the message. Exit 2 promises that
changing the command will help; exit 1 promises it will not.

**Every failure names the next action.** `GuardianError` carries a `hint`, and
`fail()` prints it on a second line. An error without a hint is only acceptable
when the message already contains the action.

**Never report an empty answer as a success.** `require()` exists for this.
Guardian returns `[]` for a list nobody may read and 200 for an import that
imported nothing; passing those through is how a broken step reads as a working
one.

**Never let a stack trace reach the user.** `main()` catches everything.
`GDN_TRACE=1` re-raises for debugging.

**Never print a secret.** Passwords come from a prompt or the environment and
are not stored. Tokens live in `~/.guardian/credentials.json` at mode 0600 and
are never echoed.

**Shared flags use `argparse.SUPPRESS`.** Subparsers inherit `--profile`,
`--url`, `--table` and `--timeout` through `parents=[common]`. Without
`SUPPRESS` the subparser's default overwrites whatever the root parser already
read, and `gdn --timeout 8 policy show x` silently loses the 8.

**Every request has a deadline.** Guardian does not answer at all for some
identifiers. 60 seconds by default, 600 for imports and exports.

**Only GET is retried.** A POST that reached the application and lost its
response would be replayed, and Guardian has no idempotency key to make that
safe.

## Guardian behaviours the code works around

Written up in full in [`docs/gdn/guardian-behaviours.md`](../docs/gdn/guardian-behaviours.md).
In short:

- Identifiers Guardian does not hold produce no response at all, so ids are
  validated client-side and every request has a deadline.
- Block state, virtual users, savepoints, recording and navigation need a
  running policy; `_running()` checks the status before sending.
- `POST /policies/validate` reports `results.isValid`, not `isValid`.
- `PUT /policies/{id}/dry-run` answers 200 while refusing; check `isValid` and
  re-read the status.
- Deletion and publishing are asynchronous; follow the task.
- Uploads are raw `binary/octet-stream`, except `/artifacts/{parentId}` (field
  `artifacts`) and `/policies/{id}/test` (field `tests`), which are multipart.
- Lists are paginated with the total only in `x-total-count`.
- Schemas live in a policy topic, not the account topic.
- `POST /policies` returns the whole catalogue, not the created policy.
- `GET /policies/{id}/documents` needs `type`; `POST .../savepoints` needs
  `name` and `savepointPath`; `POST .../savepoints/delete` takes an array.

## Testing

Run the harness against a live instance. It is the test suite.

```bash
gdn selftest                                    # read-only, any instance
gdn selftest --write --bundle p.policy --workbook s.xlsx
```

A new command is not finished until it has a check in `selftest.py`, and the
check asserts on content rather than only on the exit code. Failure paths get
checks too — an agent branches on them.

Leave no test artefacts on a shared instance. The write pass deletes what it
created in a `finally`, and the run reports the ids it kept when `--keep` is
passed.
