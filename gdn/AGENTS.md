# Working on gdn

`gdn` wraps Guardian's REST API. Three files: `config.py` holds profiles and
credentials, `client.py` holds the REST surface, `cli.py` holds the command
tree. Adding an endpoint means one method on `Guardian` and one `cmd_*`
function wired into `build_parser`.

## Rules

**JSON on stdout, diagnostics on stderr.** The output is parsed by scripts and
by agents. Never print progress or advice to stdout.

**Exit codes carry meaning.** 0 success, 1 the server refused, 2 the caller made
a mistake or is not authenticated. A caller must be able to branch without
reading the message.

**Never print a secret.** Passwords are read from a prompt or the environment
and are not stored. Tokens live in `~/.guardian/credentials.json` at mode 0600
and are never echoed.

**Shared flags use `argparse.SUPPRESS`.** Subparsers inherit `--profile`,
`--url`, `--table` and `--timeout` through a `parents=[common]` list. Without
`SUPPRESS` the subparser's default overwrites whatever the root parser already
read, and `gdn --timeout 8 policy show x` silently loses the 8.

**Every request has a deadline.** Guardian does not answer at all for some
malformed identifiers. The default is 60 seconds; raise it per call with
`--timeout`.

## Guardian behaviours the code works around

**File uploads use `binary/octet-stream`.** The gateway registers a raw body
parser for that exact string and the handlers take `@Body() ArrayBuffer`.
`application/octet-stream` gives 415 and multipart gives 422 `File in body is
empty`.

**Schemas live in policy topics.** The registry account topic from
`/profiles/{username}` is not a schema container. `schema import` requires
`--policy` or `--topic` rather than defaulting to the account topic, because
defaulting produced an empty list on read and an unusable schema on write.

**Schema import can return 500 after succeeding.** The route sometimes answers
`FileNotFound` once the schema has been created. `schema import` reads the
topic back and reports what actually appeared, demoting the server error to a
`warning` field.

**Dry run does not report refusing to start.** `PUT /policies/{id}/dry-run`
returns success on an invalid policy while leaving it in draft.

## Testing

Read-only commands can run against any instance. For the write path, import a
policy bundle as an isolated copy, exercise the lifecycle against it, and
delete it:

```bash
gdn policy import bundle.policy
gdn policy dry-run <newId> && gdn user create <newId>
gdn policy draft <newId> && gdn policy delete <newId> --yes
```

Leave no test artefacts on a shared instance.
