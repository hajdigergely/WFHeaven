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
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "daily"))

import once_a_day  # noqa: E402

NOW = datetime(2026, 12, 7, 15, 37, tzinfo=timezone.utc)
TOKEN = "ghs_fake_token_for_tests"
OWN_RUN = 900


def run(run_id, title="Daily collection", conclusion="success", created="2026-12-07T10:38:02Z"):
    return {"id": run_id, "display_title": title, "conclusion": conclusion, "created_at": created}


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def github(runs=None, error=None):
    """A fake urlopen: answers with the runs, or raises the error. Records each request."""
    requests = []

    def opener(request, timeout):
        requests.append(request)
        if error is not None:
            raise error
        return FakeResponse(json.dumps({"total_count": len(runs), "workflow_runs": runs}).encode())

    return opener, requests


class EarlierDailyRunTest(unittest.TestCase):
    def test_a_successful_daily_run_today_counts(self):
        self.assertEqual(once_a_day.earlier_daily_run([run(1)], "2026-12-07", OWN_RUN)["id"], 1)

    def test_a_test_email_run_does_not_count(self):
        self.assertIsNone(once_a_day.earlier_daily_run([run(1, title="Test email")], "2026-12-07", OWN_RUN))

    def test_a_failed_daily_run_does_not_count(self):
        self.assertIsNone(once_a_day.earlier_daily_run([run(1, conclusion="failure")], "2026-12-07", OWN_RUN))

    def test_yesterdays_run_does_not_count(self):
        runs = [run(1, created="2026-12-06T23:59:00Z")]
        self.assertIsNone(once_a_day.earlier_daily_run(runs, "2026-12-07", OWN_RUN))

    def test_this_run_does_not_count(self):
        self.assertIsNone(once_a_day.earlier_daily_run([run(OWN_RUN)], "2026-12-07", OWN_RUN))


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

    def test_goes_on_when_no_daily_run_succeeded_today(self):
        opener, requests = github([run(OWN_RUN, conclusion=None), run(2, title="Test email")])
        code, log = self.main(opener)
        self.assertEqual(code, 0)
        self.assertEqual(self.output.read_text(), "run=true\n")
        self.assertIn("Going on", log)
        self.assertFalse(self.summary.exists())

    def test_asks_github_for_todays_successful_runs_of_collect_yml(self):
        opener, requests = github([])
        self.main(opener)
        [request] = requests
        self.assertTrue(request.full_url.startswith(
            "https://api.github.com/repos/hajdigergely/WFHeaven/actions/workflows/collect.yml/runs?"))
        self.assertIn("status=success", request.full_url)
        self.assertIn("created=%3E%3D2026-12-07", request.full_url)
        self.assertEqual(request.get_header("Authorization"), f"Bearer {TOKEN}")

    def test_stops_when_a_daily_run_already_succeeded_today(self):
        opener, _ = github([run(5)])
        code, log = self.main(opener)
        self.assertEqual(code, 0)  # Not a failure: nothing is wrong.
        self.assertEqual(self.output.read_text(), "run=false\n")
        self.assertIn("already succeeded today", log)
        self.assertIn("10:38 UTC", self.summary.read_text())

    def test_test_email_mode_never_asks_github(self):
        opener, requests = github([run(5)])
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
        for opener, _ in (github([run(5)]), github([]),
                          github(error=urllib.error.URLError(f"bad {TOKEN}"))):
            _, log = self.main(opener)
            self.assertNotIn(TOKEN, log)
        self.assertNotIn(TOKEN, self.summary.read_text())


class WorkflowTest(unittest.TestCase):
    """collect.yml wires the guard in front of every job source."""

    @classmethod
    def setUpClass(cls):
        import yaml

        text = (ROOT / ".github" / "workflows" / "collect.yml").read_text()
        cls.workflow = yaml.safe_load(text)
        cls.text = text

    def test_the_collect_job_runs_only_if_the_guard_says_so(self):
        collect = self.workflow["jobs"]["collect"]
        self.assertEqual(collect["needs"], "guard")
        self.assertEqual(collect["if"], "needs.guard.outputs.run == 'true'")

    def test_the_guard_can_read_runs(self):
        self.assertEqual(self.workflow["jobs"]["guard"]["permissions"]["actions"], "read")

    def test_test_email_runs_have_their_own_name(self):
        # The guard counts only runs named "Daily collection".
        self.assertIn("'Test email'", self.workflow["run-name"])
        self.assertIn(f"'{once_a_day.DAILY_RUN_NAME}'", self.workflow["run-name"])

    def test_the_fallback_schedule_is_after_the_cron_trigger_and_not_at_minute_00(self):
        # PyYAML reads the key `on` as True.
        [schedule] = self.workflow[True]["schedule"]
        minute, hour = schedule["cron"].split()[:2]
        self.assertNotEqual(minute, "0")
        trigger = (ROOT / "trigger" / "wrangler.jsonc").read_text()
        self.assertIn('"crons": ["37 10 * * *"]', trigger)
        self.assertGreater(int(hour), 10)


if __name__ == "__main__":
    unittest.main()
