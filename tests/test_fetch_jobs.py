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
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collector"))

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


class HimalayasCountryQueryTests(unittest.TestCase):
    """ADR 0008: one extra query for jobs restricted to countries that include
    a can_work_from country."""

    def pages(self, *pages):
        """Fake search responses, one per page, then an empty page."""
        return [{"jobs": list(page)} for page in pages] + [{"jobs": []}]

    def test_worldwide_query_parameters(self):
        with mock.patch.object(fetch_jobs, "get_json", side_effect=self.pages([himalayas_raw()])) as get, \
                mock.patch("time.sleep"):
            fetch_jobs.fetch_himalayas(LAST_MONTH, 10)
        params = get.call_args_list[0][0][1]
        self.assertEqual(params, {"worldwide": "true", "sort": "recent", "page": 1})

    def test_country_query_parameters(self):
        with mock.patch.object(fetch_jobs, "get_json", side_effect=self.pages([himalayas_raw()])) as get, \
                mock.patch("time.sleep"):
            fetch_jobs.fetch_himalayas(LAST_MONTH, 10, country="Taiwan")
        params = get.call_args_list[0][0][1]
        self.assertEqual(params, {"country": "Taiwan", "exclude_worldwide": "true", "sort": "recent", "page": 1})
        self.assertNotIn("worldwide", params)
        self.assertEqual(get.call_args_list[1][0][1]["page"], 2)

    def test_country_query_stops_at_old_jobs(self):
        old = himalayas_raw(pubDate=int(LAST_MONTH.timestamp()))
        with mock.patch.object(fetch_jobs, "get_json", side_effect=self.pages([old], [old])) as get, \
                mock.patch("time.sleep"):
            fetch_jobs.fetch_himalayas(YESTERDAY - timedelta(days=1), 10, country="Taiwan")
        self.assertEqual(get.call_count, 1)

    def test_country_query_respects_the_page_limit(self):
        recent = [himalayas_raw()]
        with mock.patch.object(fetch_jobs, "get_json", side_effect=self.pages(*[recent] * 5)) as get, \
                mock.patch("time.sleep"):
            jobs = fetch_jobs.fetch_himalayas(LAST_MONTH, 2, country="Taiwan")
        self.assertEqual(get.call_count, 2)
        self.assertTrue(jobs.cut_off)

    def test_a_query_that_ends_before_the_limit_isnt_cut_off(self):
        old = himalayas_raw(pubDate=int(LAST_MONTH.timestamp()))
        for pages in (self.pages([himalayas_raw()]), self.pages([old])):
            with self.subTest(pages=len(pages)), mock.patch.object(fetch_jobs, "get_json", side_effect=pages), \
                    mock.patch("time.sleep"):
                jobs = fetch_jobs.fetch_himalayas(YESTERDAY - timedelta(days=1), 10, country="Taiwan")
            self.assertFalse(jobs.cut_off)

    def test_reads_25_pages_by_default_and_logs_a_cut_off_query(self):
        # main() reads the real clock, so the postings are from an hour ago.
        recent = [himalayas_raw(pubDate=int(datetime.now(timezone.utc).timestamp()) - 3600)]
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(out), \
                mock.patch.object(fetch_jobs, "get_json", side_effect=self.pages(*[recent] * 60)) as get, \
                mock.patch("time.sleep"), \
                mock.patch.object(fetch_jobs, "fetch_jobicy", return_value=[]), \
                mock.patch.object(fetch_jobs, "fetch_remoteok", return_value=[]):
            fetch_jobs.main(["--out", folder, "--include-restricted", "--himalayas-country", "Taiwan"])
            saved = json.loads(next(Path(folder).glob("jobs-*.json")).read_text())
        self.assertEqual(get.call_count, 50)  # 25 worldwide pages, 25 country pages.
        self.assertIn("[himalayas country query 1] reached the page limit (25 pages)", out.getvalue())
        self.assertNotIn("Taiwan", out.getvalue())
        self.assertEqual(saved["cut_off"], ["himalayas", "himalayas:Taiwan"])
        workflow = (ROOT / ".github" / "workflows" / "collect.yml").read_text()
        self.assertIn("Himalayas queries cut off at the page limit", workflow)

    def test_emea_and_apac_job_is_labelled_restricted_to_its_countries(self):
        """A job "open to EMEA and APAC" lists each country by name."""
        countries = ["Germany", "Hungary", "Poland", "United Kingdom", "Japan", "Singapore", "Taiwan"]
        job = fetch_jobs.himalayas_to_job(himalayas_raw(locationRestrictions=countries))
        self.assertEqual(job.location_scope, "restricted")
        self.assertEqual(job.allowed_locations, countries)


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

    def run_with_country(self, country_result):
        """main() with --himalayas-country. country_result is a job list or an exception."""
        now = int(datetime.now(timezone.utc).timestamp())
        worldwide = fetch_jobs.himalayas_to_job(himalayas_raw(pubDate=now))
        shared = ["Hungary", "Japan", "Taiwan", "Germany"]

        def fake_himalayas(since, pages, country=None, hide_ai_training=False):
            if country is None:
                return [worldwide]
            if isinstance(country_result, Exception):
                raise country_result
            return [fetch_jobs.himalayas_to_job(himalayas_raw(
                pubDate=now, guid=f"https://himalayas.app/jobs/{n}", title=f"Docs Writer {n}",
                locationRestrictions=shared)) for n in range(country_result)]

        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(fetch_jobs, "fetch_himalayas", side_effect=fake_himalayas) as himalayas, \
                mock.patch.object(fetch_jobs, "fetch_jobicy", return_value=[]), \
                mock.patch.object(fetch_jobs, "fetch_remoteok", return_value=[]):
            code = fetch_jobs.main(["--out", folder, "--include-restricted", "--himalayas-country", "Taiwan"])
            saved = json.loads(next(Path(folder).glob("jobs-*.json")).read_text())
        return code, saved, himalayas

    def test_country_query_adds_restricted_jobs(self):
        code, saved, himalayas = self.run_with_country(2)
        self.assertEqual(code, 0)
        self.assertEqual(saved["sources"]["himalayas"], 1)
        self.assertEqual(saved["sources"]["himalayas:Taiwan"], 2)
        self.assertEqual(saved["job_count"], 3)
        restricted = [job for job in saved["jobs"] if job["location_scope"] == "restricted"]
        self.assertEqual(len(restricted), 2)
        self.assertTrue(all(job["source"] == "himalayas" for job in saved["jobs"]))  # Same credit.
        self.assertEqual(himalayas.call_count, 2)  # One worldwide query, one country query.

    def test_failing_country_query_keeps_the_worldwide_jobs(self):
        code, saved, _ = self.run_with_country(OSError("down"))
        self.assertEqual(code, 0)
        self.assertEqual(saved["sources"]["himalayas:Taiwan"], "failed")
        self.assertEqual(saved["job_count"], 1)

    def test_no_country_query_by_default(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(fetch_jobs, "fetch_himalayas", return_value=[]) as himalayas, \
                mock.patch.object(fetch_jobs, "fetch_jobicy", return_value=[]), \
                mock.patch.object(fetch_jobs, "fetch_remoteok", return_value=[]):
            fetch_jobs.main(["--out", folder])
        self.assertEqual(himalayas.call_count, 1)


class WorkflowTests(unittest.TestCase):
    def test_every_chosen_country_becomes_a_query(self):
        """ADR 0008: daily_run.py picks at least one country of every tester
        (tests/test_daily_run.py); the workflow passes each one to the collector."""
        workflow = (ROOT / ".github" / "workflows" / "collect.yml").read_text()
        self.assertIn('args+=(--himalayas-country "$country")', workflow)
        self.assertIn('done < "$RUNNER_TEMP/testers/countries.txt"', workflow)

    def test_several_countries_are_separate_queries_numbered_in_the_output(self):
        countries = []

        def fake(since, pages, country=None, hide_ai_training=False):
            countries.append(country)
            return []

        out = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(out), \
                mock.patch.object(fetch_jobs, "fetch_himalayas", side_effect=fake), \
                mock.patch.object(fetch_jobs, "fetch_jobicy", return_value=[]), \
                mock.patch.object(fetch_jobs, "fetch_remoteok", return_value=[]):
            fetch_jobs.main(["--out", folder, "--himalayas-country", "Japan", "--himalayas-country", "Taiwan",
                             "--himalayas-country", "Japan"])
        self.assertEqual(countries, [None, "Japan", "Taiwan"])
        self.assertIn("[himalayas country query 2] fetched 0 postings (worldwide 0, restricted 0, unclear 0)",
                      out.getvalue())
        # The public log never names a tester's country.
        self.assertNotIn("Taiwan", out.getvalue())

    def test_the_log_counts_why_postings_are_unclear(self):
        jobs = [fetch_jobs.himalayas_to_job(himalayas_raw(guid=f"g{n}", title=f"Writer {n}", description=text))
                for n, text in enumerate(["We hire in select countries.", "We hire in approved countries.",
                                          "We cannot hire in Germany.", "Join us."])]
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(out), \
                mock.patch.object(fetch_jobs, "fetch_himalayas", return_value=jobs), \
                mock.patch.object(fetch_jobs, "fetch_jobicy", return_value=[]), \
                mock.patch.object(fetch_jobs, "fetch_remoteok", return_value=[]):
            fetch_jobs.main(["--out", folder, "--include-restricted"])
        self.assertIn("[himalayas] fetched 4 postings (worldwide 1, restricted 0, unclear 3)", out.getvalue())
        self.assertIn("[himalayas] unclear because: rule names no place 2, negation 1", out.getvalue())
        # Rule names and numbers only: no sentence from a posting.
        self.assertNotIn("select countries", out.getvalue())
        self.assertNotIn("Germany", out.getvalue())
        self.assertEqual([job.unclear_reason for job in jobs],
                         ["rule names no place", "rule names no place", "negation", None])

    def test_the_log_counts_unknown_names_in_a_list_of_places(self):
        lists = [["Germany", "Transnistria"], ["Germany", "Transnistria", "Narnia"], ["Germany"]]
        jobs = [fetch_jobs.himalayas_to_job(himalayas_raw(guid=f"g{n}", title=f"Writer {n}",
                                                          locationRestrictions=places))
                for n, places in enumerate(lists)]
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(out), \
                mock.patch.object(fetch_jobs, "fetch_himalayas", return_value=jobs), \
                mock.patch.object(fetch_jobs, "fetch_jobicy", return_value=[]), \
                mock.patch.object(fetch_jobs, "fetch_remoteok", return_value=[]):
            fetch_jobs.main(["--out", folder, "--include-restricted"])
        self.assertIn("[himalayas] restricted, with unknown names in the source's list: 2 jobs, 3 names",
                      out.getvalue())
        # Numbers only: no place from a posting.
        self.assertNotIn("Transnistria", out.getvalue())
        workflow = (ROOT / ".github" / "workflows" / "collect.yml").read_text()
        self.assertIn("job.get('unknown_source_places')", workflow)

    def test_the_run_summary_counts_unclear_jobs_by_rule(self):
        workflow = (ROOT / ".github" / "workflows" / "collect.yml").read_text()
        self.assertIn("| Unclear because | Jobs |", workflow)
        self.assertIn('job.get("unclear_reason")', workflow)

    def test_sends_the_himalayas_key_as_a_header_only_when_set(self):
        with mock.patch.dict("os.environ", {"HIMALAYAS_API_KEY": "hk_secret"}):
            self.assertEqual(fetch_jobs.himalayas_headers(), {"Authorization": "Bearer hk_secret"})
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(fetch_jobs.himalayas_headers(), {})


def to_iso_for(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


if __name__ == "__main__":
    unittest.main()
