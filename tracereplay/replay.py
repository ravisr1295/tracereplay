"""Retry loop and result storage for replayed traces."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from .trace import TraceRequest

Transport = Callable[[TraceRequest], int]

SCHEMA = """
CREATE TABLE IF NOT EXISTS replay_results (
    trace_id TEXT NOT NULL PRIMARY KEY,
    attempts INTEGER NOT NULL,
    status INTEGER,
    ok INTEGER NOT NULL,
    error TEXT
)
"""


@dataclass(frozen=True)
class Outcome:
    """What happened when one trace was replayed."""

    trace_id: str
    attempts: int
    status: int | None
    ok: bool
    error: str | None = None


def replay_one(
    request: TraceRequest,
    transport: Transport,
    max_retries: int = 2,
    sleep: float = 0.0,
) -> Outcome:
    """Send one request, retrying at most max_retries extra times."""
    if max_retries < 0:
        raise ValueError("max_retries must be zero or greater")

    attempts = 0
    status: int | None = None
    last_error: str | None = None

    for attempt in range(1, max_retries + 2):
        attempts = attempt
        try:
            status = transport(request)
        except Exception as exc:  # transport failures are data, not crashes
            last_error = f"{type(exc).__name__}: {exc}"
        else:
            if 200 <= status < 400:
                return Outcome(request.trace_id, attempts, status, True, None)
            last_error = f"http {status}"
        if sleep:
            time.sleep(sleep)

    return Outcome(request.trace_id, attempts, status, False, last_error)


def replay_many(
    requests: Iterable[TraceRequest],
    transport: Transport,
    max_retries: int = 2,
    sleep: float = 0.0,
    store: "ResultStore | None" = None,
) -> list[Outcome]:
    """Replay every request in order, optionally recording each outcome."""
    outcomes: list[Outcome] = []
    for request in requests:
        outcome = replay_one(request, transport, max_retries=max_retries, sleep=sleep)
        outcomes.append(outcome)
        if store is not None:
            store.record(outcome)
    return outcomes


class ResultStore:
    """Small sqlite wrapper keyed by trace id."""

    def __init__(self, path: Path | str) -> None:
        self._conn = sqlite3.connect(str(path))
        self._conn.execute(SCHEMA)
        self._conn.commit()

    def record(self, outcome: Outcome) -> None:
        self._conn.execute(
            "INSERT INTO replay_results (trace_id, attempts, status, ok, error)"
            " VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(trace_id) DO UPDATE SET attempts=excluded.attempts,"
            " status=excluded.status, ok=excluded.ok, error=excluded.error",
            (
                outcome.trace_id,
                outcome.attempts,
                outcome.status,
                int(outcome.ok),
                outcome.error,
            ),
        )
        self._conn.commit()

    def counts(self) -> dict[bool, int]:
        rows = self._conn.execute(
            "SELECT ok, COUNT(*) FROM replay_results GROUP BY ok"
        ).fetchall()
        return {bool(ok): count for ok, count in rows}

    def close(self) -> None:
        self._conn.close()
