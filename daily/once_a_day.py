"""The once-a-day guard: the daily workflow's first step (ADR 0015).

Two things can start a daily run: the Cloudflare Cron Trigger at 10:37 UTC,
and GitHub's own schedule later in the day as a fallback. Someone can also
click Run workflow. Himalayas and Remote OK may be read at most once a day
(docs/sources.md), so before anything else, this script asks GitHub's API
whether a daily run already succeeded today (UTC). If one did, the run stops
before reading any job source.

A daily run is recognized by its name: the workflow names `test email` runs
"Test email" and every other run "Daily collection" (`run-name` in
collect.yml). A daily run that failed doesn't count, so after a failure the
next trigger, or a click, can run again.

If GitHub's API can't be read, the guard fails and the run stops: the source
rules matter more than one day's email, and GitHub's fallback schedule tries
again later that day.

It needs GITHUB_TOKEN with `actions: read`, GITHUB_REPOSITORY, and
GITHUB_RUN_ID, which GitHub Actions sets. It writes `run=true` or `run=false`
to GITHUB_OUTPUT. Standard library only. The log shows run IDs and times,
never the token.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API = "https://api.github.com/repos/{repo}/actions/workflows/{workflow}/runs"
WORKFLOW_FILE = "collect.yml"
DAILY_RUN_NAME = "Daily collection"
USER_AGENT = "WFHeaven/0.2 (+https://github.com/hajdigergely/WFHeaven)"
TIMEOUT_SECONDS = 30


class GuardError(RuntimeError):
    """GitHub's API couldn't be read. The message has a status, never the token."""


def earlier_daily_run(runs: list[dict], today: str, own_run_id: int | None) -> dict | None:
    """The first run in `runs` that is a successful daily run created on `today`
    (YYYY-MM-DD, UTC), other than this run itself, or None."""
    for run in runs:
        if (
            run.get("display_title") == DAILY_RUN_NAME
            and run.get("conclusion") == "success"
            and str(run.get("created_at", "")).startswith(today)
            and run.get("id") != own_run_id
        ):
            return run
    return None


def successful_runs_today(repo: str, token: str, today: str, opener=urllib.request.urlopen) -> list[dict]:
    """The workflow's successful runs created today, newest first, from GitHub's API."""
    query = urllib.parse.urlencode({"status": "success", "created": f">={today}", "per_page": 100})
    url = API.format(repo=repo, workflow=WORKFLOW_FILE) + "?" + query
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with opener(request, timeout=TIMEOUT_SECONDS) as response:
            data = json.load(response)
    except urllib.error.HTTPError as error:
        error.close()
        raise GuardError(f"GitHub answered HTTP {error.code}") from None
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        raise GuardError(f"GitHub's API couldn't be read: {type(error).__name__}") from None
    runs = data.get("workflow_runs") if isinstance(data, dict) else None
    if not isinstance(runs, list):
        raise GuardError("GitHub's answer had no list of runs")
    return runs


def write_output(name: str, value: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as output:
            output.write(f"{name}={value}\n")


def write_summary(text: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as summary:
            summary.write(text + "\n")


def main(argv: list[str] | None = None, now: datetime | None = None, opener=urllib.request.urlopen) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mode", default="daily",
                        help="the run's mode; only `daily` is checked, because `test email` reads no source")
    args = parser.parse_args(argv)

    if args.mode != "daily":
        print(f"Mode is {args.mode!r}: it reads no job source, so there's nothing to check.")
        write_output("run", "true")
        return 0

    today = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d")
    own_run_id = int(os.environ["GITHUB_RUN_ID"]) if os.environ.get("GITHUB_RUN_ID") else None
    try:
        runs = successful_runs_today(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"], today, opener)
    except GuardError as error:
        print(f"Couldn't check for an earlier daily run: {error}. Stopping, so no source is read twice.",
              file=sys.stderr)
        write_output("run", "false")
        return 1

    earlier = earlier_daily_run(runs, today, own_run_id)
    if earlier:
        started = str(earlier.get("created_at", ""))[11:16]
        print(f"A daily run already succeeded today (run {earlier.get('id')}, started {started} UTC). "
              "Stopping before any job source is read.")
        write_output("run", "false")
        write_summary("## Daily collection\n\nA daily run already succeeded today "
                      f"(started {started} UTC), so this run stopped before reading any job source.")
        return 0

    print(f"No daily run has succeeded today ({today}, UTC). Going on.")
    write_output("run", "true")
    return 0


if __name__ == "__main__":
    sys.exit(main())
