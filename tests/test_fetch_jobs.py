"""Tests for collector/fetch_jobs.py.

The sample postings below copy the shape of real Himalayas and Jobicy API
responses (checked 2026-12-03), so the tests run without internet access.

Run from the repository root:

    python -m unittest discover tests
"""

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collector"))

import fetch_jobs  # noqa: E402

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
YESTERDAY = NOW - timedelta(days=1)
LAST_MONTH = NOW - timedelta(days=30)
NEXT_MONTH = NOW + timedelta(days=30)


def himalayas_raw(**overrides):
    raw = {
        "title": "Knowledge Base Specialist",
        "companyName": "Example Co",
        "applicationLink": "https://himalayas.app/companies/example/jobs/kb-specialist",
        "guid": "https://himalayas.app/companies/example/jobs/kb-specialist",
        "pubDate": int(YESTERDAY.timestamp()),
        "expiryDate": int(NEXT_MONTH.timestamp()),
        "locationRestrictions": [],
        "minSalary": 40000,
        "maxSalary": 55000,
        "currency": "USD",
        "salaryPeriod": "annual",
        "parentCategories": ["Customer Support"],
        "description": "<p>Own our <strong>help center</strong>.</p><ul><li>Write articles</li></ul>",
    }
    raw.update(overrides)
    return raw


def jobicy_raw(**overrides):
    raw = {
        "id": 165514,
        "url": "https://jobicy.com/jobs/165514-technical-writer",
        "jobTitle": "Technical Writer",
        "companyName": "Docs &amp; Co",
        "jobGeo": "Anywhere",
        "pubDate": YESTERDAY.isoformat(),
        "expiryDate": NEXT_MONTH.isoformat(),
        "salaryMin": 45000,
        "salaryMax": 60000,
        "salaryCurrency": "USD",
        "salaryPeriod": "yearly",
        "jobIndustry": ["Copywriting"],
        "jobDescription": "<h3>About</h3><p>Write docs.</p>",
    }
    raw.update(overrides)
    return raw


class HimalayasTests(unittest.TestCase):
    def test_empty_restrictions_means_worldwide(self):
        job = fetch_jobs.himalayas_to_job(himalayas_raw())
        self.assertEqual(job.location_scope, fetch_jobs.WORLDWIDE)
        self.assertEqual(job.allowed_locations, [])

    def test_restrictions_list_country_names(self):
        raw = himalayas_raw(
            locationRestrictions=[
                {"alpha2": "DE", "name": "Germany", "slug": "germany"},
                {"alpha2": "JP", "name": "Japan", "slug": "japan"},
            ]
        )
        job = fetch_jobs.himalayas_to_job(raw)
        self.assertEqual(job.location_scope, fetch_jobs.RESTRICTED)
        self.assertEqual(job.allowed_locations, ["Germany", "Japan"])

    def test_apply_url_is_the_application_link(self):
        job = fetch_jobs.himalayas_to_job(himalayas_raw())
        self.assertEqual(job.apply_url, himalayas_raw()["applicationLink"])

    def test_dates_become_iso_utc(self):
        job = fetch_jobs.himalayas_to_job(himalayas_raw())
        self.assertEqual(job.posted_at, YESTERDAY.isoformat(timespec="seconds"))

    def test_description_is_plain_text(self):
        job = fetch_jobs.himalayas_to_job(himalayas_raw())
        self.assertEqual(job.description, "Own our help center.\nWrite articles")


class JobicyTests(unittest.TestCase):
    def test_anywhere_means_worldwide(self):
        self.assertEqual(fetch_jobs.jobicy_scope("Anywhere"), (fetch_jobs.WORLDWIDE, []))

    def test_country_list_is_restricted(self):
        self.assertEqual(
            fetch_jobs.jobicy_scope("Canada, USA"),
            (fetch_jobs.RESTRICTED, ["Canada", "USA"]),
        )

    def test_missing_location_is_unclear(self):
        self.assertEqual(fetch_jobs.jobicy_scope(""), (fetch_jobs.UNCLEAR, []))
        self.assertEqual(fetch_jobs.jobicy_scope(None), (fetch_jobs.UNCLEAR, []))

    def test_html_entities_are_decoded(self):
        job = fetch_jobs.jobicy_to_job(jobicy_raw())
        self.assertEqual(job.company, "Docs & Co")

    def test_apply_url_is_the_jobicy_page(self):
        job = fetch_jobs.jobicy_to_job(jobicy_raw())
        self.assertEqual(job.apply_url, "https://jobicy.com/jobs/165514-technical-writer")


class SelectJobsTests(unittest.TestCase):
    def select(self, jobs, include_restricted=False):
        since = NOW - timedelta(days=2)
        return fetch_jobs.select_jobs(jobs, since, NOW, include_restricted)

    def test_old_jobs_are_dropped(self):
        old = fetch_jobs.himalayas_to_job(himalayas_raw(pubDate=int(LAST_MONTH.timestamp())))
        self.assertEqual(self.select([old]), [])

    def test_expired_jobs_are_dropped(self):
        expired = fetch_jobs.himalayas_to_job(
            himalayas_raw(expiryDate=int((NOW - timedelta(hours=1)).timestamp()))
        )
        self.assertEqual(self.select([expired]), [])

    def test_restricted_jobs_are_dropped_by_default(self):
        restricted = fetch_jobs.jobicy_to_job(jobicy_raw(jobGeo="USA"))
        self.assertEqual(self.select([restricted]), [])
        self.assertEqual(len(self.select([restricted], include_restricted=True)), 1)

    def test_unclear_jobs_are_dropped_by_default(self):
        unclear = fetch_jobs.jobicy_to_job(jobicy_raw(jobGeo=""))
        self.assertEqual(self.select([unclear]), [])

    def test_same_job_on_two_boards_is_kept_once(self):
        on_himalayas = fetch_jobs.himalayas_to_job(
            himalayas_raw(title="Technical Writer", companyName="Docs & Co")
        )
        on_jobicy = fetch_jobs.jobicy_to_job(jobicy_raw())
        self.assertEqual(len(self.select([on_himalayas, on_jobicy])), 1)

    def test_newest_first(self):
        older = fetch_jobs.himalayas_to_job(
            himalayas_raw(title="Older", pubDate=int((NOW - timedelta(hours=30)).timestamp()))
        )
        newer = fetch_jobs.himalayas_to_job(himalayas_raw(title="Newer"))
        titles = [job.title for job in self.select([older, newer])]
        self.assertEqual(titles, ["Newer", "Older"])


class MainTests(unittest.TestCase):
    def test_one_failing_source_still_saves_the_other(self):
        good_job = fetch_jobs.himalayas_to_job(
            himalayas_raw(pubDate=int(datetime.now(timezone.utc).timestamp()))
        )
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(
            fetch_jobs, "fetch_himalayas", return_value=[good_job]
        ), mock.patch.object(fetch_jobs, "fetch_jobicy", side_effect=OSError("down")):
            exit_code = fetch_jobs.main(["--out", folder])
            saved = json.loads(next(Path(folder).glob("jobs-*.json")).read_text())

        self.assertEqual(exit_code, 0)
        self.assertEqual(saved["sources"], {"himalayas": 1, "jobicy": "failed"})
        self.assertEqual(saved["job_count"], 1)
        self.assertIn("credits", saved)

    def test_all_sources_failing_returns_error(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(
            fetch_jobs, "fetch_himalayas", side_effect=OSError("down")
        ), mock.patch.object(fetch_jobs, "fetch_jobicy", side_effect=OSError("down")):
            self.assertEqual(fetch_jobs.main(["--out", folder]), 1)
            self.assertEqual(list(Path(folder).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
