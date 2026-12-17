# tracereplay

Replay failed HTTP traces from a JSONL log with capped retries. Every line in
the log is one request; the replayer tries it, retries while the status is not
2xx or 3xx, and stores each outcome in sqlite.

    python -m tracereplay.cli failures.jsonl --max-retries 2

`--max-retries` counts extra attempts after the first try, so the example above
allows three attempts per trace. Use `--dry-run` to count what would be
replayed, `--db results.sqlite3` to pick the store, and `--json` for machine
readable output. Lines that fail to parse are reported on stderr and skipped.

Run the tests with `python -m unittest discover -s tests`.

Requires Python 3.10+ and the standard library only.
