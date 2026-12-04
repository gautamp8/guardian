# Logging in

gdn logs in once per instance and saves the session in a named **profile**. A profile stores the instance URL and the account name. Its session tokens are stored alongside it, so later commands need neither the URL nor the password.

Before logging in, you can check that the URL is right using `gdn ping`, which needs no account:

```bash
gdn ping --url https://guardian.example.org
```

It reports each probed route as `200` (open), `401` (needs a session) or `403` (needs a different role). A connection failure exits with code 3, which means the URL or the network is wrong rather than the account. Guardian 3.7 and 3.8 serve their version number only to a logged-in account, so `version` reads `unknown` until you log in.

gdn adjusts the URL you pass to it. A bare host gets `https://`, and a trailing `/api/v1` copied from Swagger or the browser is removed rather than doubled.

## Self-hosted Guardian

To log in to a self-hosted Guardian instance, use a **username** and password with the URL you open in the browser:

```bash
gdn login --url https://guardian.example.org --username <username>
```

gdn prompts for the password, exchanges it for a session through `/accounts/login` and `/accounts/access-token`, and prints the account details:

```json
{
  "profile": "default",
  "url": "https://guardian.example.org",
  "username": "<username>",
  "authenticated": true,
  "renewable": true,
  "credentials": "/home/you/.guardian/credentials.json",
  "role": "STANDARD_REGISTRY",
  "did": "did:hedera:testnet:...",
  "topicId": "0.0.1234567",
  "confirmed": true
}
```

`renewable: true` means a refresh token was stored, so the session renews itself (see [Sessions, expiry and renewal](#sessions-expiry-and-renewal)). You can run `gdn whoami` at any time to print the same account details.

## Managed Guardian Service

On Managed Guardian Service (MGS) at `https://guardianservice.app`, you log in with the **email address** of your MGS account instead of a username. Pass the email address to `--username`. When gdn sees the `@`, it uses the email login route `/accounts/loginByEmail`:

```bash
gdn --profile mgs login --url https://guardianservice.app --username you@example.com
```

Naming the profile `mgs` keeps this session separate from a self-hosted one (see [Several instances](#several-instances)).

On MGS, one email address can belong to several accounts, such as a tenant administrator and a Standard Registry in a tenant. Neither Guardian nor gdn chooses between them automatically. Instead, gdn lists the matching accounts and exits with code 2:

```
$ gdn --profile mgs login --url https://guardianservice.app --username you@example.com
Password:
gdn: this email addresses 2 accounts on this instance
  → choose one with --user-id:
      65f1a2b3c4d5e6f708192a3b  TENANT_ADMIN       Example Admin
      65f1a2b3c4d5e6f708192a4c  STANDARD_REGISTRY  Example Registry  [example-tenant]
```

This error does not mean your password was rejected. Run the command again and specify the account you want with `--user-id`, usually the `STANDARD_REGISTRY` account if you are authoring policies:

```bash
gdn --profile mgs login --url https://guardianservice.app --username you@example.com \
    --user-id 65f1a2b3c4d5e6f708192a4c
```

When the email belongs to exactly one account, gdn selects it and `--user-id` is not needed.

{% hint style="info" %}
On MGS, the account name that Guardian resolves is not your email address. It is the account's own name, such as `Example Registry`, and routes such as `/profiles/{username}` use that name. gdn stores the resolved name in the profile, which is why `gdn whoami` works after an email login.
{% endhint %}

## Passwords

By default, `gdn login` prompts for the password at the terminal. `--password -` does the same, explicitly. When `GUARDIAN_PASSWORD` is set, gdn reads the password from that environment variable instead of prompting, which is how a script logs in:

```bash
GUARDIAN_PASSWORD="$(your-secret-tool get guardian)" gdn login --url https://guardian.example.org --username <username>
```

When neither a terminal nor `GUARDIAN_PASSWORD` is available, `gdn login` exits with code 2 instead of waiting for input that cannot arrive. Avoid `--password <the password>`, because a password typed as an argument stays in your shell history and is visible in the process list.

The password itself is never written to disk.

## Where the session is stored

```
~/.guardian/config.json        profiles (URL and account name) and the current profile
~/.guardian/credentials.json   access and refresh tokens, readable only by you (mode 0600)
```

gdn creates `~/.guardian` readable only by you (mode 0700). Set `GUARDIAN_CONFIG_DIR` to store both files in another directory.

Treat `credentials.json` like a password. Anyone who has the refresh token can act as you on that instance until the token expires. Do not print it, commit it or paste it into a chat. `gdn profiles` shows what you need to know about the stored sessions without displaying the tokens.

## Sessions, expiry and renewal

A session consists of two tokens: a short-lived access token sent with every request, and a longer-lived refresh token. When a request returns `401`, gdn exchanges the refresh token for a new access token, saves it, and repeats the request once. As a result, a long run does not fail midway because the access token expired.

`gdn profiles` reads each profile's state from the stored tokens without contacting the instance (pass `--table` for a tabular view):

```
$ gdn profiles --table
NAME     USERNAME          URL                            CURRENT  AUTHENTICATED  SESSION      TOKENEXPIRESAT
-------  ----------------  -----------------------------  -------  -------------  -----------  --------------------
default  sr                https://guardian.example.org   True     True           valid        2026-12-05T10:49:37Z
mgs      Example Registry  https://guardianservice.app    False    True           refreshable  2026-12-04T09:12:03Z
```

| Session | Meaning | What to do |
|---|---|---|
| `valid` | The access token has not expired | Nothing |
| `refreshable` | The access token has expired, but the refresh token has not | Nothing: the next command renews it |
| `expired` | Both tokens have expired, or nothing usable is stored | Run `gdn login` again |
| `unknown` | A token is stored, but its expiry cannot be read | Run a command; the instance decides |
| `none` | No token is stored | Run `gdn login` |

Without `--table`, `gdn profiles` outputs JSON and also includes `refreshExpiresAt`. When the refresh token itself is refused, gdn reports `the stored session has expired and could not be renewed` and exits with code 2. Logging in again is the only fix, because gdn does not keep the password.

## Several instances

Each profile holds one instance and one account. The first login creates the `default` profile. Use `--profile` to keep other instances separate:

```bash
gdn login --url https://guardian.example.org --username sr              # profile "default"
gdn --profile mgs login --url https://guardianservice.app --username you@example.com
```

Logging in makes that profile the **current** one, so after the second login every command goes to MGS. You can switch the current profile explicitly, or pass `--profile` for a single command:

```bash
gdn profiles                       # which profiles exist, and which is current
gdn use default                    # make default current again
gdn --profile mgs policy list      # one command against mgs
```

Running `gdn login` without `--profile` always logs in to the profile named by `GUARDIAN_PROFILE`, or to `default` if `GUARDIAN_PROFILE` is not set. It does not reuse the current profile.

Running a command against the wrong profile is the most common cause of a confusing failure. A policy id from one instance returns `Policy does not exist`, or no answer at all, on another instance. When a command fails on an id you know is right, run `gdn profiles` first to check which profile is current.

## Logging out

```bash
gdn logout                         # the current profile
gdn --profile mgs logout           # a named profile
```

`gdn logout` deletes the stored tokens for the profile while keeping the profile itself, so the next `gdn login --profile <name>` needs only the password. It does not end the session on the instance. The tokens stop working when they expire.

## Environment variables

Environment variables take precedence over the stored profile, so a CI job or an agent's sandbox can run gdn without storing anything on disk. Passing `--url` on a command takes precedence over both for that one command.

| Variable | Effect |
|---|---|
| `GUARDIAN_URL` | Instance URL |
| `GUARDIAN_USERNAME` | Account name (set alongside `GUARDIAN_TOKEN`, or `gdn whoami` has no name to look up) |
| `GUARDIAN_TOKEN` | Access token, used as given |
| `GUARDIAN_REFRESH_TOKEN` | Refresh token, used to renew an expired access token |
| `GUARDIAN_PASSWORD` | Password, read only by `gdn login` |
| `GUARDIAN_PROFILE` | Profile to use when `--profile` is not given |
| `GUARDIAN_CONFIG_DIR` | Where to keep `config.json` and `credentials.json` (default `~/.guardian`) |
| `GUARDIAN_DEFAULT_URL` | URL for a profile that has none stored yet |
| `GDN_TRACE` | Set to `1` to see the Python traceback behind an error |

For example, to run a command using environment variables alone:

```bash
export GUARDIAN_URL=https://guardian.example.org
export GUARDIAN_USERNAME=sr
export GUARDIAN_TOKEN=...
gdn policy list
```

{% hint style="info" %}
gdn treats `GUARDIAN_TOKEN` as an identity. When it is set, gdn does **not** fall back to the refresh token stored on disk, because that would silently run the command as whoever logged in last, possibly with wider permissions than the token was meant to have. If the token is rejected, the command fails. For a run long enough to outlast the access token, set `GUARDIAN_REFRESH_TOKEN` as well.
{% endhint %}

## Roles

Most schema, policy and token commands require an account with the `STANDARD_REGISTRY` role. If your account's role does not allow a command, gdn exits with code 2 and says which role it needs:

```
gdn: this account is not permitted to call /trust-chains: Forbidden resource
  → check the role with `gdn whoami`. Schema, policy and token operations need
    STANDARD_REGISTRY
```

In dry run, the policy's own roles (a Project Proponent or a VVB, for example) are represented by virtual users that the Standard Registry creates. Virtual users have no password, and `gdn user login` switches between them. [A first session](first-session.md) shows how.
