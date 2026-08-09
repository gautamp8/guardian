# Authentication

## Where credentials live

```
~/.guardian/config.json       profiles and the current selection
~/.guardian/credentials.json  access and refresh tokens, mode 0600
```

The password is never written to disk. `gdn logout` discards the tokens for a
profile.

Two tokens are held. The access token is short-lived and carries every request.
The refresh token is long-lived; when a request comes back 401, the access
token is renewed from it and the request repeated once. A long procedure
therefore does not fail partway through because a session aged out.

## Self-hosted instances

A self-hosted Guardian authenticates a username and password against
`/accounts/login`.

```bash
gdn login --url https://guardian.example.org --username sr --password -
```

## Managed Guardian Service and other hosted instances

A hosted instance authenticates an **email**, not a username, against
`/accounts/loginByEmail`. `gdn` picks the route from the credential: a username
containing `@` goes to the email route, and a username-shaped credential that
is rejected falls back to it.

One email can address several accounts, across tenants. The server will not
choose, so neither does `gdn`:

```bash
$ gdn --profile hosted login --url https://guardian.example.org \
      --username you@example.com --password -
gdn: this email addresses 2 accounts on this instance
  → choose one with --user-id:
      65f1a2b3c4d5e6f708192a3b  TENANT_ADMIN       Example Admin
      65f1a2b3c4d5e6f708192a4c  STANDARD_REGISTRY  Example Registry  [example-tenant]
```

Pick one and repeat:

```bash
gdn --profile hosted login --url https://guardian.example.org \
    --username you@example.com --password - \
    --user-id 65f1a2b3c4d5e6f708192a4c
```

When the email addresses exactly one account, it is selected automatically and
`--user-id` is unnecessary.

{% hint style="warning" %}
The account name a hosted login resolves to is not the email — it is a display
name such as `Verra User`, and `/profiles/{username}` is addressed by that
name. `gdn` stores the resolved name, not the email, so `gdn whoami` works
afterwards.
{% endhint %}

## Several instances at once

Profiles are named, like `az` or `gcloud`. Logging in makes that profile
current, so switch back explicitly rather than assuming:

```bash
gdn --profile staging login --url https://staging.example.org --username sr
gdn profiles                 # which are configured, and which is current
gdn use default              # switch back
gdn --profile staging policy list   # or address one for a single call
```

Forgetting this is the most common way to get a confusing failure: identifiers
from one instance produce `Policy does not exist` on another.

## Agents and CI

Environment values override the stored profile, so nothing needs to be written
to disk:

```bash
export GUARDIAN_URL=https://guardian.example.org
export GUARDIAN_USERNAME=sr
export GUARDIAN_TOKEN=...
gdn policy list
```

| Variable | Effect |
|---|---|
| `GUARDIAN_URL` | instance URL |
| `GUARDIAN_USERNAME` | account name |
| `GUARDIAN_TOKEN` | access token; used as-is |
| `GUARDIAN_REFRESH_TOKEN` | refresh token |
| `GUARDIAN_PASSWORD` | read by `gdn login --password -` |
| `GUARDIAN_PROFILE` | which profile to use |
| `GUARDIAN_CONFIG_DIR` | where to keep config and credentials |

{% hint style="info" %}
`GUARDIAN_TOKEN` is treated as an identity, not a hint. When it is set, the
stored refresh token is **not** used as a fallback — a rejected token fails
rather than quietly re-running the command as whoever logged in last. Set
`GUARDIAN_REFRESH_TOKEN` too if the run is long enough to need renewal.
{% endhint %}

## Roles

Most schema, policy and token operations need `STANDARD_REGISTRY`. A 403 is
reported as such, with the role named:

```
gdn: this account is not permitted to call /trust-chains: Forbidden resource
  → check the role with `gdn whoami`. Schema, policy and token operations need
    STANDARD_REGISTRY
```

## Checking a URL before trusting it

`gdn ping` works with or without a session and separates "the instance is
unreachable" from "this account cannot do that".

```bash
gdn ping --url https://guardian.example.org
```

A URL pasted from a browser or from Swagger often carries `/api/v1`; that
suffix is stripped rather than doubled. A bare host gets `https://`. An HTML
body from a JSON route is reported as such, because it means the request never
reached Guardian.
