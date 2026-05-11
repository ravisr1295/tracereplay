"""Command line entry point for tracereplay."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .replay import Outcome, ResultStore, replay_many
from .trace import TraceRequest, load_traces


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tracereplay",
        description="Replay failed HTTP traces from a JSONL log with capped retries.",
    )
    parser.add_argument("logfile", type=Path, help="JSONL file with one trace per line")
    parser.add_argument(
        "--max-retries",
        type=int,
        default=2,
        metavar="N",
        help="extra attempts after the first try (default: 2)",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=Path("tracereplay.sqlite3"),
        help="sqlite file used to persist per-trace outcomes",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="parse and count traces without sending requests",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the summary as a single JSON object",
    )
    return parser


def offline_transport(request: TraceRequest) -> int:
    """Stand-in transport: nothing is sent, every trace reports 503."""
    return 503


def summarise(outcomes: list[Outcome]) -> dict[str, int]:
    replayed = sum(1 for outcome in outcomes if outcome.ok)
    return {
        "total": len(outcomes),
        "replayed": replayed,
        "failed": len(outcomes) - replayed,
        "attempts": sum(outcome.attempts for outcome in outcomes),
    }


def _emit(summary: dict[str, int], as_json: bool) -> int:
    if as_json:
        print(json.dumps(summary, sort_keys=True))
    else:
        for key in ("total", "replayed", "failed", "attempts", "skipped"):
            if key in summary:
                print(f"{key}: {summary[key]}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.max_retries < 0:
        parser.error("--max-retries must be zero or greater")
    if not args.logfile.is_file():
        parser.error(f"no such file: {args.logfile}")

    requests, problems = load_traces(args.logfile)
    for problem in problems:
        print(f"skipped {problem}", file=sys.stderr)

    if args.dry_run:
        summary = {
            "total": len(requests),
            "replayed": 0,
            "failed": 0,
            "attempts": 0,
            "skipped": len(problems),
        }
        return _emit(summary, args.json)

    store = ResultStore(args.db)
    try:
        outcomes = replay_many(
            requests,
            offline_transport,
            max_retries=args.max_retries,
            store=store,
        )
        counts = store.counts()
    finally:
        store.close()

    summary = summarise(outcomes)
    summary["skipped"] = len(problems)
    summary["stored_ok"] = counts.get(True, 0)
    summary["stored_failed"] = counts.get(False, 0)
    _emit(summary, args.json)
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
