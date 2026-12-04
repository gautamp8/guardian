"""The one exception type `gdn` raises, and the rules for turning a failed
request into a sentence someone can act on.

A caller — usually an agent — needs three things from a failure: what went
wrong, whether retrying would help, and what to do next. `GuardianError`
carries all three. `hint` is the next action, and it is what separates a
usable error from a stack trace.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

# Exit codes. A caller must be able to branch without reading the message.
EXIT_OK = 0
EXIT_FAILED = 1  # the server refused, or the operation genuinely failed
EXIT_USAGE = 2  # the caller made a mistake, or is not authenticated
EXIT_UNAVAILABLE = 3  # the instance could not be reached at all


class GuardianError(RuntimeError):
    """A request that did not produce a usable answer.

    `status` is the HTTP status, or 0 when the request never got one.
    `hint` is the next action, and is printed after the message.
    """

    def __init__(
        self,
        message: str,
        status: int = 0,
        body: Any = None,
        hint: str = "",
        exit_code: Optional[int] = None,
    ):
        super().__init__(message)
        self.status = status
        self.body = body
        self.hint = hint
        self._exit_code = exit_code

    @property
    def exit_code(self) -> int:
        if self._exit_code is not None:
            return self._exit_code
        if self.status in (401, 403):
            # The caller is not who it needs to be. Retrying unchanged will not
            # help; authenticating will.
            return EXIT_USAGE
        # Status 0 means no HTTP status was obtained, which covers both an
        # unreachable instance and an answer that made no sense. Only the
        # transport knows which, and it says so by passing exit_code, so the
        # default here is the ordinary failure rather than the alarming one.
        return EXIT_FAILED

    def render(self) -> str:
        return f"{self}\n  → {self.hint}" if self.hint else str(self)


class UsageError(GuardianError):
    """The caller made a mistake that never reached the network."""

    def __init__(self, message: str, hint: str = ""):
        super().__init__(message, 0, None, hint, EXIT_USAGE)


# --------------------------------------------------------------------------
# turning a response body into a message
# --------------------------------------------------------------------------

_HTML = re.compile(rb"^\s*(<!DOCTYPE|<html|<HTML|<\?xml)", re.IGNORECASE)
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


def looks_like_html(payload: bytes) -> bool:
    return bool(_HTML.match(payload or b""))


def html_summary(text: str) -> str:
    """Reduce an error page to its title, so a 502 does not paste a stylesheet
    into the terminal."""
    match = _TITLE.search(text or "")
    if match:
        return " ".join(match.group(1).split())[:120]
    stripped = " ".join(re.sub(r"<[^>]+>", " ", text or "").split())
    return stripped[:120] or "an HTML page with no title"


_EMBEDDED_JSON = re.compile(r"\{.*\}", re.DOTALL)


def schema_validation_detail(text: str) -> str:
    """Render Guardian's schema-validation refusal as one line per bad field.

    Guardian answers a rejected document with the whole ajv report embedded in
    `message` as text: `Error: {"type":"JSON_SCHEMA_VALIDATION_ERROR",
    "details":[...]}`. Truncated to fit an error line it named the first field
    and dropped the rest, so a caller fixed one field per round trip. The paths
    are the entire actionable content of that answer, so all of them are kept.
    """
    match = _EMBEDDED_JSON.search(text or "")
    if not match:
        return ""
    blob = match.group(0)
    # The report is often followed by other text; shrink to the longest prefix
    # that parses.
    report = None
    for end in range(len(blob), 1, -1):
        try:
            report = json.loads(blob[:end])
            break
        except ValueError:
            continue
    return _schema_report_detail(report)


def _schema_report_detail(report: Any) -> str:
    if not isinstance(report, dict) or report.get("type") != "JSON_SCHEMA_VALIDATION_ERROR":
        return ""
    details = report.get("details")
    if not isinstance(details, list) or not details:
        return ""
    lines = []
    for entry in details:
        if not isinstance(entry, dict):
            continue
        where = entry.get("instancePath") or "<document root>"
        why = entry.get("message") or entry.get("keyword") or "is invalid"
        params = entry.get("params")
        if isinstance(params, dict) and params.get("missingProperty"):
            why = f"missing required property '{params['missingProperty']}'"
        lines.append(f"{where}: {why}")
    seen, unique = set(), []
    for line in lines:
        if line not in seen:
            seen.add(line)
            unique.append(line)
    head = f"the document does not match the block's schema ({len(unique)} problem"
    head += "s)" if len(unique) != 1 else ")"
    return head + "\n" + "\n".join("    - " + line for line in unique)


VALIDATOR_REFUSAL = "the block's document validator refused the document"


def validator_refusal_detail(data: Any) -> str:
    """Render a documentValidatorBlock refusal as one line per failing condition.

    Guardian 3.7.1 answers it as `{"statusCode": 422, "message": "Error:
    Validation failed: Checked 10 conditions across 2 sources:", "data":
    {"type": "DOCUMENT_VALIDATOR_BLOCK_ERROR", "summary": ..., "conditions":
    [{"label", "hint", "matched", "total"}]}}` (block-error.interface.ts). The
    message ends in a colon because the list it introduces is in `data`; printing
    only the message, as gdn did, left the caller with the count and none of the
    conditions (VM0048, 28 Nov 2026). The summary's "Checked N" counts the
    conditions that FAILED, not all of them.

    A source validation passes when one source document satisfies every
    condition. A condition that matched no source is the one to fix, so those
    come first; "matched 1 of 2" means that source passed this condition and
    failed another. Guardian's labels drop the path ("startDate" can be three
    different fields), so repeated identical lines are counted, not hidden.
    """
    if not isinstance(data, dict) or data.get("type") != "DOCUMENT_VALIDATOR_BLOCK_ERROR":
        return ""
    summary = " ".join(str(data.get("summary") or "").split()).rstrip(":")
    conditions = [c for c in (data.get("conditions") or []) if isinstance(c, dict)]
    if not conditions:
        # "No source documents matched filter(s): ..." -- the reason is the summary
        return f"{VALIDATOR_REFUSAL}: {summary or 'no reason given'}"
    total = max((c.get("total") or 0) for c in conditions)
    head = (f"{VALIDATOR_REFUSAL}: {len(conditions)} condition"
            f"{'s' if len(conditions) != 1 else ''} failed across {total} source document"
            f"{'s' if total != 1 else ''}")
    counts: Dict[str, int] = {}
    order: List[Tuple[int, int, str]] = []
    for i, c in enumerate(conditions):
        label = c.get("label") or "condition"
        hint = c.get("hint") or "failed"
        matched, of = c.get("matched"), c.get("total")
        line = f"{label}: {hint}"
        if isinstance(matched, int) and isinstance(of, int):
            line += f" (matched {matched} of {of})"
        if line not in counts:
            order.append((matched if isinstance(matched, int) else 0, i, line))
        counts[line] = counts.get(line, 0) + 1
    order.sort(key=lambda t: (t[0], t[1]))
    lines = [line + (f" x{counts[line]}" if counts[line] > 1 else "") for _, _, line in order]
    return head + "\n" + "\n".join("    - " + line for line in lines)


def detail_of(parsed: Any) -> str:
    """Pull the human part out of whatever the server sent.

    Guardian answers with `{"message": "..."}`, NestJS validation answers with
    `{"message": ["a", "b"]}`, and the worker answers with
    `{"error": {"message": "..."}}`. All three reach a caller as one string.
    A block refusal carries its structured reason in `data` beside the message;
    that reason wins over the message, which only introduces it.
    """
    if parsed is None:
        return ""
    if isinstance(parsed, str):
        return " ".join(parsed.split())[:400]
    if isinstance(parsed, list):
        return "; ".join(str(x) for x in parsed)[:400]
    if not isinstance(parsed, dict):
        return str(parsed)[:400]

    data = parsed.get("data")
    structured = validator_refusal_detail(data) or _schema_report_detail(data)
    if structured:
        return structured

    message = parsed.get("message")
    if isinstance(message, list):
        return "; ".join(str(m) for m in message)[:400]
    if isinstance(message, dict):
        return detail_of(message)
    if isinstance(message, str) and message:
        schema_detail = schema_validation_detail(message)
        if schema_detail:
            return schema_detail
        return message[:400]

    error = parsed.get("error")
    if isinstance(error, dict):
        inner = detail_of(error)
        if inner:
            return inner
    if isinstance(error, str) and error:
        return error[:400]

    return json.dumps(parsed, default=str)[:400]
