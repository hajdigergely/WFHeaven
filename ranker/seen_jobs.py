"""Remember which jobs have already been picked, so no pick repeats.

The memory is a small JSON file that holds only SHA-256 hashes of picked job
IDs and the date each was first picked. It holds no titles, links, or other
job data, because the daily workflow keeps it in the GitHub Actions cache,
which anyone who can open a pull request can read (ADR 0006).

File format:

    {"version": 1, "seen": {"<sha256 of job id>": "2026-12-05", ...}}

Hashes older than KEEP_DAYS are dropped each time the file is loaded.

The ranker only reads the memory. To add a day's picks after the email has
been sent, run:

    python ranker/seen_jobs.py --seen data/seen-jobs.json --picks data/picks.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, timedelta
from pathlib import Path

KEEP_DAYS = 60
FORMAT_VERSION = 1


def job_hash(job_id: str) -> str:
    """The SHA-256 hash of a job ID, as 64 hexadecimal characters."""
    return hashlib.sha256(job_id.encode("utf-8")).hexdigest()


def load_seen(path: Path, today: date, keep_days: int = KEEP_DAYS) -> dict[str, str]:
    """Read the memory and drop hashes older than keep_days.

    A missing or unreadable file gives an empty memory. Losing the memory only
    means some jobs may be picked again, so it's never an error (ADR 0006).
    """
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        seen = data["seen"]
        oldest = today - timedelta(days=keep_days)
        return {h: d for h, d in seen.items() if date.fromisoformat(d) >= oldest}
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"Can't read {path} ({error}). Starting with an empty memory.", file=sys.stderr)
        return {}


def remember(seen: dict[str, str], job_ids, today: date) -> int:
    """Add new picks to the memory. Returns how many were new."""
    added = 0
    for job_id in job_ids:
        key = job_hash(job_id)
        if key not in seen:
            seen[key] = today.isoformat()
            added += 1
    return added


def save_seen(path: Path, seen: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"version": FORMAT_VERSION, "seen": dict(sorted(seen.items()))}, indent=1),
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Add a picks file's jobs to the memory of picked jobs.")
    parser.add_argument("--seen", type=Path, required=True, help="memory file to update")
    parser.add_argument("--picks", type=Path, required=True, help="picks file written by rank_jobs.py --out")
    args = parser.parse_args(argv)

    picks = json.loads(args.picks.read_text(encoding="utf-8"))
    today = date.fromisoformat(picks["date"])
    seen = load_seen(args.seen, today)
    added = remember(seen, [pick["job"]["id"] for pick in picks["picks"]], today)
    save_seen(args.seen, seen)
    print(f"Memory: {len(seen)} picked jobs remembered, {added} new.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
