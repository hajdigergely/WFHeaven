"""The once-a-day guard: the daily workflow's first job (ADR 0015).

Two things can start a daily run: the Cloudflare Cron Trigger at 10:37 UTC,
and GitHub's own schedule later in the day as a fallback. Someone can also
click Run workflow, or re-run a run. Himalayas and Remote OK may be read at
most once a day (docs/sources.md), so before anything else, this script asks
GitHub's API whether any run of the workflow today (UTC) has already reached
the "Collect jobs" step. If one did, this run stops before reading any job
source.

A run counts as soon as its "Collect jobs" step has started, whatever
happened next: a run that failed while emailing, or even while collecting,
may already have read the sources. The source rules matter more than one
day's email. A test email never reaches the step, so it never counts. An
earlier attempt of this same run counts too, so a re-run can't read the
sources again.

If GitHub's API can't be read, the guard fails and the run stops, and
GitHub's fallback schedule tries again later that day.

A fallback run (GitHub's `schedule` event) that starts before 15:37 UTC is
left over from the day before: GitHub sometimes starts it many hours late,
after midnight UTC. On 2026-12-08 and 2026-12-09, such a run collected as
the new day's run, and the guard then stopped the trigger's on-time run.
So a late fallback run stops at once, before GitHub's API or any source is
read. Runs started by the trigger, or by Run workflow, are never affected.

It needs GITHUB_TOKEN with `actions: read`, GITHUB_REPOSITORY, GITHUB_RUN_ID,
GITHUB_RUN_ATTEMPT, and GITHUB_EVENT_NAME, which GitHub Actions sets. It writes `run=true` or
`run=false` to GITHUB_OUTPUT. With --fail-if-collected it exits with 1
instead of writing `run=false`, for the collect job's own check. Standard
library only. The log shows run IDs and times, never the token.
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

API = "https://api.github.com/repos/{repo}/actions"
WORKFLOW_FILE = "collect.yml"
COLLECT_JOB = "collect"
COLLECT_STEP = "Collect jobs"
USER_AGENT = "WFHeaven/0.2 (+https://github.com/hajdigergely/WFHeaven)"
TIMEOUT_SECONDS = 30
# The fallback schedule's time in collect.yml ("37 15 * * *"): change both together.
FALLBACK_TIME = "15:37"


class GuardError(RuntimeError):
    """GitHub's API couldn't be read. The message has a status, never the token."""


def step_started(job: dict) -> str | None:
    """When the job's "Collect jobs" step started, or None if it didn't.
    A skipped step, or one still waiting, didn't start."""
    if job.get("name") != COLLECT_JOB:
        return None
    for step in job.get("steps") or []:
        if (
            step.get("name") == COLLECT_STEP
            and step.get("status") in ("in_progress", "completed")
            and step.get("conclusion") != "skipped"
        ):
            return str(step.get("started_at") or "")
    return None


def collected_today(jobs: list[dict], today: str, before_attempt: int | None = None) -> str | None:
    """When a job in `jobs` started its "Collect jobs" step today (YYYY-MM-DD,
    UTC), or None. With before_attempt, only earlier attempts of the run count."""
    for job in jobs:
        if before_attempt is not None and int(job.get("run_attempt") or 1) >= before_attempt:
            continue
        started = step_started(job)
        if started is not None and started.startswith(today):
            return started
    return None


class GitHub:
    def __init__(self, repo: str, token: str, opener=urllib.request.urlopen):
        self.base = API.format(repo=repo)
        self.token = token
        self.opener = opener

    def get(self, path: str, params: dict) -> dict:
        request = urllib.request.Request(f"{self.base}/{path}?{urllib.parse.urlencode(params)}", headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.token}",
            "User-Agent": USER_AGENT,
            "X-GitHub-Api-Version": "2022-11-28",
        })
        try:
            with self.opener(request, timeout=TIMEOUT_SECONDS) as response:
                data = json.load(response)
        except urllib.error.HTTPError as error:
            error.close()
            raise GuardError(f"GitHub answered HTTP {error.code}") from None
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            raise GuardError(f"GitHub's API couldn't be read: {type(error).__name__}") from None
        if not isinstance(data, dict):
            raise GuardError("GitHub's answer wasn't an object")
        return data

    def runs_created_since(self, today: str) -> list[dict]:
        """Every run of the workflow created since the start of `today`, whatever its result."""
        data = self.get(f"workflows/{WORKFLOW_FILE}/runs", {"created": f">={today}", "per_page": 100})
        runs = data.get("workflow_runs")
        if not isinstance(runs, list):
            raise GuardError("GitHub's answer had no list of runs")
        return runs

    def jobs(self, run_id: int) -> list[dict]:
        """The run's jobs, from every attempt."""
        data = self.get(f"runs/{run_id}/jobs", {"filter": "all", "per_page": 100})
        jobs = data.get("jobs")
        if not isinstance(jobs, list):
            raise GuardError("GitHub's answer had no list of jobs")
        return jobs


def earlier_collection(github: GitHub, today: str, own_run_id: int | None, own_attempt: int) -> tuple[int, str] | None:
    """The ID of a run that started "Collect jobs" today, and when, or None.
    This run counts only for its earlier attempts."""
    for run in github.runs_created_since(today):
        run_id = run.get("id")
        if run_id == own_run_id:
            if own_attempt <= 1:
                continue
            started = collected_today(github.jobs(run_id), today, before_attempt=own_attempt)
        else:
            started = collected_today(github.jobs(run_id), today)
        if started is not None:
            return run_id, started
    return None


def late_fallback(event: str, now: datetime) -> bool:
    """True for a fallback run that starts before today's fallback time, so
    it's left over from the day before. Only GitHub's `schedule` event is a
    fallback run: the trigger's `workflow_dispatch` runs are never late."""
    return event == "schedule" and now.strftime("%H:%M") < FALLBACK_TIME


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
    parser.add_argument("--fail-if-collected", action="store_true",
                        help="exit with 1 instead of writing run=false (the collect job's own check)")
    args = parser.parse_args(argv)

    if args.mode != "daily":
        print(f"Mode is {args.mode!r}: it reads no job source, so there's nothing to check.")
        write_output("run", "true")
        return 0

    now = now or datetime.now(timezone.utc)
    if late_fallback(os.environ.get("GITHUB_EVENT_NAME", ""), now):
        print(f"This fallback run started at {now:%H:%M} UTC, before {FALLBACK_TIME} UTC, so it's left "
              "over from the day before. Stopping before any job source is read.")
        write_summary("## Daily collection\n\nThis fallback run started late, after midnight UTC, "
                      f"at {now:%H:%M} UTC, so it stopped before reading any job source. "
                      "Today's run is the trigger's at 10:37 UTC.")
        if args.fail_if_collected:
            return 1
        write_output("run", "false")
        return 0

    today = now.strftime("%Y-%m-%d")
    own_run_id = int(os.environ["GITHUB_RUN_ID"]) if os.environ.get("GITHUB_RUN_ID") else None
    own_attempt = int(os.environ.get("GITHUB_RUN_ATTEMPT") or 1)
    github = GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"], opener)
    try:
        earlier = earlier_collection(github, today, own_run_id, own_attempt)
    except GuardError as error:
        print(f"Couldn't check for an earlier daily run: {error}. Stopping, so no source is read twice.",
              file=sys.stderr)
        write_output("run", "false")
        return 1

    if earlier:
        run_id, started = earlier
        at = started[11:16]
        print(f"A daily run already collected jobs today (run {run_id}, Collect jobs started {at} UTC). "
              "Stopping before any job source is read.")
        write_summary("## Daily collection\n\nA daily run already collected jobs today "
                      f"(started {at} UTC), so this run stopped before reading any job source.")
        if args.fail_if_collected:
            return 1
        write_output("run", "false")
        return 0

    print(f"No daily run has collected jobs today ({today}, UTC). Going on.")
    write_output("run", "true")
    return 0


if __name__ == "__main__":
    sys.exit(main())
