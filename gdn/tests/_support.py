"""Shared helpers for the offline tests: an isolated config directory, fake tokens,
and a fake HTTP opener. Nothing here opens a socket."""

from __future__ import annotations

import base64
import contextlib
import email.message
import io
import json
import os
import sys
import tempfile
import time
import urllib.error
from typing import Any, Dict, Iterator, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from gdn import config  # noqa: E402

# Every variable gdn reads. Each test starts with none of them set, so a developer's
# own GUARDIAN_TOKEN or GUARDIAN_PROFILE cannot leak into a result.
GDN_ENV = (
    "GUARDIAN_URL", "GUARDIAN_USERNAME", "GUARDIAN_PASSWORD", "GUARDIAN_TOKEN",
    "GUARDIAN_REFRESH_TOKEN", "GUARDIAN_PROFILE", "GUARDIAN_CONFIG_DIR",
    "GUARDIAN_DEFAULT_URL", "GDN_TRACE",
)


@contextlib.contextmanager
def isolated(env: Optional[Dict[str, str]] = None) -> Iterator[str]:
    """Point gdn's config at an empty temporary directory, with a clean environment."""
    saved_paths = (config.CONFIG_DIR, config.CONFIG_PATH, config.CREDENTIALS_PATH, config.DEFAULT_URL)
    saved_env = {k: os.environ.get(k) for k in GDN_ENV}
    with tempfile.TemporaryDirectory() as tmp:
        config.CONFIG_DIR = tmp
        config.CONFIG_PATH = os.path.join(tmp, "config.json")
        config.CREDENTIALS_PATH = os.path.join(tmp, "credentials.json")
        config.DEFAULT_URL = config.MGS_URL
        for key in GDN_ENV:
            os.environ.pop(key, None)
        os.environ.update(env or {})
        try:
            yield tmp
        finally:
            config.CONFIG_DIR, config.CONFIG_PATH, config.CREDENTIALS_PATH, config.DEFAULT_URL = saved_paths
            for key, value in saved_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def jwt(claims: Dict[str, Any]) -> str:
    """An unsigned JWT carrying `claims`; gdn reads expiry locally and never checks a signature."""
    def part(obj: Dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    return f"{part({'alg': 'none'})}.{part(claims)}.sig"


def expiring_in(seconds: float, millis: bool = False) -> str:
    """A token that expires `seconds` from now, as Guardian (`expireAt`, ms) or as standard `exp`."""
    at = time.time() + seconds
    return jwt({"expireAt": int(at * 1000)} if millis else {"exp": int(at)})


def read_json(path: str) -> Any:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def run_main(argv: List[str], stdin: Optional[io.StringIO] = None) -> Tuple[int, str, str]:
    """Run `gdn <argv>` in-process and return (exit code, stdout, stderr)."""
    from gdn import cli

    out, err = io.StringIO(), io.StringIO()
    saved_stdin = sys.stdin
    sys.stdin = stdin if stdin is not None else io.StringIO("")
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv)
    finally:
        sys.stdin = saved_stdin
    return code, out.getvalue(), err.getvalue()


class FakeResponse:
    def __init__(self, status: int, body: bytes, headers: Dict[str, str]):
        self.status = status
        self._body = body
        self.headers = _headers(headers)

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: Any) -> None:
        return None


def _headers(values: Dict[str, str]) -> email.message.Message:
    msg = email.message.Message()
    for key, value in values.items():
        msg[key] = value
    return msg


class FakeOpener:
    """Stands in for urllib's opener. Each queued answer is (status, body, headers) or an
    exception to raise; every request is recorded as (method, url, headers, body)."""

    def __init__(self, answers: List[Any]):
        self.answers = list(answers)
        self.requests: List[Tuple[str, str, Dict[str, str], Optional[bytes]]] = []

    def open(self, req: Any, timeout: Optional[float] = None) -> FakeResponse:
        self.requests.append((req.get_method(), req.full_url, dict(req.header_items()), req.data))
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        status, body, headers = answer
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
            headers = {"Content-Type": "application/json", **(headers or {})}
        if status >= 400:
            raise urllib.error.HTTPError(req.full_url, status, "error", _headers(headers or {}), io.BytesIO(body))
        return FakeResponse(status, body, headers or {})
