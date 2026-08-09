# Testing gdn against an instance

`gdn selftest` runs the command surface against a live Guardian and reports
pass or fail per command. Each check goes through the real argument parser and
takes the real exit code, so the parser wiring is under test alongside the
requests. Nothing is mocked.

## Read-only

Safe on any instance, including one you do not own. It creates nothing.

```bash
gdn selftest
```

```
gdn selftest → https://guardian.example.org

read
  pass  about                                           184ms
  pass  whoami                                          231ms
  pass  ping                                          13152ms
  ...
  pass  bad policy id rejected                           21ms
  pass  delete without --yes refused                      8ms

40/40 passed
```

Progress goes to stderr. stdout carries the machine-readable summary, so a
pipeline can read the failures directly:

```bash
gdn selftest | jq '.failures[] | {command, problem}'
```

The exit code is 1 if any check failed.

## The rule the harness exists to enforce

An empty answer is not a pass. Guardian returns `[]` for a list nobody may
read, `{}` for an object that does not exist, and 200 for an import that
imported nothing. A harness that checks only exit codes reports a broken
instance as a working one, so every check that expects content asserts on the
content — `at_least(20)` block types, `has("id", "topicId")` on a created
policy, `equals("status", "DRY-RUN")` after a dry run.

Failure paths are checked as deliberately as successes, because an agent
branches on them:

| Check | Expected |
|---|---|
| `policy show not-an-id` | exit 2 |
| `policy validate /nonexistent.json` | exit 2 |
| `policy delete <id>` without `--yes` | exit 2 |
| `block map <draftPolicyId>` | exit 2, refused before any request |
| `block about nosuchblock` | exit 2, with near-miss suggestions |

## Write lifecycle

`--write` adds a create → import → validate → dry run → artifacts → delete
lifecycle. It creates objects named `gdn-selftest-<timestamp>` and deletes them
again, including after a failure. `--keep` leaves them and prints their ids.

```bash
gdn selftest --write --bundle base.policy --workbook schemas.xlsx
```

`--bundle` and `--workbook` are optional. Without them the write pass still
generates a minimal four-block policy, validates it, updates the policy with
it, and takes it through dry run — so the lifecycle is covered either way. With
them it also covers the schema import path and the recording and test
lifecycle against a real methodology.

`--publish` adds a real publish to Hedera. It is opt-in because it spends HBAR
and because **a published policy can never be deleted** — the run discontinues
it and reports the id it left behind.

```bash
gdn selftest --write --publish        # testnet: ~1.9 ℏ for the minimal policy
```

```
write
  pass  policy create                                 20773ms
  pass  dry-run refused on empty policy                 735ms
  pass  schema import                                 17728ms
  pass  policy import (bundle)                        32961ms
  pass  policy dry-run                                40807ms
  pass  user create                                     796ms
  pass  savepoint create                                961ms
  pass  record stop                                    2071ms
  pass  test add                                        793ms
  pass  policy delete 6a771469                         5535ms

72/72 passed
```

{% hint style="warning" %}
The write pass creates real objects. Creating a policy creates a Hedera topic.
Run it against an instance you own, or against a tenant where a short-lived
draft policy is acceptable. It never touches anything it did not create.
{% endhint %}

## Against several instances

```bash
gdn --profile default selftest --write --bundle base.policy
gdn --profile hosted selftest
```

Hosted instances are slower — roughly 3× on the same checks — mostly in the
paginated reads. That is the network, not the client.

## What a failure looks like

```
  FAIL  savepoint create      707ms   exit 1, expected 0: gdn: Guardian failed
        internally on /policies/<id>/savepoints: Value for DryRunSavepoint.name
        is required, 'undefined' found
```

The message is Guardian's own. When a check fails server-side, the instance log
for `guardian-service` or `policy-service` will carry the stack:

```bash
docker logs --since 10m guardian-service 2>&1 | grep -iE '"level":(50|60)|error'
```
