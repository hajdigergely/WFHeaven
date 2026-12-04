"""Tests for collector/fetch_jobs.py.

The sample postings below copy the shape of real Himalayas and Jobicy API
responses (checked 2026-12-03) and the Remote OK API (checked 2026-12-04), so
the tests run without internet access.

Run from the repository root:

    python -m unittest discover tests
"""

import io
import json
import sys
import urllib.error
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


# The Remote OK feed is a JSON array whose first element is a legal notice.
REMOTEOK_LEGAL_NOTICE = {
    "last_updated": 1764835200,
    "legal": "API Terms of Service: link back to the job's URL on Remote OK and mention Remote OK as a source.",
}


def remoteok_raw(**overrides):
    raw = {
        "slug": "remote-technical-writer-example-co-1100001",
        "id": "1100001",
        "epoch": int(YESTERDAY.timestamp()),
        "date": YESTERDAY.isoformat(),
        "company": "Example &amp; Co",
        "company_logo": "",
        "position": "Technical Writer",
        "tags": ["writing", "docs"],
        "description": "<p>Write our <b>docs</b>.</p>",
        "location": "Worldwide",
        "salary_min": 50000,
        "salary_max": 70000,
        "apply_url": "https://example.com/careers/technical-writer",
        "url": "https://remoteOK.com/remote-jobs/remote-technical-writer-example-co-1100001",
    }
    raw.update(overrides)
    return raw


class GetJsonTests(unittest.TestCase):
    def test_error_responses_are_closed(self):
        """Python 3.14 warns (ResourceWarning) about an HTTPError left open."""
        bodies = [io.BytesIO(b"error"), io.BytesIO(b"error")]
        errors = [urllib.error.HTTPError("https://example.com", 503, "error", {}, body) for body in bodies]
        with mock.patch("urllib.request.urlopen", side_effect=errors), mock.patch("time.sleep"):
            with self.assertRaises(urllib.error.HTTPError):
                fetch_jobs.get_json("https://example.com")
        self.assertTrue(all(body.closed for body in bodies))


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


class RemoteOKTests(unittest.TestCase):
    def test_legal_notice_is_skipped(self):
        feed = [REMOTEOK_LEGAL_NOTICE, remoteok_raw(), remoteok_raw(id="1100002", position="Editor")]
        with mock.patch.object(fetch_jobs, "get_json", return_value=feed):
            jobs = fetch_jobs.fetch_remoteok()
        self.assertEqual([job.id for job in jobs], ["remoteok:1100001", "remoteok:1100002"])

    def test_fields_are_normalized(self):
        job = fetch_jobs.remoteok_to_job(remoteok_raw())
        self.assertEqual(job.source, "remoteok")
        self.assertEqual(job.title, "Technical Writer")
        self.assertEqual(job.company, "Example & Co")
        self.assertEqual(job.posted_at, to_iso_for(YESTERDAY))
        self.assertIsNone(job.expires_at)
        self.assertEqual((job.salary_min, job.salary_max, job.salary_currency, job.salary_period),
                         (50000, 70000, "USD", "annual"))
        self.assertEqual(job.categories, ["writing", "docs"])
        self.assertEqual(job.description, "Write our docs.")

    def test_apply_url_is_the_remoteok_job_page(self):
        job = fetch_jobs.remoteok_to_job(remoteok_raw())
        self.assertEqual(job.apply_url, remoteok_raw()["url"])
        self.assertNotEqual(job.apply_url, remoteok_raw()["apply_url"])

    def test_zero_salary_means_no_salary(self):
        job = fetch_jobs.remoteok_to_job(remoteok_raw(salary_min=0, salary_max=0))
        self.assertEqual((job.salary_min, job.salary_max, job.salary_currency, job.salary_period),
                         (None, None, None, None))

    def test_date_is_used_when_epoch_is_missing(self):
        job = fetch_jobs.remoteok_to_job(remoteok_raw(epoch=None))
        self.assertEqual(job.posted_at, to_iso_for(YESTERDAY))

    def test_worldwide_words(self):
        for location in ("Worldwide", "Anywhere", "Remote", "remote", "Anywhere in the World",
                         "Remote, Worldwide", "Work from anywhere"):
            with self.subTest(location=location):
                self.assertEqual(fetch_jobs.remoteok_scope(location), (fetch_jobs.WORLDWIDE, []))

    def test_country_or_region_is_restricted(self):
        cases = {
            "US Only": ["US Only"],
            "Remote, Europe": ["Remote", "Europe"],
            "Worldwide (US timezones)": ["Worldwide (US timezones)"],
            "Canada / USA": ["Canada", "USA"],
            "Remote only": ["Remote only"],
        }
        for location, places in cases.items():
            with self.subTest(location=location):
                self.assertEqual(fetch_jobs.remoteok_scope(location), (fetch_jobs.RESTRICTED, places))

    def test_empty_location_is_unclear(self):
        for location in ("", "   ", None):
            with self.subTest(location=location):
                self.assertEqual(fetch_jobs.remoteok_scope(location), (fetch_jobs.UNCLEAR, []))

    def test_credit_names_remote_ok(self):
        self.assertEqual(fetch_jobs.CREDITS["remoteok"], {"name": "Remote OK", "url": "https://remoteok.com"})


class MainTests(unittest.TestCase):
    def test_one_failing_source_still_saves_the_other(self):
        good_job = fetch_jobs.himalayas_to_job(
            himalayas_raw(pubDate=int(datetime.now(timezone.utc).timestamp()))
        )
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(
            fetch_jobs, "fetch_himalayas", return_value=[good_job]
        ), mock.patch.object(fetch_jobs, "fetch_jobicy", side_effect=OSError("down")), mock.patch.object(
            fetch_jobs, "fetch_remoteok", return_value=[]
        ):
            exit_code = fetch_jobs.main(["--out", folder])
            saved = json.loads(next(Path(folder).glob("jobs-*.json")).read_text())

        self.assertEqual(exit_code, 0)
        self.assertEqual(saved["sources"], {"himalayas": 1, "jobicy": "failed", "remoteok": 0})
        self.assertEqual(saved["job_count"], 1)
        self.assertIn("credits", saved)

    def test_all_sources_failing_returns_error(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(
            fetch_jobs, "fetch_himalayas", side_effect=OSError("down")
        ), mock.patch.object(fetch_jobs, "fetch_jobicy", side_effect=OSError("down")), mock.patch.object(
            fetch_jobs, "fetch_remoteok", side_effect=OSError("down")
        ):
            self.assertEqual(fetch_jobs.main(["--out", folder]), 1)
            self.assertEqual(list(Path(folder).iterdir()), [])


def to_iso_for(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


if __name__ == "__main__":
    unittest.main()
