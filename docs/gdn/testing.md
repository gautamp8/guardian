# Testing gdn

gdn has two test suites. The offline tests need no Guardian instance and run in CI on every change to `gdn/`. The live self-test, `gdn selftest`, runs gdn's commands against a live Guardian instance to verify changes that touch the API.

## Offline tests

The offline tests live in `gdn/tests/`. They drive the real command line through `gdn.cli.main()`, replacing HTTP with a fake so they cover argument parsing, exit codes, login and profile handling, error messages and the local commands without a network. Run the full suite from the repository root:

```bash
uv run --no-project --with pytest pytest gdn/tests
```

The `--no-project` flag stops uv from searching directories above the checkout for a project. Without it, uv can pick up an unrelated `pyproject.toml` higher up and fail before running anything.

Each test file also runs on its own with plain Python when pytest is not installed:

```bash
python3 gdn/tests/test_cli.py
```

The suite runs on Python 3.8 to 3.15. The GitHub workflow `.github/workflows/gdn.yml` needs no secrets and tests every version in that range by running the suite with pytest, running each file directly, installing the package with `uv tool install`, and checking `gdn --version` and `gdn --help`.

One test in `test_fingerprint.py` compares two real exported policy bundles. It is skipped unless `GDN_TEST_VM0048_SEP10_DIR`, `GDN_TEST_VM0048_AUG31_DIR` and `GDN_TEST_VM0048_SEP10_POLICY` point to them.

## Command reference

[Command reference](command-reference.md) is generated from gdn's argument parser. After adding or changing a command, regenerate it:

```bash
python3 gdn/scripts/command_reference.py            # rewrite docs/gdn/command-reference.md
python3 gdn/scripts/command_reference.py --check    # exit 1 if it is out of date
```

`gdn/tests/test_reference.py` runs that check and also fails if any command or argument has no help text, so CI catches a reference that has fallen behind.

## Live self-test

`gdn selftest` runs gdn's commands against a live Guardian instance and reports pass or fail for each one. Each check goes through the real argument parser and inspects the real exit code, so nothing is mocked.

### Read-only pass

By default, `gdn selftest` runs a read-only pass. Because it creates nothing, it is safe on any instance, including one you do not own:

```bash
gdn selftest
```

Example output:

```
gdn selftest → https://guardian.example.org

read
  pass  about                                          1052ms
  pass  whoami                                         1145ms
  pass  profiles                                         20ms
  pass  ping                                          17037ms
  ...
  pass  bad policy id rejected                           25ms
  pass  delete without --yes refused                      8ms
  pass  unknown profile rejected                          7ms

42/42 passed
```

Progress goes to stderr, while stdout prints a JSON summary so scripts can read failures directly:

```bash
gdn selftest | jq '.failures[] | {command, problem}'
```

The command exits with code 1 if any check fails. It runs as the current profile, or as the one named by `--profile`, and checks that profile's session. On a large hosted instance, the read-only pass can take several minutes because some reads page through thousands of schemas.

### Why an empty answer fails

Guardian returns `[]` for a list this account may not read, `{}` for an object that does not exist, and 200 for an import that imported nothing. A test that checked only exit codes would report a broken instance as a working one. Every check that expects content therefore verifies what comes back: at least 20 block types, `id` and `topicId` on a created policy, and `status` equal to `DRY-RUN` after a dry run.

The self-test checks failure paths as carefully as successes, because an agent decides what to do next from those failures:

| Check | Expected |
|---|---|
| `policy show not-an-id` | exit 2 |
| `policy validate /nonexistent.json` | exit 2 |
| `policy delete <id>` without `--yes` | exit 2 |
| `block map <draftPolicyId>` | exit 2, refused before any request |
| `block about nosuchblock` | exit 2, with near-miss suggestions |

### Write pass

Passing `--write` adds a write lifecycle that creates a policy, imports into it, validates it, runs it in dry run, reads the artifacts and deletes the policy. The objects it creates are named `gdn-selftest-<timestamp>` and are deleted even when a check fails. Pass `--keep` to leave them in place and print their ids.

```bash
gdn selftest --write
gdn selftest --write --bundle base.policy --workbook schemas.xlsx
```

Both `--bundle` and `--workbook` are optional. Without them, the write pass generates a minimal four-block policy and takes it through validation and dry run. With them, it also covers schema import and the recording and test commands against a real methodology.

{% hint style="warning" %}
The write pass creates real objects, and creating a policy creates a Hedera topic. Run it against an instance you own, or a tenant where a short-lived draft policy is acceptable. It never touches objects it did not create.
{% endhint %}

Passing `--publish` adds a real publish to Hedera. It is off by default because it spends HBAR and because **a published policy can never be deleted**. The run discontinues the policy it published and reports the id it left behind. On testnet, publishing the minimal policy costs about 1.9 ℏ.

```bash
gdn selftest --write --publish
```

### Reading a failure

When a check fails, the output shows the exit status and error message:

```
  FAIL  savepoint create      707ms   exit 1, expected 0: gdn: Guardian failed
        internally on /policies/<id>/savepoints: Value for DryRunSavepoint.name
        is required, 'undefined' found
```

The message after `Guardian failed internally` comes from Guardian itself. On an instance you run, the logs of `guardian-service` or `policy-service` hold the details:

```bash
docker logs --since 10m guardian-service 2>&1 | grep -iE '"level":(50|60)|error'
```

### Running against several instances

Pass `--profile` to run the self-test against different instances, running the write pass only where you are allowed to create and delete policies:

```bash
gdn --profile default selftest --write --bundle base.policy
gdn --profile mgs selftest
```
