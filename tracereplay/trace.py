"""Parsing and validation for JSONL trace files."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class TraceError(ValueError):
    """Raised when a log line cannot be turned into a request."""


@dataclass(frozen=True)
class TraceRequest:
    """One HTTP request captured in a failure log."""

    trace_id: str
    method: str
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    body: str | None = None
    attempt: int = 1

    def key(self) -> str:
        return f"{self.trace_id}:{self.attempt}"


def _require_str(payload: dict[str, Any], name: str) -> str:
    value = payload.get(name)
    if not isinstance(value, str) or not value.strip():
        raise TraceError(f"field {name!r} must be a non-empty string")
    return value.strip()


def parse_line(line: str, lineno: int = 0) -> TraceRequest:
    """Turn a single JSONL line into a TraceRequest."""
    try:
        payload = json.loads(line)
    except json.JSONDecodeError as exc:
        raise TraceError(f"line {lineno}: invalid json ({exc.msg})") from exc
    if not isinstance(payload, dict):
        raise TraceError(f"line {lineno}: expected a json object")

    headers = payload.get("headers") or {}
    if not isinstance(headers, dict):
        raise TraceError(f"line {lineno}: headers must be an object")

    body = payload.get("body")
    if body is not None and not isinstance(body, str):
        raise TraceError(f"line {lineno}: body must be a string")

    attempt = payload.get("attempt", 1)
    if not isinstance(attempt, int) or isinstance(attempt, bool) or attempt < 1:
        raise TraceError(f"line {lineno}: attempt must be a positive integer")

    return TraceRequest(
        trace_id=_require_str(payload, "trace_id"),
        method=_require_str(payload, "method").upper(),
        url=_require_str(payload, "url"),
        headers={str(key): str(value) for key, value in headers.items()},
        body=body,
        attempt=attempt,
    )


def load_traces(path: Path) -> tuple[list[TraceRequest], list[str]]:
    """Return parsed requests plus one message per skipped line."""
    requests: list[TraceRequest] = []
    problems: list[str] = []
    with path.open("r", encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                requests.append(parse_line(stripped, lineno))
            except TraceError as exc:
                problems.append(str(exc))
    return requests, problems
