"""Guardian REST client.

Every operation the digitization procedure needs, and the ones an operator
reaches for afterwards. Raises `GuardianError` with the server's message on a
non-2xx response so the CLI can exit non-zero with something readable.
"""

from __future__ import annotations

import json
import mimetypes
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Dict, List, Optional, Tuple

from .config import Profile, load_profile, save_token


# Guardian's Fastify gateway registers a raw body parser for this exact string.
# `application/octet-stream` is rejected with 415, and multipart is rejected with
# 422 "File in body is empty", because the handlers take `@Body() ArrayBuffer`.
BINARY = "binary/octet-stream"

# Guardian does not answer at all for some malformed identifiers, so a request
# without a deadline waits forever. Sixty seconds is generous for every route
# here except a large policy export, which passes its own.
DEFAULT_TIMEOUT = 60


def _read_file(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


class GuardianError(RuntimeError):
    def __init__(self, message: str, status: int = 0, body: Any = None):
        super().__init__(message)
        self.status = status
        self.body = body


class Guardian:
    def __init__(self, profile: Optional[Profile] = None, timeout: int = DEFAULT_TIMEOUT):
        self.profile = profile or load_profile()
        self.timeout = timeout
        self.calls: List[Dict[str, Any]] = []

    # ---- transport -------------------------------------------------------

    def request(
        self,
        method: str,
        path: str,
        body: Any = None,
        raw: Optional[bytes] = None,
        content_type: str = "application/json",
        auth: bool = True,
        params: Optional[Dict[str, Any]] = None,
        _retried: bool = False,
    ) -> Any:
        """Send one request.

        On a 401 with a refresh token held, the access token is renewed once
        and the request repeated. Access tokens are short-lived, so without
        this a session would expire mid-procedure and a long run would fail
        partway through.
        """
        url = f"{self.profile.url}/api/v1{path}"
        if params:
            clean = {k: v for k, v in params.items() if v is not None}
            if clean:
                url += ("&" if "?" in url else "?") + urllib.parse.urlencode(clean)

        data: Optional[bytes] = raw
        headers: Dict[str, str] = {}
        if raw is None and body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = content_type
        elif raw is not None:
            headers["Content-Type"] = content_type
        if auth and self.profile.token:
            headers["Authorization"] = f"Bearer {self.profile.token}"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        started = time.time()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload, status = resp.read(), resp.status
        except urllib.error.HTTPError as exc:
            payload, status = exc.read(), exc.code
        except socket.timeout as exc:
            raise GuardianError(
                f"no response from {path} within {self.timeout}s; "
                f"raise it with --timeout if the operation is genuinely slow",
                0,
            ) from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, socket.timeout):
                raise GuardianError(
                    f"no response from {path} within {self.timeout}s; "
                    f"raise it with --timeout if the operation is genuinely slow",
                    0,
                ) from exc
            raise GuardianError(f"cannot reach {self.profile.url}: {reason}") from exc
        except Exception as exc:  # noqa: BLE001
            raise GuardianError(f"{method} {path}: {exc}") from exc

        parsed = _decode(payload)
        self.calls.append(
            {"method": method, "path": path, "status": status, "ms": int((time.time() - started) * 1000)}
        )
        if status == 401 and auth and not _retried and self.profile.refresh_token:
            if self.refresh():
                return self.request(
                    method, path, body, raw, content_type, auth, params, _retried=True
                )
        if status >= 400:
            raise GuardianError(_message(parsed, status, path), status, parsed)
        return parsed

    def refresh(self) -> bool:
        """Exchange the refresh token for a new access token and persist it."""
        if not self.profile.refresh_token:
            return False
        try:
            data = self.request(
                "POST",
                "/accounts/access-token",
                {"refreshToken": self.profile.refresh_token},
                auth=False,
                _retried=True,
            )
        except GuardianError:
            return False
        token = (data or {}).get("accessToken")
        if not token:
            return False
        self.profile.token = token
        save_token(self.profile.name, token, self.profile.refresh_token)
        return True

    # ---- accounts --------------------------------------------------------

    def login(self, username: str, password: str) -> Tuple[str, str]:
        """Exchange a password for a session. Returns (accessToken, refreshToken).

        Guardian has shipped two shapes for this. Older builds return an
        `accessToken` directly from `/accounts/login`; newer builds return a
        `refreshToken` that must be exchanged at `/accounts/access-token`.
        Both are handled, because the deployed version is not known in advance.
        """
        data = self.request(
            "POST", "/accounts/login", {"username": username, "password": password}, auth=False
        ) or {}

        refresh = data.get("refreshToken") or ""
        if refresh:
            tok = self.request(
                "POST", "/accounts/access-token", {"refreshToken": refresh}, auth=False
            ) or {}
            token = tok.get("accessToken") or ""
            if token:
                return token, refresh

        token = data.get("accessToken") or ""
        if token:
            return token, refresh
        raise GuardianError(
            "login was accepted but returned no token; the instance may be running an "
            "unrecognised Guardian version"
        )

    def session(self) -> Any:
        return self.request("GET", "/accounts/session")

    def profile_info(self, username: Optional[str] = None) -> Any:
        who = username or self.profile.username
        if not who:
            raise GuardianError("no username; run `gdn login` or set GUARDIAN_USERNAME")
        return self.request("GET", f"/profiles/{urllib.parse.quote(who)}")

    def topic_id(self) -> str:
        info = self.profile_info() or {}
        topic = info.get("topicId") or ""
        if not topic:
            raise GuardianError("account has no topicId; the registry may not be initialised")
        return topic

    # ---- schemas ---------------------------------------------------------

    def schemas(self, topic_id: Optional[str] = None, page_size: int = 100) -> Any:
        path = f"/schemas/{topic_id}" if topic_id else "/schemas"
        return self.request("GET", path, params={"pageIndex": 0, "pageSize": page_size})

    def schema_preview_xlsx(self, path: str) -> Any:
        return self.request(
            "POST", "/schemas/import/xlsx/preview", raw=_read_file(path), content_type=BINARY
        )

    def schema_import_xlsx(self, topic_id: str, path: str) -> Any:
        return self.request(
            "POST", f"/schemas/{topic_id}/import/xlsx", raw=_read_file(path), content_type=BINARY
        )

    def schema_export_xlsx(self, schema_id: str) -> bytes:
        url = f"{self.profile.url}/api/v1/schemas/{schema_id}/export/xlsx"
        req = urllib.request.Request(
            url, headers={"Authorization": f"Bearer {self.profile.token}"}, method="GET"
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return resp.read()

    # ---- policies --------------------------------------------------------

    def policies(self, page_size: int = 100) -> Any:
        return self.request("GET", "/policies", params={"pageIndex": 0, "pageSize": page_size})

    def policy(self, policy_id: str) -> Any:
        return self.request("GET", f"/policies/{policy_id}")

    def policy_create(self, name: str, description: str, roles: Optional[List[str]] = None) -> Any:
        return self.request(
            "POST",
            "/policies",
            {
                "name": name,
                "description": description,
                "topicDescription": description,
                "config": {},
                "policyRoles": roles or ["Project Proponent", "VVB"],
                "policyTopics": [],
                "policyTokens": [],
            },
        )

    def policy_import_file(self, path: str) -> Any:
        return self.request(
            "POST", "/policies/import/file", raw=_read_file(path), content_type=BINARY
        )

    def policy_import_xlsx(self, path: str) -> Any:
        return self.request(
            "POST", "/policies/import/xlsx", raw=_read_file(path), content_type=BINARY
        )

    def policy_validate(self, config: Dict[str, Any]) -> Any:
        return self.request("POST", "/policies/validate", config)

    def policy_delete(self, policy_id: str) -> Any:
        """Delete a draft policy. Guardian only exposes the async route."""
        return self.request("DELETE", f"/policies/push/{policy_id}")

    def policy_export(self, policy_id: str) -> bytes:
        url = f"{self.profile.url}/api/v1/policies/{policy_id}/export/file"
        req = urllib.request.Request(
            url, headers={"Authorization": f"Bearer {self.profile.token}"}, method="GET"
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return resp.read()

    # ---- dry run ---------------------------------------------------------

    def dry_run(self, policy_id: str) -> Any:
        return self.request("PUT", f"/policies/{policy_id}/dry-run", {})

    def draft(self, policy_id: str) -> Any:
        return self.request("PUT", f"/policies/{policy_id}/draft", {})

    def virtual_user(self, policy_id: str) -> Any:
        return self.request("POST", f"/policies/{policy_id}/dry-run/user", {})

    def virtual_users(self, policy_id: str) -> Any:
        return self.request("GET", f"/policies/{policy_id}/dry-run/users")

    def virtual_login(self, policy_id: str, did: str) -> Any:
        return self.request("POST", f"/policies/{policy_id}/dry-run/login", {"did": did})

    def artifacts(self, policy_id: str) -> Any:
        return self.request("GET", f"/policies/{policy_id}/dry-run/artifacts")

    def transactions(self, policy_id: str) -> Any:
        return self.request("GET", f"/policies/{policy_id}/dry-run/transactions")

    def restart(self, policy_id: str) -> Any:
        return self.request("POST", f"/policies/{policy_id}/dry-run/restart", {})

    # ---- blocks ----------------------------------------------------------

    def block_by_tag(self, policy_id: str, tag: str) -> Any:
        return self.request("GET", f"/policies/{policy_id}/tag/{tag}")

    def block_state(self, policy_id: str, block_id: str) -> Any:
        return self.request("GET", f"/policies/{policy_id}/blocks/{block_id}")

    def send_to_tag(self, policy_id: str, tag: str, document: Any) -> Any:
        return self.request("POST", f"/policies/{policy_id}/tag/{tag}/blocks", document)

    # ---- tests -----------------------------------------------------------

    def tests(self, policy_id: str) -> Any:
        policy = self.policy(policy_id) or {}
        return policy.get("tests") or []

    def test_add(self, policy_id: str, path: str) -> Any:
        return self.request(
            "POST", f"/policies/{policy_id}/test", raw=_read_file(path), content_type=BINARY
        )

    def test_start(self, policy_id: str, test_id: str) -> Any:
        return self.request("POST", f"/policies/{policy_id}/test/{test_id}/start", {})

    def test_stop(self, policy_id: str, test_id: str) -> Any:
        return self.request("POST", f"/policies/{policy_id}/test/{test_id}/stop", {})

    def test_details(self, policy_id: str, test_id: str) -> Any:
        return self.request("GET", f"/policies/{policy_id}/test/{test_id}/details")

    # ---- misc ------------------------------------------------------------

    def tools(self) -> Any:
        return self.request("GET", "/tools", params={"pageIndex": 0, "pageSize": 100})

    def modules(self) -> Any:
        return self.request("GET", "/modules", params={"pageIndex": 0, "pageSize": 100})


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


def _decode(payload: bytes) -> Any:
    if not payload:
        return None
    try:
        return json.loads(payload.decode())
    except (json.JSONDecodeError, UnicodeDecodeError):
        return payload.decode("utf-8", "replace")


def _message(parsed: Any, status: int, path: str) -> str:
    if isinstance(parsed, dict):
        detail = parsed.get("message") or parsed.get("error") or json.dumps(parsed)[:300]
    elif isinstance(parsed, str):
        detail = parsed[:300]
    else:
        detail = ""

    if status == 401:
        # A 401 on the login route means the credentials were rejected. A 401
        # anywhere else means the session is absent or has expired. Telling a
        # user to run `gdn login` while they are running `gdn login` is the
        # kind of advice that wastes an afternoon.
        if path.startswith("/accounts/login"):
            return "the username or password was not accepted by this instance"
        if path.startswith("/accounts/access-token"):
            return "the stored session has expired; run `gdn login` again"
        return f"not authenticated ({path}); run `gdn login`"
    if status == 403:
        return f"not permitted ({path}); the account lacks the required role"
    if status == 404:
        return f"no such route ({path}); the instance may be running a different Guardian version"
    return f"HTTP {status} on {path}: {detail}"


def _multipart(field: str, path: str) -> Tuple[bytes, str]:
    with open(path, "rb") as fh:
        blob = fh.read()
    filename = os.path.basename(path)
    boundary = f"----gdn{uuid.uuid4().hex}"
    ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
        f"Content-Type: {ctype}\r\n\r\n"
    ).encode()
    body += blob + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"
