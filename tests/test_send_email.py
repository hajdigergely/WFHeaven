"""Tests for mailer/send_email.py. The HTTP call to Resend is always mocked.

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
from io import StringIO
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "mailer"))

import send_email  # noqa: E402

KEY = "re_secret_key_123"
TO = "me@example.org"
CREDITS = {"himalayas": {"name": "Himalayas", "url": "https://himalayas.app"}}


def pick(**job_overrides):
    job = {
        "id": "himalayas:1",
        "source": "himalayas",
        "title": "Technical Writer",
        "company": "Example Co",
        "apply_url": "https://himalayas.app/companies/example/jobs/1",
        "salary_min": 45000,
        "salary_max": 60000,
        "salary_currency": "USD",
        "salary_period": "annual",
    }
    job.update(job_overrides)
    assessment = {
        "matched_titles": {"technical writer": 10},
        "matched_skills": {"kcs": 4},
        "matched_languages": {},
        "matched_levels": ["junior"],
        "experience": "asks 2-4 years; mentions junior",
    }
    return {"job": job, "assessment": assessment}


def near_miss():
    job = pick(id="himalayas:2", title="Support Specialist", apply_url="https://himalayas.app/jobs/2")["job"]
    return {"job": job, "assessment": {"matched_skills": {"confluence": 4}, "matched_languages": {"japanese": 5}}}


def picks_data(picks=None, misses=None):
    return {
        "date": "2026-12-05",
        "credits": CREDITS,
        "picks": [pick()] if picks is None else picks,
        "near_misses": [near_miss()] if misses is None else misses,
    }


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def ok_response(*args, **kwargs):
    return FakeResponse(b'{"id": "email-123"}')


def http_error(code, body):
    return urllib.error.HTTPError(send_email.RESEND_URL, code, "error", {}, io.BytesIO(json.dumps(body).encode()))


class BuildEmailTests(unittest.TestCase):
    def test_subject(self):
        self.assertEqual(send_email.subject_for(picks_data(), False), "WFHeaven picks: 2026-12-05 (1 job)")
        data = picks_data(picks=[pick(), pick(id="himalayas:3")])
        self.assertEqual(send_email.subject_for(data, False), "WFHeaven picks: 2026-12-05 (2 jobs)")
        self.assertTrue(send_email.subject_for(data, True).startswith("[Test] "))

    def test_each_pick_has_everything_required(self):
        for body in (send_email.build_text(picks_data(), False), send_email.build_html(picks_data(), False)):
            self.assertIn("Technical Writer", body)
            self.assertIn("Example Co", body)
            self.assertIn("USD 45,000–60,000 a year", body)
            self.assertIn("technical writer", body)  # Why it fits: title.
            self.assertIn("kcs", body)  # Why it fits: skills.
            self.assertIn("asks 2-4 years; mentions junior", body)  # Experience signal.
            self.assertIn("https://himalayas.app/companies/example/jobs/1", body)  # Apply link.
            self.assertIn("Himalayas", body)  # Source credit.
            self.assertIn("https://himalayas.app", body)

    def test_near_misses_are_listed(self):
        text = send_email.build_text(picks_data(), False)
        self.assertIn("Near misses", text)
        self.assertIn("Support Specialist", text)
        self.assertIn("confluence, japanese", text)

    def test_no_picks_still_makes_an_email(self):
        data = picks_data(picks=[])
        self.assertEqual(send_email.subject_for(data, False), "WFHeaven picks: 2026-12-05 (0 jobs)")
        text = send_email.build_text(data, False)
        self.assertIn("No new jobs matched your profile", text)
        self.assertIn("Support Specialist", text)  # Near misses still shown.
        self.assertIn("No new picks", send_email.build_html(data, False))

    def test_html_escapes_job_text(self):
        data = picks_data(picks=[pick(title="<script>alert(1)</script>", company="A & B")])
        body = send_email.build_html(data, False)
        self.assertNotIn("<script>", body)
        self.assertIn("&lt;script&gt;", body)
        self.assertIn("A &amp; B", body)

    def test_only_web_links_are_used(self):
        data = picks_data(picks=[pick(apply_url="javascript:alert(1)")])
        self.assertNotIn("javascript:", send_email.build_html(data, False))
        self.assertIn("link missing", send_email.build_text(data, False))

    def test_salary_formats(self):
        self.assertEqual(send_email.salary_text({"salary_min": 28, "salary_max": 34, "salary_currency": "USD",
                                                 "salary_period": "hourly"}), "USD 28–34 an hour")
        self.assertEqual(send_email.salary_text({"salary_min": 3000, "salary_currency": "EUR",
                                                 "salary_period": "monthly"}), "EUR 3,000 a month")
        self.assertEqual(send_email.salary_text({}), "Not listed")

    def test_test_email_says_so(self):
        self.assertIn("These jobs aren't real", send_email.build_text(picks_data(), True))
        self.assertIn("These jobs aren't real", send_email.build_html(picks_data(), True))


class SendTests(unittest.TestCase):
    def test_request_shape(self):
        with mock.patch("urllib.request.urlopen", side_effect=ok_response) as urlopen:
            email_id = send_email.send_email(KEY, "WFHeaven <onboarding@resend.dev>", TO, "Subject", "<p>Hi</p>",
                                             "Hi", key="wfheaven-daily/abc")
        self.assertEqual(email_id, "email-123")
        request = urlopen.call_args[0][0]
        self.assertEqual(request.full_url, "https://api.resend.com/emails")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {KEY}")
        self.assertTrue(request.get_header("User-agent").startswith("WFHeaven/"))
        self.assertEqual(request.get_header("Idempotency-key"), "wfheaven-daily/abc")
        body = json.loads(request.data)
        self.assertEqual(body["to"], [TO])
        self.assertEqual((body["subject"], body["html"], body["text"]), ("Subject", "<p>Hi</p>", "Hi"))

    def test_error_message_hides_key_and_addresses(self):
        error = http_error(403, {"name": "validation_error", "message":
                                 f"You can only send testing emails to your own email address ({TO}). {KEY}"})
        with mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(send_email.SendError) as caught:
                send_email.send_email(KEY, "a@b.dev", TO, "s", "h", "t")
        message = str(caught.exception)
        self.assertIn("403 validation_error", message)
        self.assertNotIn(TO, message)
        self.assertNotIn(KEY, message)

    def test_error_response_is_closed(self):
        """Python 3.14 warns (ResourceWarning) about an HTTPError left open."""
        body = io.BytesIO(b'{"name": "validation_error"}')
        error = urllib.error.HTTPError(send_email.RESEND_URL, 422, "error", {}, body)
        with mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(send_email.SendError):
                send_email.send_email(KEY, "a@b.dev", TO, "s", "h", "t")
        self.assertTrue(body.closed)

    def test_server_error_is_retried_once(self):
        responses = [http_error(503, {"name": "service_unavailable"}), ok_response()]
        with mock.patch("urllib.request.urlopen", side_effect=responses) as urlopen, \
                mock.patch("time.sleep"):
            self.assertEqual(send_email.send_email(KEY, "a@b.dev", TO, "s", "h", "t"), "email-123")
        self.assertEqual(urlopen.call_count, 2)

    def test_client_error_is_not_retried(self):
        with mock.patch("urllib.request.urlopen", side_effect=http_error(422, {"name": "missing_required_field"})) \
                as urlopen, mock.patch("time.sleep"):
            with self.assertRaises(send_email.SendError):
                send_email.send_email(KEY, "a@b.dev", TO, "s", "h", "t")
        self.assertEqual(urlopen.call_count, 1)

    def test_a_used_idempotency_key_means_already_sent(self):
        # What Resend answered on 2026-12-05, when a second run the same day
        # sent a different email with the same tester-and-date key.
        error = http_error(409, {"name": "invalid_idempotent_request",
                                 "message": "This idempotency key has been used ..."})
        with mock.patch("urllib.request.urlopen", side_effect=error) as urlopen, mock.patch("time.sleep"):
            with self.assertRaises(send_email.AlreadySent):
                send_email.send_email(KEY, "a@b.dev", TO, "s", "h", "t", key="wfheaven-daily/a/2026-12-05")
        self.assertEqual(urlopen.call_count, 1)

    def test_other_conflicts_are_still_failures(self):
        error = http_error(409, {"name": "concurrent_idempotent_requests"})
        with mock.patch("urllib.request.urlopen", side_effect=error), mock.patch("time.sleep"):
            with self.assertRaises(send_email.SendError) as caught:
                send_email.send_email(KEY, "a@b.dev", TO, "s", "h", "t", key="k")
        self.assertNotIsInstance(caught.exception, send_email.AlreadySent)

    def test_network_error_after_retry_fails(self):
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("down")), \
                mock.patch("time.sleep"):
            with self.assertRaisesRegex(send_email.SendError, "Couldn't reach Resend"):
                send_email.send_email(KEY, "a@b.dev", TO, "s", "h", "t")

    def test_same_email_gets_same_idempotency_key(self):
        first = send_email.idempotency_key("s", "body")
        self.assertEqual(first, send_email.idempotency_key("s", "body"))
        self.assertNotEqual(first, send_email.idempotency_key("s", "other body"))
        self.assertLessEqual(len(first), 256)


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.picks_file = Path(self.folder.name, "picks.json")
        self.picks_file.write_text(json.dumps(picks_data()))

    def tearDown(self):
        self.folder.cleanup()

    def run_main(self, *args, env=None, urlopen=ok_response):
        out, err = StringIO(), StringIO()
        environment = {"RESEND_API_KEY": KEY, "WFHEAVEN_TO_EMAIL": TO} if env is None else env
        with mock.patch.dict(os.environ, environment, clear=True), \
                mock.patch("urllib.request.urlopen", side_effect=urlopen) as opener, \
                mock.patch("time.sleep"), redirect_stdout(out), redirect_stderr(err):
            code = send_email.main([str(self.picks_file), *args])
        return code, out.getvalue() + err.getvalue(), opener

    def test_sends_and_prints_counts_only(self):
        code, printed, opener = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(printed.strip(), "Email sent (picks: 1, worth checking: 0, AI-training gigs: 0, near misses: 1).")
        request = opener.call_args[0][0]
        self.assertTrue(request.get_header("Idempotency-key").startswith("wfheaven-daily/"))
        self.assertEqual(json.loads(request.data)["from"], "WFHeaven <picks@wfheaven.app>")

    def test_failure_returns_error_and_prints_no_secrets(self):
        error = http_error(403, {"name": "validation_error", "message": f"Only to {TO}"})
        code, printed, _ = self.run_main(urlopen=error)
        self.assertEqual(code, 1)
        self.assertIn("Sending failed", printed)
        for secret in (KEY, TO, "Technical Writer", "himalayas.app"):
            self.assertNotIn(secret, printed)

    def test_missing_secrets_fail_without_sending(self):
        code, printed, opener = self.run_main(env={})
        self.assertEqual(code, 1)
        self.assertIn("RESEND_API_KEY and WFHEAVEN_TO_EMAIL are missing", printed)
        opener.assert_not_called()

    def test_test_email_has_no_idempotency_key(self):
        code, _, opener = self.run_main("--test")
        self.assertEqual(code, 0)
        request = opener.call_args[0][0]
        self.assertIsNone(request.get_header("Idempotency-key"))
        self.assertTrue(json.loads(request.data)["subject"].startswith("[Test] "))

    def test_preview_writes_files_and_sends_nothing(self):
        preview = Path(self.folder.name, "preview")
        code, _, opener = self.run_main("--preview", str(preview), env={})
        self.assertEqual(code, 0)
        opener.assert_not_called()
        self.assertIn("Subject: WFHeaven picks: 2026-12-05 (1 job)", (preview / "email.txt").read_text())
        self.assertIn("<h1", (preview / "email.html").read_text())


class SampleJobsTests(unittest.TestCase):
    def test_sample_jobs_make_picks_and_near_misses(self):
        sys.path.insert(0, str(ROOT / "ranker"))
        import rank_jobs

        data = json.loads((ROOT / "samples" / "jobs-sample.json").read_text())
        profile = rank_jobs.load_profile(ROOT / "profiles" / "gergely.yaml")
        picks, assessments = rank_jobs.rank_jobs(data["jobs"], profile)
        self.assertGreaterEqual(len(picks), 2)
        self.assertGreaterEqual(len(rank_jobs.near_misses(data["jobs"], assessments)), 1)
        for job in data["jobs"]:
            self.assertIn("Fictional sample job", job["description"])
            self.assertTrue(job["apply_url"].startswith("https://example.com/"))



class TesterEmailTests(unittest.TestCase):
    """Phase 2 of the demo: the footer, the unsubscribe headers, and sources whose descriptions are never quoted."""

    UNSUBSCRIBE = "https://wfheaven.app/leave#" + "a" * 32 + "." + "b" * 32

    def test_footer_says_why_and_links_to_unsubscribe(self):
        data = picks_data()
        text = send_email.build_text(data, False, self.UNSUBSCRIBE)
        html = send_email.build_html(data, False, self.UNSUBSCRIBE)
        self.assertIn("You get this email because you signed up for WFHeaven's invite-only demo.", text)
        self.assertIn(f"Unsubscribe and delete my data: {self.UNSUBSCRIBE}", text)
        self.assertIn(f'<a href="{self.UNSUBSCRIBE}">Unsubscribe and delete my data</a>', html)
        self.assertNotIn("Unsubscribe", send_email.build_text(data, False))

    def test_sends_reply_to_and_extra_headers(self):
        with mock.patch("urllib.request.urlopen", side_effect=ok_response) as urlopen:
            send_email.send_email(KEY, "WFHeaven <picks@wfheaven.app>", TO, "s", "h", "t",
                                  reply_to="privacy@wfheaven.app",
                                  headers={"List-Unsubscribe": "<https://wfheaven.app/leave?t=x>",
                                           "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"})
        body = json.loads(urlopen.call_args[0][0].data)
        self.assertEqual(body["reply_to"], "privacy@wfheaven.app")
        self.assertEqual(body["headers"]["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click")

    def test_remote_ok_jobs_never_show_description_text(self):
        """docs/sources.md: a Remote OK job shows its title, company, salary,
        location label, the "Remote OK" credit, and a link to its page, but no
        text from its description."""
        quote_location = "Candidates must be based in the EMEA region (Remote OK description)."
        quote_hours = "You must overlap 9am to 5pm Pacific time (Remote OK description)."
        quote_years = "asks 3-5 years of documentation experience"
        remote_ok = pick(id="remoteok:9", source="remoteok", apply_url="https://remoteok.com/remote-jobs/9")
        remote_ok["assessment"].update(location="open to EMEA", timezone_requirement=quote_hours,
                                       location_evidence=quote_location, experience=f"{quote_years}; mentions junior")
        unclear = pick(id="remoteok:10", source="remoteok", apply_url="https://remoteok.com/remote-jobs/10")
        unclear["assessment"].update(location_evidence=quote_location, timezone_requirement=quote_hours)
        data = {"date": "2026-12-05", "picks": [remote_ok], "worth_checking": [unclear],
                "ai_training_gigs": [remote_ok], "near_misses": [],
                "credits": {"remoteok": {"name": "Remote OK", "url": "https://remoteok.com"}}}
        for body in (send_email.build_text(data, False), send_email.build_html(data, False)):
            for quote in (quote_location, quote_hours, quote_years):
                self.assertNotIn(quote, body)
            self.assertIn("USD 45,000–60,000 a year", body)  # A factual field, not description text.
            self.assertIn("Technical Writer", body)
            self.assertIn("open to EMEA", body)
            self.assertIn("Remote OK", body)
            self.assertIn("https://remoteok.com/remote-jobs/9", body)
            self.assertIn("certain working hours", body)
            self.assertNotIn("nofollow", body)

    def test_remote_ok_location_field_is_still_shown(self):
        unclear = pick(id="remoteok:10", source="remoteok")
        unclear["assessment"]["location_evidence"] = 'Remote OK location field: "Planet Earth"'
        self.assertEqual(send_email.evidence_text(unclear["job"], unclear["assessment"]),
                         'Remote OK location field: "Planet Earth"')

    def test_other_sources_keep_their_quotes(self):
        himalayas = pick()
        himalayas["assessment"]["timezone_requirement"] = "Overlap with CET hours."
        self.assertIn(("Watch out", "Overlap with CET hours."),
                      send_email.location_lines(himalayas["assessment"], himalayas["job"]))

if __name__ == "__main__":
    unittest.main()
