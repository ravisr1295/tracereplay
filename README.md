# tracereplay

Replay failed HTTP traces from a JSONL log with capped retries. Every line in
the log is one request; the replayer tries it, retries while the status is not
2xx or 3xx, and stores each outcome in sqlite.

    python -m tracereplay.cli failures.jsonl --max-retries 2

Run the tests with `python -m unittest discover -s tests`.

Requires Python 3.10+ and the standard library only.
