"""Tests for ranker/seen_jobs.py and how the ranker uses it.

Run from the repository root:

    python -m unittest discover tests
"""

import hashlib
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ranker"))
sys.path.insert(0, str(ROOT / "tests"))

import rank_jobs  # noqa: E402
import seen_jobs  # noqa: E402
from test_rank_jobs import make_job, make_profile  # noqa: E402

TODAY = date(2026, 12, 5)


class HashTests(unittest.TestCase):
    def test_hash_is_sha256_of_the_job_id(self):
        expected = hashlib.sha256(b"himalayas:1").hexdigest()
        self.assertEqual(seen_jobs.job_hash("himalayas:1"), expected)
        self.assertEqual(len(expected), 64)


class MemoryFileTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name, "state", "seen-jobs.json")

    def tearDown(self):
        self.folder.cleanup()

    def test_missing_file_is_an_empty_memory(self):
        self.assertEqual(seen_jobs.load_seen(self.path, TODAY), {})

    def test_broken_file_is_an_empty_memory(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("not json")
        with redirect_stderr(StringIO()):
            self.assertEqual(seen_jobs.load_seen(self.path, TODAY), {})

    def test_save_and_load(self):
        seen = {}
        seen_jobs.remember(seen, ["himalayas:1", "jobicy:2"], TODAY)
        seen_jobs.save_seen(self.path, seen)
        self.assertEqual(seen_jobs.load_seen(self.path, TODAY), seen)

    def test_file_holds_hashes_and_dates_only(self):
        seen = {}
        seen_jobs.remember(seen, ["himalayas:https://himalayas.app/jobs/secret-title"], TODAY)
        seen_jobs.save_seen(self.path, seen)
        text = self.path.read_text()
        self.assertNotIn("himalayas", text)
        self.assertNotIn("secret", text)
        data = json.loads(text)
        self.assertEqual(data["version"], 1)
        self.assertEqual(list(data["seen"].values()), ["2026-12-05"])

    def test_hashes_older_than_60_days_are_dropped(self):
        seen = {"old": "2026-10-05", "edge": "2026-10-06", "new": "2026-12-04"}
        seen_jobs.save_seen(self.path, seen)
        loaded = seen_jobs.load_seen(self.path, TODAY)
        self.assertEqual(sorted(loaded), ["edge", "new"])  # 2026-10-06 is 60 days back.

    def test_remember_keeps_the_first_date(self):
        seen = {}
        self.assertEqual(seen_jobs.remember(seen, ["a"], date(2026, 12, 1)), 1)
        self.assertEqual(seen_jobs.remember(seen, ["a", "b"], TODAY), 1)
        self.assertEqual(seen[seen_jobs.job_hash("a")], "2026-12-01")


class RankerMemoryTests(unittest.TestCase):
    profile = make_profile()

    def test_already_picked_jobs_are_skipped(self):
        jobs = [make_job(id="a"), make_job(id="b")]
        seen = {seen_jobs.job_hash("a"): "2026-12-04"}
        picks, assessments = rank_jobs.rank_jobs(jobs, self.profile, seen=seen)
        self.assertEqual([job["id"] for job, _ in picks], ["b"])
        self.assertEqual(assessments[0].excluded, "already picked")

    def test_already_picked_jobs_are_not_near_misses(self):
        jobs = [make_job(id="m", title="Support Specialist", description="KCS.")]
        seen = {seen_jobs.job_hash("m"): "2026-12-04"}
        _, assessments = rank_jobs.rank_jobs(jobs, self.profile, seen=seen)
        self.assertEqual(rank_jobs.near_misses(jobs, assessments), [])


class CommandLineMemoryTests(unittest.TestCase):
    def run_ranker(self, folder, jobs, day, *extra):
        jobs_file = Path(folder, "jobs.json")
        jobs_file.write_text(json.dumps({"credits": {}, "jobs": jobs}))
        out = Path(folder, "picks.json")
        output = StringIO()
        with redirect_stdout(output):
            code = rank_jobs.main([
                str(jobs_file), "--seen", str(Path(folder, "seen.json")),
                "--out", str(out), "--today", day, *extra,
            ])
        self.assertEqual(code, 0)
        return json.loads(out.read_text())["counts"], output.getvalue()

    def remember(self, folder):
        output = StringIO()
        with redirect_stdout(output):
            code = seen_jobs.main([
                "--seen", str(Path(folder, "seen.json")), "--picks", str(Path(folder, "picks.json")),
            ])
        self.assertEqual(code, 0)
        return output.getvalue()

    def test_ranker_only_reads_the_memory(self):
        with tempfile.TemporaryDirectory() as folder:
            self.run_ranker(folder, [make_job(id="a")], "2026-12-04")
            self.assertFalse(Path(folder, "seen.json").exists())

    def test_second_day_never_repeats_a_remembered_pick(self):
        with tempfile.TemporaryDirectory() as folder:
            day1 = [make_job(id="a"), make_job(id="b", title="Documentation Specialist")]
            counts, _ = self.run_ranker(folder, day1, "2026-12-04")
            self.assertEqual(counts["picks"], 2)
            self.assertIn("2 picked jobs remembered, 2 new", self.remember(folder))

            day2 = day1 + [make_job(id="c", title="Knowledge Base Specialist")]
            counts, _ = self.run_ranker(folder, day2, "2026-12-05")
            self.assertEqual(counts["picks"], 1)
            self.assertEqual(counts["already_picked"], 2)
            self.assertEqual(counts["remembered_before"], 2)
            self.assertIn("3 picked jobs remembered, 1 new", self.remember(folder))
            saved = json.loads(Path(folder, "seen.json").read_text())["seen"]
            self.assertEqual(saved[seen_jobs.job_hash("c")], "2026-12-05")

    def test_picks_not_remembered_are_picked_again(self):
        # What happens when the email fails: the remember step never runs.
        with tempfile.TemporaryDirectory() as folder:
            jobs = [make_job(id="a")]
            self.run_ranker(folder, jobs, "2026-12-04")
            counts, _ = self.run_ranker(folder, jobs, "2026-12-05")
            self.assertEqual(counts["picks"], 1)

    def test_quiet_prints_no_job_details(self):
        with tempfile.TemporaryDirectory() as folder:
            jobs = [
                make_job(title="Secret Technical Writer", company="Hidden Co"),
                make_job(id="m", title="Support Specialist", description="KCS."),
            ]
            counts, printed = self.run_ranker(folder, jobs, "2026-12-05", "--quiet")
            self.assertEqual((counts["picks"], counts["near_misses"]), (1, 1))
            for detail in ("Secret", "Hidden", "Support Specialist", "himalayas.app"):
                self.assertNotIn(detail, printed)
            self.assertIn("Picks: 1. Worth checking: 0. AI-training gigs: 0. Near misses: 1.", printed)


if __name__ == "__main__":
    unittest.main()
