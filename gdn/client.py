"""The Guardian REST surface.

One method per operation, named for what an operator would call it rather than
for the route. Transport concerns — retries, deadlines, token renewal, error
messages — belong to `transport.py` and are not repeated here.

Where a method departs from the obvious route it is because Guardian's
behaviour requires it, and the comment says which behaviour.
"""

from __future__ import annotations

import json
import mimetypes
import os
from typing import Any, Dict, List, Optional, Tuple

from .config import Profile, load_profile, save_token
from .errors import GuardianError, UsageError
from .transport import (
    BINARY,
    DEFAULT_TIMEOUT,
    Transport,
    check_id,
    decode,
    multipart,
    multipart_body,
    quote,
)

# An import or an export of a real methodology moves several megabytes through
# IPFS and a policy compiler. The default deadline is for interactive routes.
IMPORT_TIMEOUT = 600


def read_file(path: str, what: str = "file") -> bytes:
    """Read a file, or explain why not. Never leaks an OSError to the caller."""
    if not os.path.exists(path):
        raise UsageError(f"no such {what}: {path}", "check the path")
    if os.path.isdir(path):
        raise UsageError(f"{path} is a directory, not a {what}", "name the file itself")
    try:
        with open(path, "rb") as handle:
            blob = handle.read()
    except OSError as exc:
        raise UsageError(f"cannot read {path}: {exc.strerror or exc}", "check permissions") from exc
    if not blob:
        raise UsageError(f"{path} is empty", "Guardian rejects an empty upload with 422")
    return blob


class Guardian(Transport):
    """One Guardian instance, as an account."""

    def __init__(self, profile: Optional[Profile] = None, timeout: int = DEFAULT_TIMEOUT):
        self.profile = profile or load_profile()
        super().__init__(self.profile.url, self.profile.token, timeout)
        self.profile.url = self.url
        self.on_unauthorized = self.refresh

    # ---- session ---------------------------------------------------------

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
        self.token = token
        self.profile.token = token
        save_token(self.profile.name, token, self.profile.refresh_token)
        return True

    def login(
        self, username: str, password: str, user_id: str = ""
    ) -> Tuple[str, str, Dict[str, Any]]:
        """Exchange a password for a session. Returns (access, refresh, info).

        Guardian has shipped three shapes for this and a deployment may be any
        of them:

        * `/accounts/login` returning an `accessToken` outright (older builds)
        * `/accounts/login` returning a `refreshToken` to exchange (current)
        * `/accounts/loginByEmail`, which the Managed Guardian Service uses,
          where one email may address several accounts across tenants and one
          has to be chosen

        Trying the wrong one first is what makes a correct password look
        rejected, so the shape is chosen by the credential and then fallen back
        on rather than guessed once.
        """
        looks_like_email = "@" in username
        first_error: Optional[GuardianError] = None

        if not looks_like_email:
            try:
                return self._login_classic(username, password)
            except GuardianError as exc:
                if exc.status not in (401, 404):
                    raise
                first_error = exc

        try:
            return self._login_by_email(username, password, user_id)
        except GuardianError as exc:
            # A username-shaped credential that also failed the email route is
            # reported on the route it was actually meant for.
            if first_error and exc.status in (401, 404):
                raise first_error
            raise

    def _login_classic(self, username: str, password: str) -> Tuple[str, str, Dict[str, Any]]:
        data = self.request(
            "POST", "/accounts/login", {"username": username, "password": password}, auth=False
        ) or {}
        refresh = data.get("refreshToken") or ""
        if refresh:
            token = (
                self.request(
                    "POST", "/accounts/access-token", {"refreshToken": refresh}, auth=False
                )
                or {}
            ).get("accessToken") or ""
            if token:
                return token, refresh, _login_info(data, username)
        token = data.get("accessToken") or ""
        if token:
            return token, refresh, _login_info(data, username)
        raise GuardianError(
            "the login was accepted but no token came back",
            0,
            data,
            hint="the instance may be running a Guardian version this does not "
            "recognise; `gdn about` reports which one",
        )

    def _login_by_email(
        self, email: str, password: str, user_id: str = ""
    ) -> Tuple[str, str, Dict[str, Any]]:
        body: Dict[str, Any] = {"email": email, "password": password}
        if user_id:
            body["userId"] = user_id
        data = self.request("POST", "/accounts/loginByEmail", body, auth=False) or {}

        if not data.get("success"):
            # One email can address a tenant admin and a registry account in
            # different tenants. The server will not choose; it lists them.
            candidates = data.get("posibleUsers") or data.get("possibleUsers") or []
            people = [_candidate(entry) for entry in candidates]
            if len(people) == 1 and not user_id:
                return self._login_by_email(email, password, people[0]["userId"])
            if people:
                listing = "\n".join(
                    f"      {p['userId']}  {p['role']:<18} {p['username']}"
                    + (f"  [{p['tenant']}]" if p["tenant"] else "")
                    for p in people
                )
                raise GuardianError(
                    f"this email addresses {len(people)} accounts on this instance",
                    0,
                    data,
                    hint="choose one with --user-id:\n" + listing,
                    exit_code=2,
                )
            raise GuardianError(
                "the email or password was not accepted by this instance",
                401,
                data,
                hint="check the credentials",
            )

        login = data.get("login") or {}
        refresh = login.get("refreshToken") or data.get("refreshToken") or ""
        if not refresh:
            raise GuardianError("the login succeeded but returned no refresh token", 0, data)
        token = (
            self.request("POST", "/accounts/access-token", {"refreshToken": refresh}, auth=False)
            or {}
        ).get("accessToken") or ""
        if not token:
            raise GuardianError("the refresh token was not accepted for an access token", 0, data)
        return token, refresh, _login_info(login, login.get("username") or email)

    def session(self) -> Any:
        return self.request("GET", "/accounts/session")

    def about(self) -> Any:
        return self.request("GET", "/settings/about", auth=bool(self.token))

    def profile_info(self, username: Optional[str] = None) -> Any:
        who = username or self.profile.username
        if not who:
            raise UsageError(
                "no username on this profile",
                "run `gdn login`, or set GUARDIAN_USERNAME",
            )
        return self.request("GET", f"/profiles/{quote(who)}")

    def balance(self, username: Optional[str] = None) -> Any:
        who = username or self.profile.username
        return self.request("GET", f"/profiles/{quote(who)}/balance")

    def standard_registries(self) -> Any:
        return self.request("GET", "/accounts/standard-registries")

    # ---- schemas ---------------------------------------------------------

    def schemas(self, topic_id: Optional[str] = None, limit: Optional[int] = None) -> List[Any]:
        path = f"/schemas/{quote(topic_id)}" if topic_id else "/schemas"
        return self.paged(path, limit=limit)

    def schema(self, schema_id: str) -> Any:
        return self.request("GET", f"/schema/{quote(schema_id)}")

    def schema_tree(self, schema_id: str) -> Any:
        return self.request("GET", f"/schema/{quote(schema_id)}/tree")

    def schema_sample(self, schema_id: str) -> Any:
        """A ready-to-submit document skeleton for a schema.

        The fastest way to find out what a block will accept without reading
        the schema by hand.
        """
        return self.request("GET", f"/schema/{quote(schema_id)}/sample-payload")

    def schema_preview_xlsx(self, path: str) -> Any:
        return self.request(
            "POST",
            "/schemas/import/xlsx/preview",
            raw=read_file(path, "workbook"),
            content_type=BINARY,
            timeout=IMPORT_TIMEOUT,
        )

    def schema_import_xlsx(self, topic_id: str, path: str) -> Any:
        return self.request(
            "POST",
            f"/schemas/{quote(topic_id)}/import/xlsx",
            raw=read_file(path, "workbook"),
            content_type=BINARY,
            timeout=IMPORT_TIMEOUT,
        )

    def schema_export_xlsx(self, schema_id: str) -> Tuple[bytes, str]:
        return self.download(f"/schemas/{quote(schema_id)}/export/xlsx", timeout=IMPORT_TIMEOUT)

    def schema_template(self) -> Tuple[bytes, str]:
        """The empty import workbook, straight from the instance."""
        return self.download("/schemas/export/template")

    def schema_publish(self, schema_id: str, version: str) -> Any:
        return self.request(
            "PUT", f"/schemas/{quote(schema_id)}/publish", {"version": version},
            timeout=IMPORT_TIMEOUT,
        )

    def schema_delete(self, schema_id: str) -> Any:
        return self.request(
            "DELETE", f"/schemas/{quote(schema_id)}", timeout=IMPORT_TIMEOUT
        )

    # ---- policies --------------------------------------------------------

    def policies(self, limit: Optional[int] = None) -> List[Any]:
        return self.paged("/policies", limit=limit)

    def policy(self, policy_id: str) -> Any:
        return self.request("GET", f"/policies/{check_id(policy_id)}")

    def policy_create(self, name: str, description: str, roles: Optional[List[str]] = None) -> Any:
        """Create a draft policy and return the policy, not the catalogue.

        `POST /policies` answers with every policy the account owns. Handing
        that back leaves the caller to guess which one was just made.
        """
        created = self.request(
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
            timeout=IMPORT_TIMEOUT,
        )
        return _pick_created(created, name)

    def policy_update(self, policy_id: str, config: Dict[str, Any]) -> Any:
        return self.request(
            "PUT", f"/policies/{check_id(policy_id)}", config, timeout=IMPORT_TIMEOUT
        )

    def policy_import_file(self, path: str) -> Any:
        return self.request(
            "POST",
            "/policies/import/file",
            raw=read_file(path, "policy bundle"),
            content_type=BINARY,
            timeout=IMPORT_TIMEOUT,
        )

    def policy_import_xlsx(self, path: str) -> Any:
        return self.request(
            "POST",
            "/policies/import/xlsx",
            raw=read_file(path, "workbook"),
            content_type=BINARY,
            timeout=IMPORT_TIMEOUT,
        )

    def policy_import_message(self, message_id: str) -> Any:
        """Import a published policy from its Hedera message id."""
        return self.request(
            "POST", "/policies/import/message", {"messageId": message_id}, timeout=IMPORT_TIMEOUT
        )

    def policy_import_with_tools(self, path: str, tools: Dict[str, str]) -> Any:
        """Import a bundle, substituting the tools it references.

        A bundle names its tools by Hedera message id. When the importing
        instance does not hold the tool that id names, the import fails, and
        the fix is to point the reference at an equivalent tool published here.
        That mapping travels as a `metadata` part beside the bundle, so this
        route is multipart where the plain import route is a raw body.
        """
        blob = read_file(path, "policy bundle")
        body, content_type = multipart(
            [
                ("policyFile", os.path.basename(path), blob, "application/octet-stream"),
                ("metadata", "metadata.json", json.dumps({"tools": tools}).encode(), "application/json"),
            ]
        )
        return self.request(
            "POST",
            "/policies/import/file-metadata",
            raw=body,
            content_type=content_type,
            timeout=IMPORT_TIMEOUT,
        )

    def policy_import_preview(self, path: str) -> Any:
        return self.request(
            "POST",
            "/policies/import/file/preview",
            raw=read_file(path, "policy bundle"),
            content_type=BINARY,
            timeout=IMPORT_TIMEOUT,
        )

    def policy_validate(self, config: Dict[str, Any]) -> Any:
        return self.request("POST", "/policies/validate", config, timeout=IMPORT_TIMEOUT)

    def policy_delete(self, policy_id: str, wait: bool = True) -> Any:
        """Delete a draft policy.

        Guardian exposes only the asynchronous route, which answers with a task
        id straight away. Returning that id is not the same as the policy being
        gone, so the task is followed to its end.
        """
        # Deleting a policy also deletes every draft schema in its topic, one at
        # a time, so even handing back the task id can outlast the interactive
        # deadline on a methodology-sized policy.
        started = (
            self.request(
                "DELETE", f"/policies/push/{check_id(policy_id)}", timeout=IMPORT_TIMEOUT
            )
            or {}
        )
        if not wait:
            return started
        return {
            "deleted": self.wait_for_task(started.get("taskId", ""), timeout=IMPORT_TIMEOUT),
            "policyId": policy_id,
        }

    def policy_publish(self, policy_id: str, version: str, wait: bool = True) -> Any:
        started = (
            self.request(
                "PUT", f"/policies/push/{check_id(policy_id)}/publish", {"policyVersion": version}
            )
            or {}
        )
        if not wait:
            return started
        return self.wait_for_task(started.get("taskId", ""), timeout=1800)

    def policy_discontinue(self, policy_id: str, date: Optional[str] = None) -> Any:
        return self.request(
            "PUT", f"/policies/{check_id(policy_id)}/discontinue", {"date": date} if date else {}
        )

    def policy_export(self, policy_id: str) -> Tuple[bytes, str]:
        return self.download(
            f"/policies/{check_id(policy_id)}/export/file", timeout=IMPORT_TIMEOUT
        )

    def policy_export_xlsx(self, policy_id: str) -> Tuple[bytes, str]:
        return self.download(
            f"/policies/{check_id(policy_id)}/export/xlsx", timeout=IMPORT_TIMEOUT
        )

    def policy_export_message(self, policy_id: str) -> Any:
        return self.request("GET", f"/policies/{check_id(policy_id)}/export/message")

    def policy_documents(
        self, policy_id: str, doc_type: str = "VC", include: bool = False, limit: int = 100
    ) -> List[Any]:
        """Documents a policy has produced.

        `type` is not optional in practice: without it the route answers 500
        `Unknown type: undefined`, which reads like a server fault rather than
        a missing argument.
        """
        return self.paged(
            f"/policies/{check_id(policy_id)}/documents",
            params={"type": doc_type, "includeDocument": str(bool(include)).lower()},
            limit=limit,
        )

    def policy_navigation(self, policy_id: str) -> Any:
        return self.request("GET", f"/policies/{check_id(policy_id)}/navigation")

    def policy_groups(self, policy_id: str) -> Any:
        return self.request("GET", f"/policies/{check_id(policy_id)}/groups")

    def policy_tokens(self, policy_id: str) -> Any:
        return self.request("GET", f"/policies/{check_id(policy_id)}/tokens")

    def methodology_categories(self) -> Any:
        return self.request("GET", "/policies/methodologies/categories")

    # ---- blocks ----------------------------------------------------------

    def blocks_about(self) -> Any:
        """The catalogue of block types this instance knows.

        What each block is called, whether it takes a document, what events it
        emits. An agent writing a policy configuration needs this before it can
        write anything valid.
        """
        return self.request("GET", "/policies/blocks/about")

    def block_tree(self, policy_id: str) -> Any:
        return self.request("GET", f"/policies/{check_id(policy_id)}/blocks")

    def tag_block_map(self, policy_id: str) -> Any:
        """Every tag in the policy against its block id, in one call."""
        return self.request("GET", f"/policies/{check_id(policy_id)}/tag-block-map")

    def block_by_tag(self, policy_id: str, tag: str) -> Any:
        return self.request("GET", f"/policies/{check_id(policy_id)}/tag/{quote(tag)}")

    def block_state(self, policy_id: str, block_id: str) -> Any:
        return self.request("GET", f"/policies/{check_id(policy_id)}/blocks/{quote(block_id)}")

    def block_state_by_tag(self, policy_id: str, tag: str, retry: bool = True) -> Any:
        return self.request(
            "GET", f"/policies/{check_id(policy_id)}/tag/{quote(tag)}/blocks", retry=retry
        )

    def send_to_tag(self, policy_id: str, tag: str, document: Any) -> Any:
        return self.request(
            "POST",
            f"/policies/{check_id(policy_id)}/tag/{quote(tag)}/blocks",
            document,
            timeout=IMPORT_TIMEOUT,
        )

    def block_history(self, policy_id: str, tag: str) -> Any:
        return self.request(
            "GET", f"/policies/{check_id(policy_id)}/dry-run/block/{quote(tag)}/history"
        )

    def external_data(self, policy_id: str, tag: str, document: Any) -> Any:
        """Push measurement data in from outside the policy, as a device would."""
        return self.request(
            "POST",
            f"/external/{check_id(policy_id)}/{quote(tag)}",
            document,
            timeout=IMPORT_TIMEOUT,
        )

    # ---- dry run ---------------------------------------------------------

    def dry_run(self, policy_id: str) -> Any:
        return self.request(
            "PUT", f"/policies/{check_id(policy_id)}/dry-run", {}, timeout=IMPORT_TIMEOUT
        )

    def draft(self, policy_id: str) -> Any:
        return self.request(
            "PUT", f"/policies/{check_id(policy_id)}/draft", {}, timeout=IMPORT_TIMEOUT
        )

    def virtual_user(self, policy_id: str) -> Any:
        return self.request("POST", f"/policies/{check_id(policy_id)}/dry-run/user", {})

    def virtual_users(self, policy_id: str) -> Any:
        return self.request("GET", f"/policies/{check_id(policy_id)}/dry-run/users")

    def virtual_login(self, policy_id: str, did: str) -> Any:
        return self.request("POST", f"/policies/{check_id(policy_id)}/dry-run/login", {"did": did})

    def assign_group(self, policy_id: str, role: str) -> Any:
        """Put the current virtual user into a policy role."""
        return self.request(
            "POST", f"/policies/{check_id(policy_id)}/groups", {"role": role}
        )

    def artifacts(self, policy_id: str) -> Any:
        return self.request("GET", f"/policies/{check_id(policy_id)}/dry-run/artifacts")

    def transactions(self, policy_id: str) -> Any:
        return self.request("GET", f"/policies/{check_id(policy_id)}/dry-run/transactions")

    def dry_run_ipfs(self, policy_id: str) -> Any:
        return self.request("GET", f"/policies/{check_id(policy_id)}/dry-run/ipfs")

    def restart(self, policy_id: str) -> Any:
        return self.request(
            "POST", f"/policies/{check_id(policy_id)}/dry-run/restart", {}, timeout=IMPORT_TIMEOUT
        )

    # ---- savepoints ------------------------------------------------------

    def savepoints(self, policy_id: str) -> Any:
        return self.request("GET", f"/policies/{check_id(policy_id)}/savepoints")

    def savepoint_create(self, policy_id: str, name: str, path: Optional[List[str]] = None) -> Any:
        """Freeze the dry run's state so a later attempt can start from here.

        Both fields are required. Omitting the name gives 500 "Value for
        DryRunSavepoint.name is required", which reads like a server fault.
        `savepointPath` positions the savepoint in the branch tree; empty means
        the root.
        """
        return self.request(
            "POST",
            f"/policies/{check_id(policy_id)}/savepoints",
            {"name": name, "savepointPath": path or []},
            timeout=IMPORT_TIMEOUT,
        )

    def savepoint_restore(self, policy_id: str, savepoint_id: str) -> Any:
        return self.request(
            "PUT",
            f"/policies/{check_id(policy_id)}/savepoints/{quote(savepoint_id)}",
            {},
            timeout=IMPORT_TIMEOUT,
        )

    def savepoint_rename(self, policy_id: str, savepoint_id: str, name: str) -> Any:
        return self.request(
            "PATCH",
            f"/policies/{check_id(policy_id)}/savepoints/{quote(savepoint_id)}",
            {"name": name},
        )

    def savepoint_delete(self, policy_id: str, savepoint_ids: List[str], force: bool = False) -> Any:
        return self.request(
            "POST",
            f"/policies/{check_id(policy_id)}/savepoints/delete",
            {"savepointIds": savepoint_ids, "skipCurrentSavepointGuard": force},
        )

    # ---- recording and replay -------------------------------------------

    def record_status(self, policy_id: str) -> Any:
        return self.request("GET", f"/record/{check_id(policy_id)}/status")

    def record_start(self, policy_id: str) -> Any:
        return self.request("POST", f"/record/{check_id(policy_id)}/recording/start", {})

    def record_stop(self, policy_id: str) -> Tuple[bytes, str]:
        """Stop recording and take the result. The body is a zip, not JSON."""
        status, headers, payload = self.open_raw(
            "POST",
            f"/record/{check_id(policy_id)}/recording/stop",
            b"{}",
            "application/json",
            True,
            None,
            IMPORT_TIMEOUT,
            accept="*/*",
        )
        if status >= 400:
            raise self.error(status, headers, payload, decode(payload, headers), "/record/stop")
        return payload, "recording.record"

    def record_actions(self, policy_id: str) -> Any:
        return self.request("GET", f"/record/{check_id(policy_id)}/recording/actions")

    def replay_start(self, policy_id: str, path: str) -> Any:
        return self.request(
            "POST",
            f"/record/{check_id(policy_id)}/running/start",
            raw=read_file(path, "recording"),
            content_type=BINARY,
            timeout=IMPORT_TIMEOUT,
        )

    def replay_stop(self, policy_id: str) -> Any:
        return self.request("POST", f"/record/{check_id(policy_id)}/running/stop", {})

    def replay_results(self, policy_id: str) -> Any:
        return self.request("GET", f"/record/{check_id(policy_id)}/running/results")

    def replay_details(self, policy_id: str) -> Any:
        return self.request("GET", f"/record/{check_id(policy_id)}/running/details")

    def replay_fast_forward(self, policy_id: str) -> Any:
        return self.request("POST", f"/record/{check_id(policy_id)}/running/fast-forward", {})

    def replay_retry(self, policy_id: str) -> Any:
        return self.request("POST", f"/record/{check_id(policy_id)}/running/retry", {})

    def replay_skip(self, policy_id: str) -> Any:
        return self.request("POST", f"/record/{check_id(policy_id)}/running/skip", {})

    # ---- recorded tests --------------------------------------------------

    def tests(self, policy_id: str) -> Any:
        policy = self.policy(policy_id) or {}
        return policy.get("tests") or []

    def test_add(self, policy_id: str, path: str) -> Any:
        """Attach a recording as a replayable test.

        This route and the artifact upload are the only two that take real
        multipart form data; every other upload route rejects it with 422. The
        field name here is `tests`.
        """
        blob = read_file(path, "recording")
        body, content_type = multipart_body(
            "tests", os.path.basename(path), blob, "application/zip"
        )
        return self.request(
            "POST",
            f"/policies/{check_id(policy_id)}/test",
            raw=body,
            content_type=content_type,
            timeout=IMPORT_TIMEOUT,
        )

    def test_start(self, policy_id: str, test_id: str) -> Any:
        return self.request(
            "POST", f"/policies/{check_id(policy_id)}/test/{quote(test_id)}/start", {}
        )

    def test_stop(self, policy_id: str, test_id: str) -> Any:
        return self.request(
            "POST", f"/policies/{check_id(policy_id)}/test/{quote(test_id)}/stop", {}
        )

    def test_delete(self, policy_id: str, test_id: str) -> Any:
        return self.request("DELETE", f"/policies/{check_id(policy_id)}/test/{quote(test_id)}")

    def test_details(self, policy_id: str, test_id: str) -> Any:
        return self.request(
            "GET", f"/policies/{check_id(policy_id)}/test/{quote(test_id)}/details"
        )

    # ---- tools and modules ----------------------------------------------

    def tools(self, limit: Optional[int] = None) -> List[Any]:
        return self.paged("/tools", limit=limit)

    def tool(self, tool_id: str) -> Any:
        return self.request("GET", f"/tools/{check_id(tool_id, 'tool')}")

    def tool_import_file(self, path: str) -> Any:
        return self.request(
            "POST",
            "/tools/import/file",
            raw=read_file(path, "tool bundle"),
            content_type=BINARY,
            timeout=IMPORT_TIMEOUT,
        )

    def tool_export(self, tool_id: str) -> Tuple[bytes, str]:
        return self.download(
            f"/tools/{check_id(tool_id, 'tool')}/export/file", timeout=IMPORT_TIMEOUT
        )

    def tool_validate(self, config: Dict[str, Any]) -> Any:
        return self.request("POST", "/tools/validate", config, timeout=IMPORT_TIMEOUT)

    def tool_check(self, message_id: str) -> bool:
        """Is the tool behind this Hedera message id usable on this instance?"""
        return bool(self.request("GET", f"/tools/check/{quote(message_id)}"))

    def tool_preview_message(self, message_id: str) -> Any:
        return self.request(
            "POST",
            "/tools/import/message/preview",
            {"messageId": message_id},
            timeout=IMPORT_TIMEOUT,
        )

    def tool_import_message(self, message_id: str) -> Any:
        return self.request(
            "POST", "/tools/import/message", {"messageId": message_id}, timeout=IMPORT_TIMEOUT
        )

    def modules(self, limit: Optional[int] = None) -> List[Any]:
        return self.paged("/modules", limit=limit)

    def module(self, uuid: str) -> Any:
        return self.request("GET", f"/modules/{quote(uuid)}")

    def module_import_file(self, path: str) -> Any:
        return self.request(
            "POST",
            "/modules/import/file",
            raw=read_file(path, "module bundle"),
            content_type=BINARY,
            timeout=IMPORT_TIMEOUT,
        )

    def module_export(self, uuid: str) -> Tuple[bytes, str]:
        return self.download(f"/modules/{quote(uuid)}/export/file", timeout=IMPORT_TIMEOUT)

    def module_validate(self, config: Dict[str, Any]) -> Any:
        return self.request("POST", "/modules/validate", config, timeout=IMPORT_TIMEOUT)

    # ---- policy artifacts (lookup tables and attachments) ----------------

    def policy_artifacts(self, policy_id: Optional[str] = None) -> List[Any]:
        return self.paged("/artifacts", params={"policyId": policy_id} if policy_id else None)

    def artifact_upload(self, parent_id: str, path: str) -> Any:
        """Attach a file to a policy or tool.

        This is the one upload route that genuinely takes multipart form data,
        under the field name `artifacts`. Every other upload route wants a raw
        body — sending multipart to those gives 422 "File in body is empty".
        """
        blob = read_file(path, "artifact")
        name = os.path.basename(path)
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        body, content_type = multipart_body("artifacts", name, blob, ctype)
        return self.request(
            "POST",
            f"/artifacts/{check_id(parent_id, 'parent')}",
            raw=body,
            content_type=content_type,
            timeout=IMPORT_TIMEOUT,
        )

    def artifact_delete(self, artifact_id: str) -> Any:
        return self.request("DELETE", f"/artifacts/{check_id(artifact_id, 'artifact')}")

    # ---- tokens ----------------------------------------------------------

    def tokens(self, limit: Optional[int] = None) -> List[Any]:
        return self.paged("/tokens", limit=limit)

    # Not `token()`: `self.token` is the access token, set on every authenticated
    # client, and an instance attribute shadows a same-named method -- so calling
    # it raised "'str' object is not callable" instead of fetching anything.
    def token_info(self, token_id: str) -> Any:
        return self.request("GET", f"/tokens/{quote(token_id)}")

    def token_create(self, spec: Dict[str, Any], wait: bool = True) -> Any:
        started = self.request("POST", "/tokens/push", spec, timeout=IMPORT_TIMEOUT) or {}
        if not wait:
            return started
        return self.wait_for_task(started.get("taskId", ""), timeout=600)

    # ---- tasks -----------------------------------------------------------

    def task(self, task_id: str) -> Any:
        return self.request("GET", f"/tasks/{quote(task_id)}")

    # ---- trust chains ----------------------------------------------------

    def trust_chains(self, limit: Optional[int] = None) -> List[Any]:
        return self.paged("/trust-chains", limit=limit)

    def trust_chain(self, hash_or_id: str) -> Any:
        return self.request("GET", f"/trust-chains/{quote(hash_or_id)}")


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


def _login_info(data: Dict[str, Any], username: str) -> Dict[str, Any]:
    return {
        "username": data.get("username") or username,
        "role": data.get("role", ""),
        "did": data.get("did", ""),
    }


def _candidate(entry: Dict[str, Any]) -> Dict[str, str]:
    user = entry.get("user") or entry
    tenant = entry.get("tenant") or {}
    return {
        "userId": user.get("id") or user.get("_id") or "",
        "username": user.get("username", ""),
        "role": user.get("role", ""),
        "tenant": (tenant or {}).get("name", ""),
    }


def _pick_created(response: Any, name: str) -> Any:
    """Find the policy just created in the list the route hands back."""
    if isinstance(response, dict):
        return response
    if not isinstance(response, list):
        return response
    matches = [p for p in response if isinstance(p, dict) and p.get("name") == name]
    if matches:
        # Several policies can share a name; the newest is the one just made.
        return max(matches, key=lambda p: str(p.get("createDate") or ""))
    raise GuardianError(
        f"the policy {name!r} was not in the list the server returned after creating it",
        0,
        response,
        hint="it may still have been created; check `gdn policy list`",
    )
