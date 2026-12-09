"""Tests for the daily workflow's once-a-day guard: daily/once_a_day.py.

GitHub's API is always faked. Nothing here calls GitHub.

Run from the repository root:

    python -m unittest discover tests
"""

import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "daily"))

import once_a_day  # noqa: E402

NOW = datetime(2026, 12, 7, 15, 37, tzinfo=timezone.utc)
TODAY = "2026-12-07"
TOKEN = "ghs_fake_token_for_tests"
OWN_RUN = 900


def collect_job(step="completed", conclusion="success", started="2026-12-07T10:39:10Z", attempt=1,
                job_conclusion="success"):
    """The collect job, with its "Collect jobs" step in the given state."""
    return {
        "name": "collect", "run_attempt": attempt, "conclusion": job_conclusion,
        "steps": [
            {"name": "Check again for an earlier collection", "status": "completed", "conclusion": "success"},
            {"name": "Read testers", "status": "completed", "conclusion": "success"},
            {"name": "Collect jobs", "status": step, "conclusion": conclusion,
             "started_at": started if step != "queued" else None},
            {"name": "Rank and email each tester", "status": "completed", "conclusion": job_conclusion},
        ],
    }


GUARD_JOB = {"name": "guard", "run_attempt": 1, "steps": [
    {"name": "Check for an earlier daily run today", "status": "completed", "conclusion": "success"}]}
TEST_EMAIL = [GUARD_JOB, collect_job(conclusion="skipped")]


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def github(jobs_by_run=None, error=None):
    """A fake urlopen. Lists every run in jobs_by_run, and answers each run's
    jobs, or raises the error. Records each request."""
    jobs_by_run = jobs_by_run or {}
    requests = []

    def opener(request, timeout):
        requests.append(request)
        if error is not None:
            raise error
        path = urllib.parse.urlparse(request.full_url).path
        if path.endswith("/workflows/collect.yml/runs"):
            body = {"workflow_runs": [{"id": run_id} for run_id in jobs_by_run]}
        else:
            run_id = int(path.split("/runs/")[1].split("/")[0])
            body = {"jobs": jobs_by_run[run_id]}
        return FakeResponse(json.dumps(body).encode())

    return opener, requests


class CollectedTodayTest(unittest.TestCase):
    def test_a_finished_collection_counts(self):
        self.assertEqual(once_a_day.collected_today([GUARD_JOB, collect_job()], TODAY), "2026-12-07T10:39:10Z")

    def test_a_run_that_failed_after_collecting_counts(self):
        jobs = [GUARD_JOB, collect_job(job_conclusion="failure")]
        self.assertIsNotNone(once_a_day.collected_today(jobs, TODAY))

    def test_a_collection_that_failed_counts(self):
        # A failed collection may still have read some sources.
        self.assertIsNotNone(once_a_day.collected_today([collect_job(conclusion="failure")], TODAY))

    def test_a_collection_in_progress_counts(self):
        self.assertIsNotNone(once_a_day.collected_today([collect_job(step="in_progress", conclusion=None)], TODAY))

    def test_a_collection_that_was_cancelled_counts(self):
        self.assertIsNotNone(once_a_day.collected_today([collect_job(conclusion="cancelled")], TODAY))

    def test_a_test_email_does_not_count(self):
        self.assertIsNone(once_a_day.collected_today(TEST_EMAIL, TODAY))

    def test_a_run_the_guard_stopped_does_not_count(self):
        self.assertIsNone(once_a_day.collected_today([GUARD_JOB], TODAY))

    def test_a_run_that_failed_before_collecting_does_not_count(self):
        self.assertIsNone(once_a_day.collected_today([collect_job(step="queued", conclusion=None)], TODAY))

    def test_yesterdays_collection_does_not_count(self):
        self.assertIsNone(once_a_day.collected_today([collect_job(started="2026-12-06T23:59:00Z")], TODAY))

    def test_only_earlier_attempts_count_with_before_attempt(self):
        jobs = [collect_job(attempt=2)]
        self.assertIsNone(once_a_day.collected_today(jobs, TODAY, before_attempt=2))
        self.assertIsNotNone(once_a_day.collected_today(jobs, TODAY, before_attempt=3))


class MainTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.output = Path(folder.name) / "output"
        self.summary = Path(folder.name) / "summary"
        patcher = mock.patch.dict(os.environ, {
            "GITHUB_TOKEN": TOKEN,
            "GITHUB_REPOSITORY": "hajdigergely/WFHeaven",
            "GITHUB_RUN_ID": str(OWN_RUN),
            "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_OUTPUT": str(self.output),
            "GITHUB_STEP_SUMMARY": str(self.summary),
        })
        patcher.start()
        self.addCleanup(patcher.stop)

    def main(self, opener, argv=()):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = once_a_day.main(list(argv), now=NOW, opener=opener)
        return code, out.getvalue() + err.getvalue()

    def test_goes_on_when_no_run_collected_today(self):
        opener, _ = github({OWN_RUN: [GUARD_JOB], 2: TEST_EMAIL, 3: [GUARD_JOB]})
        code, log = self.main(opener)
        self.assertEqual(code, 0)
        self.assertEqual(self.output.read_text(), "run=true\n")
        self.assertIn("Going on", log)
        self.assertFalse(self.summary.exists())

    def test_asks_github_for_all_of_todays_runs_and_their_jobs(self):
        opener, requests = github({5: TEST_EMAIL})
        self.main(opener)
        runs, jobs = requests
        self.assertTrue(runs.full_url.startswith(
            "https://api.github.com/repos/hajdigergely/WFHeaven/actions/workflows/collect.yml/runs?"))
        self.assertIn("created=%3E%3D2026-12-07", runs.full_url)
        self.assertNotIn("status=", runs.full_url)  # Failed runs count too.
        self.assertTrue(jobs.full_url.startswith(
            "https://api.github.com/repos/hajdigergely/WFHeaven/actions/runs/5/jobs?"))
        self.assertIn("filter=all", jobs.full_url)  # Every attempt.
        self.assertEqual(runs.get_header("Authorization"), f"Bearer {TOKEN}")

    def test_stops_when_a_run_failed_after_collecting_today(self):
        opener, _ = github({5: [GUARD_JOB, collect_job(job_conclusion="failure")]})
        code, log = self.main(opener)
        self.assertEqual(code, 0)  # Not a failure: nothing is wrong.
        self.assertEqual(self.output.read_text(), "run=false\n")
        self.assertIn("already collected jobs today", log)
        self.assertIn("10:39 UTC", self.summary.read_text())

    def test_a_rerun_stops_if_its_first_attempt_collected(self):
        os.environ["GITHUB_RUN_ATTEMPT"] = "2"
        opener, _ = github({OWN_RUN: [GUARD_JOB, collect_job(job_conclusion="failure"),
                                      collect_job(step="queued", conclusion=None, attempt=2)]})
        code, _ = self.main(opener, ["--fail-if-collected"])
        self.assertEqual(code, 1)
        self.assertFalse(self.output.exists())

    def test_a_first_attempt_never_counts_itself(self):
        opener, requests = github({OWN_RUN: [GUARD_JOB, collect_job(step="in_progress", conclusion=None)]})
        code, _ = self.main(opener, ["--fail-if-collected"])
        self.assertEqual(code, 0)
        self.assertEqual(len(requests), 1)  # Its own jobs aren't even read.

    def test_fail_if_collected_fails_when_another_run_collected(self):
        opener, _ = github({5: [collect_job()]})
        code, _ = self.main(opener, ["--fail-if-collected"])
        self.assertEqual(code, 1)

    def test_test_email_mode_never_asks_github(self):
        opener, requests = github({5: [collect_job()]})
        code, _ = self.main(opener, ["--mode", "test email"])
        self.assertEqual(code, 0)
        self.assertEqual(self.output.read_text(), "run=true\n")
        self.assertEqual(requests, [])

    def test_stops_and_fails_when_github_cannot_be_read(self):
        error = urllib.error.HTTPError("https://api.github.com/", 503, "Unavailable", {}, io.BytesIO(b"{}"))
        opener, _ = github(error=error)
        code, log = self.main(opener)
        self.assertEqual(code, 1)
        self.assertEqual(self.output.read_text(), "run=false\n")
        self.assertIn("HTTP 503", log)

    def test_stops_and_fails_on_a_network_error(self):
        opener, _ = github(error=urllib.error.URLError("no route"))
        code, _ = self.main(opener)
        self.assertEqual(code, 1)
        self.assertEqual(self.output.read_text(), "run=false\n")

    def test_never_prints_the_token(self):
        for opener, _ in (github({5: [collect_job()]}), github({}),
                          github(error=urllib.error.URLError(f"bad {TOKEN}"))):
            _, log = self.main(opener)
            self.assertNotIn(TOKEN, log)
        self.assertNotIn(TOKEN, self.summary.read_text())


class LateFallbackTest(unittest.TestCase):
    """A fallback run that starts before 15:37 UTC is left over from the day before."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.output = Path(folder.name) / "output"
        self.summary = Path(folder.name) / "summary"
        patcher = mock.patch.dict(os.environ, {
            "GITHUB_TOKEN": TOKEN,
            "GITHUB_REPOSITORY": "hajdigergely/WFHeaven",
            "GITHUB_RUN_ID": str(OWN_RUN),
            "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_OUTPUT": str(self.output),
            "GITHUB_STEP_SUMMARY": str(self.summary),
        })
        patcher.start()
        self.addCleanup(patcher.stop)

    def main(self, event, now, argv=()):
        os.environ["GITHUB_EVENT_NAME"] = event
        # Nobody collected today, so only the time can stop the run.
        opener, requests = github({OWN_RUN: [GUARD_JOB]})
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            code = once_a_day.main(list(argv), now=now, opener=opener)
        return code, out.getvalue(), requests

    def test_a_late_fallback_at_0127_stops_before_anything_is_read(self):
        # 2026-12-09: the fallback for 2026-12-08 started at 01:27 UTC.
        code, log, requests = self.main("schedule", datetime(2026, 12, 9, 1, 27, tzinfo=timezone.utc))
        self.assertEqual(code, 0)  # Not a failure: nothing is wrong.
        self.assertEqual(self.output.read_text(), "run=false\n")
        self.assertEqual(requests, [])  # Not even GitHub's API.
        self.assertIn("left over from the day before", log)
        self.assertIn("01:27 UTC", self.summary.read_text())

    def test_a_late_fallback_fails_the_collect_jobs_own_check(self):
        code, _, _ = self.main("schedule", datetime(2026, 12, 9, 1, 27, tzinfo=timezone.utc),
                               ["--fail-if-collected"])
        self.assertEqual(code, 1)
        self.assertFalse(self.output.exists())

    def test_an_on_time_fallback_at_1540_runs_on_a_day_the_trigger_missed(self):
        code, log, requests = self.main("schedule", datetime(2026, 12, 9, 15, 40, tzinfo=timezone.utc))
        self.assertEqual(code, 0)
        self.assertEqual(self.output.read_text(), "run=true\n")
        self.assertEqual(len(requests), 1)  # It still asks GitHub for today's runs.
        self.assertIn("Going on", log)

    def test_a_fallback_right_at_1537_runs(self):
        self.main("schedule", datetime(2026, 12, 9, 15, 37, tzinfo=timezone.utc))
        self.assertEqual(self.output.read_text(), "run=true\n")

    def test_the_trigger_at_1037_runs(self):
        code, log, _ = self.main("workflow_dispatch", datetime(2026, 12, 9, 10, 37, tzinfo=timezone.utc))
        self.assertEqual(code, 0)
        self.assertEqual(self.output.read_text(), "run=true\n")
        self.assertIn("Going on", log)

    def test_a_dispatch_run_is_never_late(self):
        self.main("workflow_dispatch", datetime(2026, 12, 9, 1, 27, tzinfo=timezone.utc))
        self.assertEqual(self.output.read_text(), "run=true\n")

    def test_a_test_email_is_never_checked_for_lateness(self):
        # Test emails read no source, so they're never checked.
        self.main("schedule", datetime(2026, 12, 9, 1, 27, tzinfo=timezone.utc),
                  ["--mode", "test email"])
        self.assertEqual(self.output.read_text(), "run=true\n")


class WorkflowTest(unittest.TestCase):
    """collect.yml wires the guard in front of every job source."""

    @classmethod
    def setUpClass(cls):
        import yaml

        cls.workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "collect.yml").read_text())

    def test_the_collect_job_runs_only_if_the_guard_says_so(self):
        collect = self.workflow["jobs"]["collect"]
        self.assertEqual(collect["needs"], "guard")
        self.assertEqual(collect["if"], "needs.guard.outputs.run == 'true'")

    def test_the_guard_finds_the_collect_step_by_its_name(self):
        steps = self.workflow["jobs"][once_a_day.COLLECT_JOB]["steps"]
        self.assertIn(once_a_day.COLLECT_STEP, [step.get("name") for step in steps])

    def test_the_collect_job_checks_again_before_it_collects(self):
        # "Re-run failed jobs" re-runs the collect job without the guard job.
        steps = self.workflow["jobs"]["collect"]["steps"]
        names = [step.get("name") for step in steps]
        check = next(i for i, step in enumerate(steps) if "--fail-if-collected" in step.get("run", ""))
        self.assertLess(check, names.index("Read testers"))
        self.assertLess(check, names.index(once_a_day.COLLECT_STEP))

    def test_both_jobs_can_read_runs(self):
        for job in ("guard", "collect"):
            self.assertEqual(self.workflow["jobs"][job]["permissions"]["actions"], "read")

    def test_the_fallback_schedule_is_after_the_cron_trigger_and_not_at_minute_00(self):
        # PyYAML reads the key `on` as True.
        [schedule] = self.workflow[True]["schedule"]
        minute, hour = schedule["cron"].split()[:2]
        self.assertNotEqual(minute, "0")
        trigger = (ROOT / "trigger" / "wrangler.jsonc").read_text()
        self.assertIn('"crons": ["37 10 * * *"]', trigger)
        self.assertGreater(int(hour), 10)

    def test_the_guard_knows_the_fallback_time(self):
        [schedule] = self.workflow[True]["schedule"]
        minute, hour = schedule["cron"].split()[:2]
        self.assertEqual(f"{int(hour):02d}:{int(minute):02d}", once_a_day.FALLBACK_TIME)


if __name__ == "__main__":
    unittest.main()
