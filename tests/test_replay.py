"""Tests for the trace parser and the capped retry loop."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tracereplay.replay import ResultStore, replay_many, replay_one
from tracereplay.trace import TraceError, load_traces, parse_line


def trace_line(trace_id: str = "t-1", attempt: int = 1) -> str:
    return json.dumps(
        {
            "trace_id": trace_id,
            "method": "post",
            "url": "https://api.internal/orders",
            "headers": {"content-type": "application/json"},
            "body": "{\"id\": 7}",
            "attempt": attempt,
        }
    )


class ParseLineTest(unittest.TestCase):
    def test_reads_core_fields(self) -> None:
        request = parse_line(trace_line(), 1)
        self.assertEqual(request.trace_id, "t-1")
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.attempt, 1)
        self.assertEqual(request.headers["content-type"], "application/json")

    def test_rejects_missing_url(self) -> None:
        payload = json.loads(trace_line())
        payload.pop("url")
        with self.assertRaises(TraceError):
            parse_line(json.dumps(payload), 4)

    def test_rejects_zero_attempt(self) -> None:
        with self.assertRaises(TraceError):
            parse_line(trace_line(attempt=0), 2)

    def test_rejects_non_object_line(self) -> None:
        with self.assertRaises(TraceError):
            parse_line("[1, 2]", 3)


class LoadTracesTest(unittest.TestCase):
    def test_skips_broken_lines_and_keeps_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "failures.jsonl"
            path.write_text(
                "\n".join([trace_line("a"), "{not json", trace_line("b")]) + "\n",
                encoding="utf-8",
            )
            requests, problems = load_traces(path)
        self.assertEqual([request.trace_id for request in requests], ["a", "b"])
        self.assertEqual(len(problems), 1)
        self.assertIn("line 2", problems[0])


class ReplayOneTest(unittest.TestCase):
    def setUp(self) -> None:
        self.request = parse_line(trace_line(), 1)

    def test_success_on_first_attempt(self) -> None:
        outcome = replay_one(self.request, lambda _req: 204, max_retries=2)
        self.assertTrue(outcome.ok)
        self.assertEqual(outcome.attempts, 1)

    def test_retries_until_cap(self) -> None:
        outcome = replay_one(self.request, lambda _req: 503, max_retries=2)
        self.assertFalse(outcome.ok)
        self.assertEqual(outcome.attempts, 3)
        self.assertEqual(outcome.error, "http 503")

    def test_recovers_after_one_failure(self) -> None:
        codes = iter([500, 200])
        outcome = replay_one(self.request, lambda _req: next(codes), max_retries=2)
        self.assertTrue(outcome.ok)
        self.assertEqual(outcome.attempts, 2)

    def test_transport_exception_is_reported(self) -> None:
        def boom(_req: object) -> int:
            raise TimeoutError("socket closed")

        outcome = replay_one(self.request, boom, max_retries=1)
        self.assertFalse(outcome.ok)
        self.assertEqual(outcome.attempts, 2)
        self.assertIn("TimeoutError", outcome.error or "")

    def test_negative_retries_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            replay_one(self.request, lambda _req: 200, max_retries=-1)


class ReplayManyTest(unittest.TestCase):
    def test_records_outcomes_in_store(self) -> None:
        requests = [parse_line(trace_line("a"), 1), parse_line(trace_line("b"), 1)]
        with tempfile.TemporaryDirectory() as tmp:
            store = ResultStore(Path(tmp) / "results.sqlite3")
            try:
                outcomes = replay_many(requests, lambda _req: 200, store=store)
                counts = store.counts()
            finally:
                store.close()
        self.assertEqual(len(outcomes), 2)
        self.assertEqual(counts[True], 2)


if __name__ == "__main__":
    unittest.main()
