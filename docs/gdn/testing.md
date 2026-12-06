# Testing gdn

gdn has two test suites. The offline tests do not need a Guardian instance and run in CI on every change to `gdn/` or `skills/`. The live self-test, `gdn selftest`, runs commands against a Guardian instance to verify changes that touch the API.

## Offline tests

The offline tests live in `gdn/tests/`. They drive the real command line through `gdn.cli.main()` and replace HTTP requests with a fake, covering argument parsing, exit codes, login and profile handling, error messages and the local commands.

Run the full suite from the repository root:

```bash
uv run --no-project --with pytest pytest gdn/tests
```

The `--no-project` flag stops uv from searching directories above the repository for a project. Without it, uv can pick up an unrelated `pyproject.toml` higher up and fail before running anything.

When pytest is not installed, each test file can also run on its own with plain Python:

```bash
python3 gdn/tests/test_cli.py
```

Tests for `gdn skills`, `gdn source` and `gdn setup` run in temporary directories, and `test_source.py` replaces git with a recorder, so the default run makes no network calls. Two tests are skipped unless you enable them, and a third, which reads every skill in the repository's `skills/` directory, is skipped on a branch without that directory:

* One test in `test_source.py` fetches the default sparse copy of `hashgraph/guardian` from GitHub (about 80 MB) into a temporary directory. Set `GDN_TEST_NETWORK=1` to run it.
* One test in `test_fingerprint.py` compares two real exported policy bundles. Point `GDN_TEST_VM0048_SEP10_DIR`, `GDN_TEST_VM0048_AUG31_DIR` and `GDN_TEST_VM0048_SEP10_POLICY` at those bundles to run it.

The suite runs on Python 3.8 to 3.15. In CI, `.github/workflows/gdn.yml` needs no secrets and tests every version in that range. For each version, it runs the suite with pytest, runs each test file directly, installs the package with `uv tool install` and checks `gdn --version` and `gdn --help`.

A second job in the same workflow verifies the built packages. It builds the sdist and the wheel with `uv build`, validates them with `twine check --strict` and confirms that both include every skill in the repository's `skills/` directory (or none on a branch without that directory). The job also checks that every link in the README shown on PyPI is absolute, because relative links break there. It then installs the wheel and runs `gdn skills list`.

## Command reference

The [Command reference](command-reference.md) is generated from gdn's argument parser. After adding or changing a command, regenerate it:

```bash
python3 gdn/scripts/command_reference.py            # rewrite docs/gdn/command-reference.md
python3 gdn/scripts/command_reference.py --check    # exit 1 if it is out of date
```

`gdn/tests/test_reference.py` runs the `--check` verification as part of the offline suite and also fails if any command or argument has no help text, so CI catches both an out-of-date reference and missing help text.

## Live self-test

`gdn selftest` runs gdn's commands against a live Guardian instance and reports pass or fail for each check. Every check goes through the real argument parser and inspects the real exit code, with nothing mocked.

### Read-only pass

By default, `gdn selftest` runs a read-only pass. Because it creates nothing, it is safe to run against any instance, including one you do not own:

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

Progress goes to stderr, a JSON summary goes to stdout so scripts can read failures directly, and the command exits with code 1 if any check fails:

```bash
gdn selftest | jq '.failures[] | {command, problem}'
```

The self-test uses the current profile, or the one named by `--profile`, and checks that profile's session. On a large hosted instance, the read-only pass can take several minutes because some reads page through thousands of schemas.

### What the self-test verifies

Guardian returns `[]` for a list the account cannot read, `{}` for an object that does not exist, and status 200 for an import that imported nothing. A test that checked only exit codes would report a broken instance as a working one. Every check that expects content therefore verifies what comes back, such as at least 20 block types, `id` and `topicId` on a created policy, and `status` equal to `DRY-RUN` after a dry run.

The self-test also checks failure paths as carefully as successes, because an agent decides what to do next from those failures:

| Check | Expected |
|---|---|
| `policy show not-an-id` | exit 2 |
| `policy validate /nonexistent.json` | exit 2 |
| `policy delete <id>` without `--yes` | exit 2 |
| `block map <draftPolicyId>` | exit 2, refused before any request |
| `block about nosuchblock` | exit 2, with near-miss suggestions |

### Write pass

Passing `--write` adds a write pass that creates a policy, imports into it, validates it, runs it in dry run, reads the artifacts and deletes the policy. The objects it creates are named `gdn-selftest-<timestamp>` and are deleted even when a check fails. Local files, such as exports and recordings, are written to a temporary directory that is removed when the run finishes. Pass `--keep` to leave both the created objects and the temporary directory in place, and print the ids and directory path.

```bash
gdn selftest --write
gdn selftest --write --bundle base.policy --workbook schemas.xlsx
```

Both `--bundle` and `--workbook` are optional. Without them, the write pass generates a minimal four-block policy and takes it through validation and dry run. With them, it also covers schema import and the recording and test commands against a real methodology.

{% hint style="warning" %}
The write pass creates real objects, including a Hedera topic for the new policy. Run it against an instance you own, or a tenant where a short-lived draft policy is acceptable. It never touches objects it did not create.
{% endhint %}

Passing `--publish` publishes the policy to Hedera. This step is off by default because it spends HBAR and because **a published policy can never be deleted**. After publishing, the run discontinues the policy and reports the id it left behind. On testnet, publishing the minimal policy costs about 1.9 ℏ.

```bash
gdn selftest --write --publish
```

### Reading a failure

When a check fails, the output shows the exit code and error message:

```
  FAIL  savepoint create      707ms   exit 1, expected 0: gdn: Guardian failed
        internally on /policies/<id>/savepoints: Value for DryRunSavepoint.name
        is required, 'undefined' found
```

The message after `Guardian failed internally` comes directly from Guardian. If you run the instance yourself, check the `guardian-service` or `policy-service` logs for details:

```bash
docker logs --since 10m guardian-service 2>&1 | grep -iE '"level":(50|60)|error'
```

### Running against several instances

Pass `--profile` to test different instances, and use the write pass only where you are allowed to create and delete policies:

```bash
gdn --profile default selftest --write --bundle base.policy
gdn --profile mgs selftest
```

## Releases

The package version is set in one place, `gdn/__init__.py`. When you push a `gdn-v<version>` tag matching that version, `.github/workflows/gdn-release.yml` repeats the packaging checks from `.github/workflows/gdn.yml` and publishes the package to PyPI with Trusted Publishing.
