# Logging in

You log in once per instance, and gdn saves the session in a named **profile**. A profile stores the instance URL and the account name, with its session tokens stored alongside it, so later commands do not need the URL or the password.

By default, gdn uses the Managed Guardian Service (MGS) at `https://guardianservice.app`. To use a self-hosted Guardian instance, pass its URL to `gdn login --url` once, and the profile remembers it.

## Managed Guardian Service

On MGS, you log in with the **email address** of your MGS account. With no `--url`, `gdn login` targets MGS, notes this on stderr, and prompts for your email address and password:

```
$ gdn login
gdn: logging in to the Managed Guardian Service at https://guardianservice.app; pass --url to log in to a self-hosted Guardian instead
Email: you@example.com
Password:
```

To skip the email prompt, pass your email address to `--username`. Because the value contains `@`, gdn uses the email login route `/accounts/loginByEmail`:

```bash
gdn login --username you@example.com
```

gdn exchanges the password for a session and prints the account details:

```json
{
  "profile": "default",
  "url": "https://guardianservice.app",
  "username": "Example Registry",
  "authenticated": true,
  "renewable": true,
  "credentials": "/home/you/.guardian/credentials.json",
  "role": "STANDARD_REGISTRY",
  "did": "did:hedera:testnet:...",
  "topicId": "0.0.1234567",
  "confirmed": true
}
```

`renewable: true` means gdn stored a refresh token and will renew the session automatically (see [Sessions, expiry and renewal](#sessions-expiry-and-renewal)). You can run `gdn whoami` at any time to print the same account details.

On MGS, one email address can belong to several accounts, such as a tenant administrator and a Standard Registry in a tenant. Neither Guardian nor gdn chooses between them automatically. Instead, gdn lists the matching accounts and exits with code 2:

```
$ gdn login --username you@example.com
Password:
gdn: this email addresses 2 accounts on this instance
  → choose one with --user-id:
      65f1a2b3c4d5e6f708192a3b  TENANT_ADMIN       Example Admin
      65f1a2b3c4d5e6f708192a4c  STANDARD_REGISTRY  Example Registry  [example-tenant]
```

This error does not mean your password was rejected. Run the command again and pass `--user-id` for the account you want, usually the `STANDARD_REGISTRY` account if you are authoring policies:

```bash
gdn login --username you@example.com --user-id 65f1a2b3c4d5e6f708192a4c
```

When the email belongs to exactly one account, gdn selects it automatically and you do not need `--user-id`.

{% hint style="info" %}
On MGS, Guardian resolves your email address to the account's own name, such as `Example Registry`, and routes such as `/profiles/{username}` use that name rather than your email address. gdn stores the resolved name in the profile, which is why `gdn whoami` works after an email login.
{% endhint %}

## Self-hosted Guardian

To log in to a self-hosted Guardian instance, pass the URL you open in your browser with `--url` and your **username** with `--username`:

```bash
gdn login --url https://guardian.example.org --username <username>
```

gdn prompts for the password and exchanges it for a session through `/accounts/login` and `/accounts/access-token`. The output has the same fields as the MGS login above. Because the profile stores the URL, later commands and future `gdn login` calls for that profile target the same instance without needing `--url`. To keep an MGS session as well, log in to the self-hosted instance under its own profile (see [Several instances](#several-instances)).

Before logging in, you can check that the URL is correct with `gdn ping`, which requires no account:

```bash
gdn ping --url https://guardian.example.org
```

`gdn ping` reports each probed route as `200` (open), `401` (requires a session) or `403` (requires a different role). If the connection fails, it exits with code 3, which points to a URL or network problem rather than an account issue. Guardian 3.7 and 3.8 return their version number only to a logged-in account, so `version` shows `unknown` until you log in.

gdn normalizes the URL you pass: it prepends `https://` to a bare host, and it strips a trailing `/api/v1` (such as one copied from Swagger or the browser) so it is not doubled.

## Passwords

By default, `gdn login` prompts for the password at the terminal. Passing `--password -` requests the same prompt explicitly. When `GUARDIAN_PASSWORD` is set, gdn reads the password from that environment variable instead of prompting, which is how scripts log in:

```bash
GUARDIAN_PASSWORD="$(your-secret-tool get guardian)" gdn login --url https://guardian.example.org --username <username>
```

If neither a terminal nor `GUARDIAN_PASSWORD` is available, `gdn login` exits with code 2 rather than waiting for input that cannot arrive. Avoid passing `--password <the password>`, because a password given as an argument stays in your shell history and is visible in the process list.

The password itself is never written to disk.

## Where the session is stored

gdn stores profiles and session tokens in `~/.guardian`, which it creates readable only by you (mode 0700):

```
~/.guardian/config.json        profiles (URL and account name) and the current profile
~/.guardian/credentials.json   access and refresh tokens, readable only by you (mode 0600)
```

Set `GUARDIAN_CONFIG_DIR` to store both files in another directory.

Treat `credentials.json` like a password. Anyone who has the refresh token can act as you on that instance until the token expires. Do not print it, commit it or paste it into a chat. Use `gdn profiles` to inspect your stored sessions without displaying the tokens.

## Sessions, expiry and renewal

A session consists of two tokens: a short-lived access token sent with every request, and a longer-lived refresh token. When a request returns `401`, gdn exchanges the refresh token for a new access token, saves it, and repeats the request once. As a result, a long run does not fail midway because the access token expired.

To inspect session state without contacting the instance, run `gdn profiles`, which reads the stored tokens locally (pass `--table` for a tabular view):

```
$ gdn profiles --table
NAME     USERNAME          URL                            CURRENT  AUTHENTICATED  SESSION      TOKENEXPIRESAT
-------  ----------------  -----------------------------  -------  -------------  -----------  --------------------
default  Example Registry  https://guardianservice.app    True     True           valid        2026-12-05T10:49:37Z
own      sr                https://guardian.example.org   False    True           refreshable  2026-12-04T09:12:03Z
```

| Session | Meaning | What to do |
|---|---|---|
| `valid` | The access token has not expired | Nothing |
| `refreshable` | The access token has expired, but the refresh token has not | Nothing: the next command renews it |
| `expired` | Both tokens have expired, or nothing usable is stored | Run `gdn login` again |
| `unknown` | A token is stored, but its expiry cannot be read | Run a command and let the instance decide |
| `none` | No token is stored | Run `gdn login` |

Without `--table`, `gdn profiles` outputs JSON and also includes `refreshExpiresAt`.

When the refresh token itself is refused, gdn reports `the stored session has expired and could not be renewed` and exits with code 2. Logging in again is the only fix, because gdn does not keep the password.

## Several instances

Each profile holds one instance and one account. The first login creates the `default` profile. Use `--profile` to keep other instances separate:

```bash
gdn login --username you@example.com                                     # profile "default", on MGS
gdn --profile own login --url https://guardian.example.org --username sr  # profile "own"
```

Logging in makes that profile the **current** one, so after the second login every command goes to the self-hosted instance. You can switch the current profile explicitly, or pass `--profile` for a single command:

```bash
gdn profiles                       # which profiles exist, and which is current
gdn use default                    # make default current again
gdn --profile own policy list      # one command against own
```

Running `gdn login` without `--profile` does not reuse the current profile. It always logs in to the profile named by `GUARDIAN_PROFILE`, or to `default` if `GUARDIAN_PROFILE` is not set.

Running a command against the wrong profile is the most common cause of a confusing failure. A policy id from one instance returns `Policy does not exist`, or no answer at all, on another instance. When a command fails on an id you know is right, run `gdn profiles` first to check which profile is current.

## Logging out

To remove stored tokens for a profile, run `gdn logout`:

```bash
gdn logout                         # the current profile
gdn --profile own logout           # a named profile
```

`gdn logout` deletes the stored tokens while keeping the profile itself, so the next `gdn login --profile <name>` needs only the password. It does not end the session on the instance. The tokens stop working when they expire.

## Environment variables

Environment variables take precedence over the stored profile, so a CI job or an agent's sandbox can run gdn without storing anything on disk. Passing `--url` on a command takes precedence over both for that one command.

| Variable | Effect |
|---|---|
| `GUARDIAN_URL` | Instance URL |
| `GUARDIAN_USERNAME` | Account name (set alongside `GUARDIAN_TOKEN` so `gdn whoami` has a name to look up) |
| `GUARDIAN_TOKEN` | Access token, used as given |
| `GUARDIAN_REFRESH_TOKEN` | Refresh token, used to renew an expired access token |
| `GUARDIAN_PASSWORD` | Password, read only by `gdn login` |
| `GUARDIAN_PROFILE` | Profile to use when `--profile` is not given |
| `GUARDIAN_CONFIG_DIR` | Directory for `config.json` and `credentials.json` (default `~/.guardian`) |
| `GUARDIAN_DEFAULT_URL` | Fallback URL when `--url`, `GUARDIAN_URL` and the profile do not specify one (default `https://guardianservice.app`) |
| `GDN_TRACE` | Set to `1` to print the Python traceback behind an error |

For example, to run a command using environment variables alone:

```bash
export GUARDIAN_URL=https://guardian.example.org
export GUARDIAN_USERNAME=sr
export GUARDIAN_TOKEN=...
gdn policy list
```

{% hint style="info" %}
gdn treats `GUARDIAN_TOKEN` as an identity. When `GUARDIAN_TOKEN` is set, gdn does **not** fall back to the refresh token stored on disk, because that would silently run the command as whoever logged in last, possibly with wider permissions than the token was meant to have. If the token is rejected, the command fails. For a run long enough to outlast the access token, set `GUARDIAN_REFRESH_TOKEN` as well.
{% endhint %}

## Roles

Most schema, policy and token commands require an account with the `STANDARD_REGISTRY` role. If your account's role does not allow a command, gdn exits with code 2 and says which role it needs:

```
gdn: this account is not permitted to call /trust-chains: Forbidden resource
  → check the role with `gdn whoami`. Schema, policy and token operations need
    STANDARD_REGISTRY
```

In dry run, the Standard Registry creates virtual users to represent the policy's own roles, such as a Project Proponent or a VVB. Virtual users have no password, and you switch between them with `gdn user login` (see [A first session](first-session.md)).
