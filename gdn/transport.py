"""HTTP transport for the Guardian API.

Everything that can go wrong between a command and an answer is handled here,
so the REST surface in `client.py` and the commands in `cli.py` deal only with
Guardian's own semantics.

What this layer is responsible for:

* normalising whatever the caller wrote down as a URL into one that works
* refusing redirects rather than silently turning a POST into a GET, or
  forwarding the bearer token to another host
* renewing an expired access token once and repeating the request
* retrying a read when the edge answers 502/503/504 or the connection drops
* giving every request a deadline, because Guardian does not answer at all for
  identifiers it does not recognise
* turning an HTML error page, an empty body, or a NestJS validation array into
  one readable sentence
* following pagination to the end instead of returning the first page and
  calling it the whole set
* waiting on the asynchronous task routes instead of reporting a task id as
  though the work were done
"""

from __future__ import annotations

import json
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from . import __version__ as VERSION
from .errors import (
    EXIT_UNAVAILABLE,
    GuardianError,
    UsageError,
    VALIDATOR_REFUSAL,
    detail_of,
    html_summary,
    looks_like_html,
)

# Guardian's Fastify gateway registers a raw body parser for this exact string.
# `application/octet-stream` is rejected with 415, and multipart is rejected
# with 422 "File in body is empty", because the upload handlers take the body
# as `@Body() ArrayBuffer` rather than as a form field. The one exception is
# the artifact upload route, which really is multipart — see `multipart_body`.
BINARY = "binary/octet-stream"

# Guardian never answers for a policy id it does not hold: not 404, not 400,
# nothing. Without a deadline the request waits forever. Sixty seconds is
# generous for every route except a large import or export, which pass their
# own.
DEFAULT_TIMEOUT = 60

# Guardian caps a page at 500 and a hosted instance holds close to ten thousand
# schemas. Asking for a hundred at a time turned a complete read into a hundred
# round trips.
PAGE_SIZE = 500

# Reads are replayed when the edge is between restarts. Writes never are: a
# POST that reached the application and then lost its response would be
# repeated, and Guardian has no idempotency key to make that safe.
def _is_upload(content_type: str) -> bool:
    """A request whose body is a file: raw bytes or multipart form data."""
    ctype = (content_type or "").lower()
    return ctype.startswith(BINARY) or ctype.startswith("multipart/")


def _validator_hint(detail: str) -> str:
    """What to do about a documentValidatorBlock refusal, by which kind it is."""
    if "No source documents matched" in detail or "No matching source documents" in detail:
        # 3.7.1-rc, 28 Nov 2026: a filter on a 101-character project title found
        # nothing, because sources are looked up through the record's field
        # cache (DOCUMENT_CACHE_FIELD_LIMIT, common/src/models/base-entity.ts).
        return ("no source document passed the validator's filters. Guardian finds "
                "sources through a field cache that keeps only fields some block "
                "registers, and text only under 100 characters, so a filter on a long "
                "title never matches: filter on a short field, or drop the filter")
    return ("a source validation passes when ONE source document satisfies every "
            "condition. Fix the conditions that matched no source (listed first); "
            "'matched 1 of 2' means that source passed this condition and failed "
            "another. A validator inside the request block runs before anything is saved")


def _body_hint(schema_refusal: bool, detail: str, upload: bool = False) -> str:
    """What to do about a 422 on a write, by what Guardian actually said."""
    if schema_refusal:
        return ("fix the fields listed above; `gdn schema sample` prints a "
                "document the block accepts")
    if "Document is not found" in (detail or ""):
        # A buttonBlockAddon identifies its target by id, not by value. Passing
        # the grid row you just read -- the obvious thing -- gets this, and the
        # upload hint sends you somewhere unrelated.
        return ('an approve/reject button takes {"documentId": "<id>"}, not the '
                'grid row itself; take the id from `gdn block show <policyId> <gridTag>`')
    if upload:
        return ("on an upload route this usually means the body was sent as "
                "multipart form data; Guardian wants the raw bytes")
    # A JSON body to a block or a form. The encoding hint used to be given here
    # too, and sent the reader of a validator refusal to look at multipart
    # (VM0048, 28 Nov 2026).
    return ("the message above is Guardian's reason; the body itself was "
            "delivered. `gdn block show <policyId> <tag>` shows what the block "
            "holds and expects")


RETRY_STATUSES = (502, 503, 504)
RETRY_METHODS = ("GET", "HEAD")
RETRY_BACKOFF = (1.0, 3.0)

_OBJECT_ID = re.compile(r"^[0-9a-fA-F]{24}$")


class _RefuseRedirect(urllib.request.HTTPRedirectHandler):
    """Stop urllib from following redirects.

    Two things go wrong when it does. A 301 on a POST is rewritten as a GET, so
    an import silently becomes a read and reports success having imported
    nothing. And the Authorization header is carried to the redirect target,
    which may be a different host. Both are worse than failing.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        raise _Redirected(req.get_full_url(), newurl, code)


class _Redirected(Exception):
    def __init__(self, source: str, target: str, code: int):
        super().__init__(target)
        self.source = source
        self.target = target
        self.code = code


def normalise_url(raw: str) -> str:
    """Turn what someone typed into a base URL that works.

    Accepts a bare host, tolerates a pasted `/api/v1` suffix, and rejects the
    shapes that would otherwise fail deep inside urllib with a message that
    names neither the URL nor the mistake.
    """
    # Trailing slashes are dropped from the path below, not here: stripping them
    # first turned "https://" into "https:", which then passed as a host name.
    url = (raw or "").strip()
    if not url.rstrip("/"):
        raise UsageError("no instance URL", "pass --url or run `gdn login --url ...`")
    if "://" not in url:
        url = "https://" + url
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise UsageError(
            f"{parts.scheme}:// is not a URL scheme this talks",
            "use https:// (or http:// for a local instance)",
        )
    if not parts.netloc:
        raise UsageError(f"no host in {raw!r}", "the URL should look like https://guardian.example.org")
    path = parts.path.rstrip("/")
    # A URL copied out of a browser's network tab or out of Swagger carries the
    # API prefix. Keeping it would produce /api/v1/api/v1/policies.
    for suffix in ("/api/v1", "/api"):
        if path.endswith(suffix):
            path = path[: -len(suffix)]
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def check_id(value: str, kind: str = "policy") -> str:
    """Reject an identifier Guardian would hang on.

    Guardian answers nothing at all — no status, no body — for a policy id that
    is not a well-formed database id, and for one that is well-formed but has
    been deleted. Catching the first case here turns a sixty second wait into
    an immediate, accurate complaint.
    """
    value = (value or "").strip()
    if not value:
        raise UsageError(f"no {kind} id", f"pass a {kind} id; `gdn policy list` shows them")
    if not _OBJECT_ID.match(value):
        raise UsageError(
            f"{value!r} is not a {kind} id",
            "expected 24 hexadecimal characters. Guardian does not answer for "
            "malformed ids, so this would have hung until the timeout",
        )
    return value


def quote(segment: str) -> str:
    """Escape one path segment. Tags contain spaces often enough to matter."""
    return urllib.parse.quote(str(segment), safe="")


def multipart(parts: List[Tuple[str, str, bytes, str]]) -> Tuple[bytes, str]:
    """Build a multipart body from (field, filename, bytes, content type) parts.

    Three routes want real multipart rather than a raw body: the artifact
    upload, the policy test upload, and the policy import that carries tool
    metadata alongside the bundle. Everything else rejects multipart with 422.
    """
    seed = sum(len(blob) for _, _, blob, _ in parts)
    boundary = "----gdn" + format(seed ^ int(time.time()), "x")
    body = b""
    for field, filename, blob, content_type in parts:
        disposition = f'form-data; name="{field}"'
        if filename:
            disposition += f'; filename="{filename}"'
        body += (
            f"--{boundary}\r\n"
            f"Content-Disposition: {disposition}\r\n"
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode()
        body += blob + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def multipart_body(field: str, filename: str, blob: bytes, content_type: str) -> Tuple[bytes, str]:
    return multipart([(field, filename, blob, content_type)])


class Transport:
    """One authenticated conversation with one instance."""

    def __init__(self, url: str, token: str = "", timeout: int = DEFAULT_TIMEOUT):
        self.url = normalise_url(url)
        self.token = token
        self.timeout = timeout if timeout and timeout > 0 else DEFAULT_TIMEOUT
        self.calls: List[Dict[str, Any]] = []
        self._opener = urllib.request.build_opener(_RefuseRedirect())
        # Set by Guardian subclass so a 401 can be repaired once mid-run.
        self.on_unauthorized = None

    # ---- one exchange -----------------------------------------------------

    def open_raw(
        self,
        method: str,
        path: str,
        data: Optional[bytes] = None,
        content_type: str = "",
        auth: bool = True,
        params: Optional[Dict[str, Any]] = None,
        timeout: Optional[int] = None,
        accept: str = "application/json, */*",
        retry: bool = True,
    ) -> Tuple[int, Any, bytes]:
        """Send one request and return (status, headers, body bytes).

        Never raises for an HTTP status. Raises `GuardianError` only when no
        status was obtained: a DNS failure, a refused connection, a bad
        certificate, a redirect, or a deadline.
        """
        if not path.startswith("/"):
            path = "/" + path
        url = f"{self.url}/api/v1{path}"
        if params:
            clean = {k: v for k, v in params.items() if v is not None}
            if clean:
                url += ("&" if "?" in url else "?") + urllib.parse.urlencode(clean, doseq=True)

        headers: Dict[str, str] = {"Accept": accept, "User-Agent": f"gdn/{VERSION}"}
        if content_type:
            headers["Content-Type"] = content_type
        if auth and self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        deadline = timeout or self.timeout
        # A probe that expects some 503s -- reading every block as every role, where
        # "not visible to you" IS a 503 -- must not pay the backoff for each one.
        attempts = 1 + (len(RETRY_BACKOFF) if retry and method.upper() in RETRY_METHODS else 0)
        last: Optional[GuardianError] = None

        for attempt in range(attempts):
            started = time.time()
            try:
                req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
                with self._opener.open(req, timeout=deadline) as resp:
                    payload, status, head = resp.read(), resp.status, resp.headers
            except urllib.error.HTTPError as exc:
                payload, status, head = exc.read(), exc.code, exc.headers
            except _Redirected as exc:
                raise GuardianError(
                    f"{self.url} redirected to {exc.target} (HTTP {exc.code})",
                    0,
                    hint="point --url at the address the API answers on directly; "
                    "gdn does not follow redirects, because that would resend the "
                    "bearer token to another host and turn a POST into a GET",
                    exit_code=EXIT_UNAVAILABLE,
                ) from exc
            except (socket.timeout, TimeoutError) as exc:
                last = self._timeout_error(path, deadline, method)
                raise last from exc
            except urllib.error.URLError as exc:
                last = self._url_error(exc, path, deadline, method)
                if attempt + 1 < attempts and last.status == 0:
                    time.sleep(RETRY_BACKOFF[attempt])
                    continue
                raise last
            except GuardianError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise GuardianError(
                    f"{method.upper()} {path} could not be sent: {exc}",
                    0,
                    hint="this is a client-side fault rather than a server refusal",
                    exit_code=EXIT_UNAVAILABLE,
                ) from exc

            self.calls.append(
                {
                    "method": method.upper(),
                    "path": path,
                    "status": status,
                    "ms": int((time.time() - started) * 1000),
                }
            )
            if status in RETRY_STATUSES and attempt + 1 < attempts:
                time.sleep(self._retry_after(head, RETRY_BACKOFF[attempt]))
                continue
            return status, head, payload

        raise last or GuardianError(f"{method.upper()} {path} failed", 0)

    def _retry_after(self, headers: Any, fallback: float) -> float:
        try:
            value = float((headers or {}).get("Retry-After") or 0)
        except (TypeError, ValueError):
            return fallback
        return min(value, 30.0) if value > 0 else fallback

    def _timeout_error(self, path: str, deadline: int, method: str = "GET") -> GuardianError:
        hint = (
            "Guardian returns nothing at all for an identifier it does not hold, so "
            "a deleted or mistyped id looks exactly like this. Check the id first; "
            "if the operation is genuinely slow, raise --timeout"
        )
        if method.upper() not in RETRY_METHODS:
            # A timeout on a write says nothing about whether the write happened.
            # Observed: a 425 kB form submission timed out at 600s and Guardian had
            # in fact stored the document. Repeating it on the strength of this
            # message would have created a duplicate.
            hint = (
                "this was a write, and a timeout does not mean it failed -- Guardian "
                "may have completed it after gdn stopped waiting. Check whether it "
                "landed before repeating it, or you may create a duplicate. If the "
                "operation is simply slow, raise --timeout"
            )
        return GuardianError(
            f"no response from {path} within {deadline}s",
            0,
            hint=hint,
            exit_code=EXIT_UNAVAILABLE,
        )

    def _url_error(self, exc: urllib.error.URLError, path: str, deadline: int,
                   method: str = "GET") -> GuardianError:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, (socket.timeout, TimeoutError)):
            return self._timeout_error(path, deadline, method)
        if isinstance(reason, ssl.SSLCertVerificationError):
            return GuardianError(
                f"the certificate for {self.url} was not accepted: {reason}",
                0,
                hint="if this is a self-signed instance, put its CA in the trust "
                "store or set SSL_CERT_FILE; gdn will not skip verification",
                exit_code=EXIT_UNAVAILABLE,
            )
        if isinstance(reason, socket.gaierror):
            return GuardianError(
                f"cannot resolve the host in {self.url}",
                0,
                hint="check the URL for a typo, and that DNS works from here",
                exit_code=EXIT_UNAVAILABLE,
            )
        return GuardianError(
            f"cannot reach {self.url}: {reason}",
            0,
            hint="confirm the instance is up and the URL is the API host with "
            "`gdn ping --url <url>`",
            exit_code=EXIT_UNAVAILABLE,
        )

    # ---- decoded exchanges ------------------------------------------------

    def request(
        self,
        method: str,
        path: str,
        body: Any = None,
        raw: Optional[bytes] = None,
        content_type: str = "application/json",
        auth: bool = True,
        params: Optional[Dict[str, Any]] = None,
        timeout: Optional[int] = None,
        _retried: bool = False,
        retry: bool = True,
    ) -> Any:
        """Send one request and return the decoded body.

        On a 401 the access token is renewed once and the request repeated.
        Access tokens are short lived, so without this a long procedure fails
        partway through for no reason the caller can act on.
        """
        data = raw
        ctype = ""
        if raw is not None:
            ctype = content_type
        elif body is not None:
            data = json.dumps(body, default=str).encode()
            ctype = content_type

        status, headers, payload = self.open_raw(
            method, path, data, ctype, auth, params, timeout, retry=retry
        )
        parsed = decode(payload, headers)

        if status == 401 and auth and not _retried and self.on_unauthorized:
            if self.on_unauthorized():
                return self.request(
                    method, path, body, raw, content_type, auth, params, timeout, _retried=True
                )
        if status >= 400:
            raise self.error(status, headers, payload, parsed, path, ctype)
        return parsed

    def download(
        self,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        timeout: Optional[int] = None,
        _retried: bool = False,
    ) -> Tuple[bytes, str]:
        """Fetch a binary body. Returns (bytes, filename hint).

        Exports used to bypass `request` entirely, which meant no token renewal,
        no redirect refusal, and an urllib exception reaching the user instead
        of a message. They go through the same path as everything else now.
        """
        status, headers, payload = self.open_raw(
            "GET", path, None, "", True, params, timeout, accept="*/*"
        )
        if status == 401 and not _retried and self.on_unauthorized:
            if self.on_unauthorized():
                return self.download(path, params, timeout, _retried=True)
        if status >= 400:
            raise self.error(status, headers, payload, decode(payload, headers), path)
        if not payload:
            raise GuardianError(
                f"{path} returned an empty file",
                status,
                hint="the object exists but has no exportable content; check it "
                "is in a state that can be exported",
            )
        return payload, filename_of(headers)

    def paged(
        self,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        page_size: int = PAGE_SIZE,
        limit: Optional[int] = None,
        timeout: Optional[int] = None,
    ) -> List[Any]:
        """Read every page, not just the first.

        Guardian reports the true size in `x-total-count` and returns at most
        one page in the body. Returning the first page as though it were the
        whole set is how a list of 1300 schemas silently becomes a list of 100.

        A hosted instance can hold ten thousand schemas, so a complete read is
        genuinely slow. Progress goes to stderr, never to stdout, which stays
        parseable.
        """
        collected: List[Any] = []
        index = 0
        total: Optional[int] = None
        while True:
            query = dict(params or {})
            query.update({"pageIndex": index, "pageSize": page_size})
            status, headers, payload = self.open_raw("GET", path, None, "", True, query, timeout)
            parsed = decode(payload, headers)
            if status == 401 and index == 0 and self.on_unauthorized and self.on_unauthorized():
                continue
            if status >= 400:
                raise self.error(status, headers, payload, parsed, path)

            batch = parsed if isinstance(parsed, list) else _items_of(parsed)
            collected.extend(batch)
            if total is None:
                total = _total_of(headers, parsed)
                if total and total > page_size * 2 and limit is None:
                    print(
                        f"gdn: reading {total} rows from {path} in pages of "
                        f"{page_size}; pass --limit to stop early",
                        file=sys.stderr,
                    )
            if total and total > page_size * 2 and limit is None and index:
                print(f"gdn:   {len(collected)}/{total}", file=sys.stderr)
            if limit is not None and len(collected) >= limit:
                return collected[:limit]
            if not batch or len(batch) < page_size:
                return collected
            if total is not None and len(collected) >= total:
                return collected
            index += 1
            if index > 500:  # a runaway guard, not a real bound
                return collected

    # ---- asynchronous routes ---------------------------------------------

    def wait_for_task(self, task_id: str, timeout: int = 300, poll: float = 1.5) -> Any:
        """Block until an async route's task finishes, and return its result.

        Guardian's `push` routes answer immediately with a task id. Reporting
        that id as the outcome is how a delete that failed, or a publish still
        in flight, gets recorded as a success.
        """
        if not task_id:
            raise GuardianError("the server accepted the request but returned no task id")
        deadline = time.time() + timeout
        last: Any = None
        while time.time() < deadline:
            last = self.request("GET", f"/tasks/{quote(task_id)}") or {}
            error = last.get("error")
            if error:
                raise GuardianError(
                    f"the operation failed: {detail_of(error)}",
                    int((error or {}).get("code") or 0) if isinstance(error, dict) else 0,
                    body=last,
                    hint="this ran server-side, so the message above is Guardian's own",
                )
            info = last.get("info") or {}
            if info.get("failed"):
                raise GuardianError(
                    f"the operation failed: {detail_of(info) or 'no reason given'}", body=last
                )
            if info.get("completed"):
                return last.get("result", True)
            time.sleep(poll)
        raise GuardianError(
            f"the operation was still running after {timeout}s",
            0,
            body=last,
            hint=f"it may still finish; poll it with `gdn task show {task_id}`",
        )

    # ---- errors -----------------------------------------------------------

    def error(self, status: int, headers: Any, payload: bytes, parsed: Any, path: str,
              content_type: str = "") -> GuardianError:
        """Turn a failed response into something worth reading.

        `content_type` is what the request carried; it tells an upload's refusal
        from a JSON body's, which need different advice.
        """
        if looks_like_html(payload):
            return GuardianError(
                f"HTTP {status} on {path}: the server returned an HTML page "
                f"({html_summary(payload.decode('utf-8', 'replace'))})",
                status,
                parsed,
                hint="an HTML body from a JSON API means the request did not reach "
                "Guardian. Either --url points at the web interface rather than the "
                "API host, or a proxy in front of it answered instead",
            )

        detail = detail_of(parsed)

        if status == 401:
            if path.startswith("/accounts/login") or path.startswith("/accounts/loginByEmail"):
                return GuardianError(
                    "the username or password was not accepted by this instance",
                    status,
                    parsed,
                    hint="check the credentials. If this is a Managed Guardian "
                    "Service instance, log in with the account email rather than a "
                    "username — gdn does this automatically when the name contains @",
                )
            if path.startswith("/accounts/access-token"):
                return GuardianError(
                    "the stored session has expired and could not be renewed",
                    status,
                    parsed,
                    hint="run `gdn login` again",
                )
            return GuardianError(
                f"not authenticated for {path}",
                status,
                parsed,
                hint="run `gdn login`, or set GUARDIAN_TOKEN in the environment",
            )

        if status == 403:
            return GuardianError(
                f"this account is not permitted to call {path}"
                + (f": {detail}" if detail else ""),
                status,
                parsed,
                hint="check the role with `gdn whoami`. Schema, policy and token "
                "operations need STANDARD_REGISTRY",
            )

        if status == 404:
            # Two different failures share this status. NestJS answers
            # "Cannot GET /path" when no handler is registered; a handler that
            # ran and found nothing answers with its own message. Telling
            # someone their Guardian version lacks a route, when the route
            # worked and the object was missing, sends them the wrong way.
            missing_route = detail.lower().startswith("cannot ") or not detail
            if missing_route:
                return GuardianError(
                    f"no such route: {path}",
                    status,
                    parsed,
                    hint="the instance may be running a Guardian version without "
                    "this route; `gdn about` reports which one",
                )
            hint = "the route exists and answered — the object it names does not"
            if "ipfs" in path.lower():
                hint += (". For an IPFS file this usually means the instance cannot read "
                         "the CID back, even when a public gateway serves it")
            return GuardianError(f"not found on {path}: {detail}", status, parsed, hint=hint)

        if status == 413:
            return GuardianError(
                f"the upload was rejected as too large ({path})",
                status,
                parsed,
                hint="a proxy in front of Guardian caps the body size; split the "
                "file or raise the limit at the proxy",
            )

        if status == 415:
            return GuardianError(
                f"the content type was rejected ({path})"
                + (f": {detail}" if detail else ""),
                status,
                parsed,
                hint="Guardian's upload routes take a raw body typed exactly "
                f"{BINARY!r}",
            )

        if status == 422:
            # A block that refuses a document names every field it objected to,
            # and the next action is to fix those fields -- not to reconsider
            # how the body was encoded.
            schema_refusal = detail.startswith("the document does not match")
            # "Block Unavailable" is a visibility answer, not an encoding one: the
            # active user is not in a role that can see the block, or the workflow
            # has not reached it.
            if "Block Unavailable" in detail:
                return GuardianError(
                    f"the block is not available to the current user ({path})",
                    status,
                    parsed,
                    hint="the active virtual user has no role that can see this block, or "
                    "the workflow has not reached it. `gdn user list <policyId>` shows who "
                    "is active; `gdn block show <policyId> \"Choose Role\"` lists the roles",
                )
            if detail.startswith(VALIDATOR_REFUSAL):
                return GuardianError(
                    f"{VALIDATOR_REFUSAL} ({path}): "
                    + detail[len(VALIDATOR_REFUSAL):].lstrip(": "),
                    status,
                    parsed,
                    hint=_validator_hint(detail),
                )
            return GuardianError(
                f"the request body was rejected ({path})" + (f": {detail}" if detail else ""),
                status,
                parsed,
                hint=_body_hint(schema_refusal, detail, _is_upload(content_type)),
            )

        if status in RETRY_STATUSES:
            # Guardian answers 503 "Block Unavailable" while it is still
            # resolving a block for the caller -- typically right after a
            # virtual user is created or changes role. That is not a gateway
            # fault, and the gateway hint sends the reader to look at the
            # wrong thing.
            #
            # It does NOT mean the request was dropped. Observed on a fresh
            # virtual user: `gdn user role` got this 503 from the POST and the
            # role had in fact been assigned. Saying "nothing was written" sent
            # the caller to repeat a write that had already happened, and the
            # repeat then failed for a different reason.
            if "Block Unavailable" in (detail or ""):
                return GuardianError(
                    f"the block is not resolved yet for this user ({path})",
                    status,
                    parsed,
                    hint="Guardian is still building this user's view of the policy, "
                    "which happens for a few seconds after a virtual user is created "
                    "or takes a role. A read is safe to repeat; before repeating a "
                    "write, check whether it took — Guardian can process the request "
                    "and still answer 503",
                )
            return GuardianError(
                f"HTTP {status} on {path}" + (f": {detail}" if detail else ""),
                status,
                parsed,
                hint="the gateway is between restarts or a service behind it is "
                "down. Reads were already retried; try again shortly",
            )

        if status >= 500:
            return GuardianError(
                f"Guardian failed internally on {path}"
                + (f": {detail}" if detail else " and gave no reason"),
                status,
                parsed,
                hint="this is a server-side fault. The instance log for "
                "guardian-service or policy-service will say more",
            )

        return GuardianError(
            f"HTTP {status} on {path}" + (f": {detail}" if detail else ""), status, parsed
        )


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


def decode(payload: bytes, headers: Any = None) -> Any:
    """Decode a body without ever raising.

    A JSON API answers with JSON right up until a proxy answers instead, so
    both are handled and neither produces a traceback.
    """
    if not payload:
        return None
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError:
        return {"_binary": True, "bytes": len(payload)}
    ctype = ""
    if headers is not None:
        try:
            ctype = (headers.get("Content-Type") or "").lower()
        except AttributeError:
            ctype = ""
    if "json" in ctype or not ctype:
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
    else:
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
    return text


def filename_of(headers: Any) -> str:
    try:
        disposition = headers.get("Content-Disposition") or ""
    except AttributeError:
        return ""
    match = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', disposition)
    return match.group(1).strip() if match else ""


def _items_of(parsed: Any) -> List[Any]:
    if isinstance(parsed, dict):
        for key in ("items", "data", "results"):
            if isinstance(parsed.get(key), list):
                return parsed[key]
    return []


def _total_of(headers: Any, parsed: Any) -> Optional[int]:
    try:
        raw = headers.get("x-total-count")
    except AttributeError:
        raw = None
    if raw is not None:
        try:
            return int(raw)
        except (TypeError, ValueError):
            pass
    if isinstance(parsed, dict):
        for key in ("count", "total", "totalCount"):
            if isinstance(parsed.get(key), int):
                return parsed[key]
    return None
