"""Tests for the testers' daily run: daily/daily_run.py, daily/d1.py, and
daily/add_tester.py.

D1 is faked with SQLite in memory, built from the Worker's real migrations,
and Resend is always mocked. Nothing here calls Cloudflare or Resend.

Run from the repository root:

    python -m unittest discover tests
"""

import io
import json
import re
import sqlite3
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "daily"))

import add_tester  # noqa: E402
import d1  # noqa: E402
import daily_run  # noqa: E402
import send_email  # noqa: E402  (daily_run puts mailer/ on the path)
from rank_jobs import load_profile, profile_from_dict  # noqa: E402

TODAY = date(2026, 12, 5)
KEYS = {"resend": "re_test_key", "unsubscribe": "leave-test-key", "hash": "hash-test-key"}
GERGELY = __import__("yaml").safe_load((ROOT / "profiles" / "gergely.yaml").read_text())


class FakeD1:
    """D1's query() on SQLite, with the Worker's migrations. D1 numbers parameters ?1, ?2, like SQLite."""

    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        for migration in sorted((ROOT / "demo" / "migrations").glob("*.sql")):
            self.db.executescript(migration.read_text())
        self.fail_on = None

    def query(self, sql, params=()):
        if self.fail_on and self.fail_on in sql:
            raise d1.D1Error("D1 answered 500")
        rows = [dict(row) for row in self.db.execute(sql, list(params)).fetchall()]
        self.db.commit()
        return rows

    def add(self, tester_id, email, profile=None, status="active", role="tester", created="2026-12-01T00:00:00+00:00"):
        self.db.execute(
            "INSERT INTO testers (id, email, status, role, profile, consent_version, consented_at, created_at, confirmed_at) "
            "VALUES (?, ?, ?, ?, ?, 'signup-1', ?, ?, ?)",
            [tester_id, email, status, role, json.dumps(profile if profile is not None else GERGELY), created, created, created],
        )
        self.db.commit()


def new_db(test):
    """A FakeD1 that's closed when the test ends."""
    db = FakeD1()
    test.addCleanup(db.db.close)
    return db


def job(job_id, title="Technical Writer", source="himalayas", **extra):
    return {
        "id": job_id, "source": source, "title": title, "company": "Example Co",
        "apply_url": f"https://example.com/{job_id}", "posted_at": "2026-12-04T10:00:00+00:00",
        "location_scope": "worldwide", "allowed_locations": [], "description": "Write docs in Confluence.",
        "salary_min": 50000, "salary_max": 60000, "salary_currency": "USD", "salary_period": "annual",
        **extra,
    }


JOBS = {"credits": {"himalayas": {"name": "Himalayas", "url": "https://himalayas.app"}},
        "jobs": [job("himalayas:1"), job("himalayas:2", "Knowledge Base Specialist")]}


class KeysAndLinksTests(unittest.TestCase):
    def test_leave_token_matches_the_worker(self):
        # The same value is checked in demo/test/signup.test.ts.
        tester_id = "0123456789abcdef0123456789abcdef"
        self.assertEqual(daily_run.leave_token("leave-test-key", tester_id),
                         f"{tester_id}.79d0e1494ac800ee53504f621d72abdd")

    def test_unsubscribe_links_keep_the_token_out_of_the_page_address(self):
        page, one_click = daily_run.unsubscribe_links("k", "a" * 32)
        self.assertRegex(page, r"^https://wfheaven\.app/leave#a{32}\.[0-9a-f]{32}$")
        self.assertRegex(one_click, r"^https://wfheaven\.app/leave\?t=a{32}\.[0-9a-f]{32}$")

    def test_keyed_hash_depends_on_the_key_and_the_tester(self):
        base = daily_run.keyed_hash("k", "t1", "himalayas:1")
        self.assertRegex(base, r"^[0-9a-f]{64}$")
        self.assertNotEqual(base, daily_run.keyed_hash("other", "t1", "himalayas:1"))
        self.assertNotEqual(base, daily_run.keyed_hash("k", "t2", "himalayas:1"))


class ChooseCountriesTests(unittest.TestCase):
    def profiles(self, *lists):
        return [profile_from_dict({"target_titles": {"writer": 1}, "can_work_from": list(c)}) for c in lists]

    def test_one_tester_queries_all_their_countries(self):
        # ADR 0008's Taiwan query stays for the maintainer's profile.
        countries, left_out = daily_run.choose_countries([load_profile(ROOT / "profiles" / "gergely.yaml")])
        self.assertEqual(countries, ["Hungary", "Japan", "Taiwan"])
        self.assertEqual(left_out, 0)

    def test_every_tester_gets_a_country_first(self):
        profiles = self.profiles(["Hungary", "Japan"], ["Japan"], ["Brazil", "Chile"], ["Chile"])
        countries, left_out = daily_run.choose_countries(profiles, cap=2)
        self.assertEqual(countries, ["Chile", "Japan"])
        self.assertEqual(left_out, 2)

    def test_shared_countries_come_first_after_that(self):
        profiles = self.profiles(["Japan", "Taiwan"], ["Taiwan", "Japan", "Hungary"], ["Taiwan"])
        countries, _ = daily_run.choose_countries(profiles)
        self.assertEqual(countries, ["Taiwan", "Japan", "Hungary"])

    def test_no_testers_no_queries(self):
        self.assertEqual(daily_run.choose_countries([]), ([], 0))

    def test_hide_ai_training_only_when_everyone_hides(self):
        hide = profile_from_dict({"target_titles": {"a": 1}, "ai_training": "hide"})
        show = profile_from_dict({"target_titles": {"a": 1}, "ai_training": "separate"})
        self.assertTrue(daily_run.hide_ai_training([hide, hide]))
        self.assertFalse(daily_run.hide_ai_training([hide, show]))
        self.assertFalse(daily_run.hide_ai_training([]))


class PrepareTests(unittest.TestCase):
    def test_writes_active_testers_and_skips_broken_profiles(self):
        db = new_db(self)
        db.add("a" * 32, "one@example.com")
        db.add("b" * 32, "two@example.com", {"target_titles": {}})  # Breaks the rules.
        db.add("c" * 32, "three@example.com", status="pending", created="2026-12-04T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as folder:
            counts = daily_run.prepare(db, Path(folder), TODAY)
            testers = json.loads((Path(folder) / "testers.json").read_text())
            countries = (Path(folder) / "countries.txt").read_text().splitlines()
            hide = (Path(folder) / "hide_ai_training.txt").read_text().strip()
        self.assertEqual(counts, {"testers": 1, "profiles_skipped": 1, "country_queries": 3, "countries_left_out": 0})
        self.assertEqual([t["email"] for t in testers], ["one@example.com"])
        self.assertEqual(countries, ["Hungary", "Japan", "Taiwan"])
        self.assertEqual(hide, "false")

    def test_deletes_old_sign_ups_and_old_hashes(self):
        db = new_db(self)
        db.add("a" * 32, "old@example.com", status="pending", created="2026-11-20T00:00:00+00:00")
        db.add("b" * 32, "new@example.com", status="pending", created="2026-12-04T00:00:00+00:00")
        db.add("c" * 32, "active@example.com")
        db.query("INSERT INTO sent_jobs VALUES (?1, 'old', '2026-09-01'), (?1, 'new', '2026-12-01')", ["c" * 32])
        with tempfile.TemporaryDirectory() as folder:
            daily_run.prepare(db, Path(folder), TODAY)
        self.assertEqual([r["email"] for r in db.query("SELECT email FROM testers ORDER BY email")],
                         ["active@example.com", "new@example.com"])
        self.assertEqual([r["job_hash"] for r in db.query("SELECT job_hash FROM sent_jobs")], ["new"])


class SendTests(unittest.TestCase):
    def setUp(self):
        self.db = new_db(self)
        self.db.add("a" * 32, "one@example.com", role="maintainer")
        self.db.add("b" * 32, "two@example.com", {**GERGELY, "target_titles": {"knowledge base": 10}})
        self.testers = [
            {"id": r["id"], "email": r["email"], "role": r["role"], "profile": json.loads(r["profile"])}
            for r in self.db.query("SELECT * FROM testers ORDER BY email DESC")
        ]
        self.sent = []

    def fake_send(self, failing=(), already=()):
        def send(api_key, sender, to, subject, html, text, key=None, retries=1, reply_to=None, headers=None):
            if to in failing:
                raise send_email.SendError("Resend answered 500")
            if to in already:
                raise send_email.AlreadySent("Resend answered 409 invalid_idempotent_request")
            self.sent.append({"to": to, "subject": subject, "html": html, "text": text, "key": key,
                              "reply_to": reply_to, "headers": headers, "sender": sender})
            return "email-id"
        return mock.patch.object(daily_run, "send_email", side_effect=send)

    def test_one_email_per_tester_with_an_unsubscribe_footer_and_headers(self):
        with self.fake_send():
            counts = daily_run.send(self.db, self.testers, JOBS, TODAY, keys=KEYS)
        self.assertEqual(counts["sent"], 2)
        self.assertEqual(counts["failed"], 0)
        self.assertEqual(sorted(e["to"] for e in self.sent), ["one@example.com", "two@example.com"])
        email = next(e for e in self.sent if e["to"] == "one@example.com")
        page, one_click = daily_run.unsubscribe_links("leave-test-key", "a" * 32)
        self.assertEqual(email["headers"], {"List-Unsubscribe": f"<{one_click}>",
                                            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"})
        self.assertEqual(email["reply_to"], "privacy@wfheaven.app")
        self.assertEqual(email["sender"], "WFHeaven <picks@wfheaven.app>")
        self.assertEqual(email["key"], f"wfheaven-daily/{'a' * 32}/2026-12-05")
        self.assertIn(f"Unsubscribe and delete my data: {page}", email["text"])
        self.assertIn("signed up for WFHeaven's invite-only demo", email["text"])
        self.assertIn(page, email["html"])

    def test_ranks_each_tester_with_their_own_profile(self):
        with self.fake_send():
            daily_run.send(self.db, self.testers, JOBS, TODAY, keys=KEYS)
        two = next(e for e in self.sent if e["to"] == "two@example.com")
        self.assertIn("Knowledge Base Specialist", two["text"])
        self.assertNotIn("1. Technical Writer", two["text"])

    def test_remembers_keyed_hashes_and_skips_them_the_next_day(self):
        with self.fake_send():
            daily_run.send(self.db, self.testers, JOBS, TODAY, keys=KEYS)
        rows = self.db.query("SELECT tester_id, job_hash, day FROM sent_jobs WHERE tester_id = ?1", ["a" * 32])
        self.assertEqual({r["job_hash"] for r in rows},
                         {daily_run.keyed_hash("hash-test-key", "a" * 32, j) for j in ("himalayas:1", "himalayas:2")})
        self.assertFalse(any("himalayas" in r["job_hash"] for r in rows))
        self.sent.clear()
        with self.fake_send():
            counts = daily_run.send(self.db, self.testers, JOBS, date(2026, 12, 6), keys=KEYS)
        self.assertEqual(counts["picks"], 0)
        self.assertEqual(counts["sent"], 2)  # An email every day, even with no picks.

    def test_a_failed_email_doesnt_stop_the_others_and_isnt_remembered(self):
        err = io.StringIO()
        with self.fake_send(failing={"one@example.com"}), redirect_stderr(err):
            counts = daily_run.send(self.db, self.testers, JOBS, TODAY, keys=KEYS)
        self.assertEqual((counts["sent"], counts["failed"]), (1, 1))
        self.assertRegex(err.getvalue(), r"^Tester [12]: email not sent: Resend answered 500\n$")
        self.assertNotIn("one@example.com", err.getvalue())
        self.assertEqual(self.db.query("SELECT * FROM sent_jobs WHERE tester_id = ?1", ["a" * 32]), [])

    def test_a_second_run_the_same_day_skips_testers_already_emailed(self):
        # 2026-12-05: a run started by hand emailed the maintainer, and the
        # late scheduled run then failed on Resend's 409 for the same key.
        err = io.StringIO()
        with self.fake_send(already={"one@example.com"}), redirect_stderr(err):
            counts = daily_run.send(self.db, self.testers, JOBS, TODAY, keys=KEYS)
        self.assertEqual((counts["sent"], counts["already_sent"], counts["failed"]), (1, 1, 0))
        self.assertRegex(err.getvalue(), r"^Tester [12]: already emailed today, skipped\.\n$")
        self.assertNotIn("one@example.com", err.getvalue())
        # Not sent by this run, so this run remembers nothing for them.
        self.assertEqual(self.db.query("SELECT * FROM sent_jobs WHERE tester_id = ?1", ["a" * 32]), [])

    def test_adds_up_why_jobs_werent_picked_over_all_testers(self):
        with self.fake_send():
            counts = daily_run.send(self.db, self.testers, JOBS, TODAY, keys=KEYS)
        expected = {}
        for tester in self.testers:
            profile = daily_run.profile_from_dict(tester["profile"])
            for reason, n in daily_run.rank_result(JOBS["jobs"], JOBS["credits"], profile, TODAY)["excluded"].items():
                expected[reason] = expected.get(reason, 0) + n
        self.assertEqual(counts["excluded"], expected)
        self.assertTrue(expected)
        # Rule names and numbers only: never a job, a title, or a country.
        for value in counts["excluded"]:
            self.assertNotIn(value, json.dumps(JOBS["jobs"]))
        self.assertTrue(all(isinstance(n, int) for n in counts["excluded"].values()))

    def test_counts_picks_that_couldnt_be_remembered(self):
        self.db.fail_on = "INSERT OR IGNORE"
        with self.fake_send():
            counts = daily_run.send(self.db, self.testers, JOBS, TODAY, keys=KEYS)
        self.assertEqual((counts["sent"], counts["not_remembered"]), (2, 2))

    def test_test_mode_emails_only_the_maintainer_and_touches_no_memory(self):
        with self.fake_send():
            counts = daily_run.send(None, self.testers, JOBS, TODAY, keys={**KEYS, "hash": ""}, test=True)
        self.assertEqual(counts["testers"], 1)
        self.assertEqual([e["to"] for e in self.sent], ["one@example.com"])
        self.assertTrue(self.sent[0]["subject"].startswith("[Test]"))
        self.assertIsNone(self.sent[0]["key"])


class CommandLineTests(unittest.TestCase):
    def run_main(self, args, env):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict("os.environ", env, clear=True), redirect_stdout(out), redirect_stderr(err):
            code = daily_run.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_missing_secrets_are_named_never_shown(self):
        code, _, err = self.run_main(["send", "x.json", "--testers", "t.json"], {"RESEND_API_KEY": "re_secret"})
        self.assertEqual(code, 1)
        self.assertIn("UNSUBSCRIBE_KEY", err)
        self.assertIn("WFHEAVEN_HASH_KEY", err)
        self.assertNotIn("re_secret", err)

    def test_send_prints_counts_only_and_writes_a_summary(self):
        db = new_db(self)
        db.add("a" * 32, "private@example.com", role="maintainer")
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            testers = [{"id": "a" * 32, "email": "private@example.com", "role": "maintainer", "profile": GERGELY}]
            (folder / "testers.json").write_text(json.dumps(testers))
            (folder / "jobs.json").write_text(json.dumps(JOBS))
            env = {"RESEND_API_KEY": "re_secret", "UNSUBSCRIBE_KEY": "u", "WFHEAVEN_HASH_KEY": "h",
                   "CLOUDFLARE_ACCOUNT_ID": "acc", "CLOUDFLARE_API_TOKEN": "cf_secret"}
            with mock.patch.object(daily_run, "_db", return_value=db), \
                    mock.patch.object(daily_run, "send_email", return_value="id"):
                code, out, err = self.run_main(
                    ["--today", "2026-12-05", "send", str(folder / "jobs.json"), "--testers", str(folder / "testers.json"),
                     "--summary", str(folder / "summary.json")], env)
            summary = json.loads((folder / "summary.json").read_text())
        self.assertEqual(code, 0)
        self.assertEqual(summary["sent"], 1)
        for secret in ("private@example.com", "re_secret", "cf_secret", "Technical Writer", "Hungary"):
            self.assertNotIn(secret, out + err + json.dumps(summary))

    def test_test_mode_without_a_maintainer_fails_with_a_hint(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / "testers.json").write_text("[]")
            code, _, err = self.run_main(["send", str(ROOT / "samples" / "jobs-sample.json"),
                                          "--testers", str(folder / "testers.json"), "--test"],
                                         {"RESEND_API_KEY": "r", "UNSUBSCRIBE_KEY": "u"})
        self.assertEqual(code, 1)
        self.assertIn("add_tester.py", err)


class D1ClientTests(unittest.TestCase):
    def response(self, body):
        handle = mock.MagicMock()
        handle.__enter__.return_value = io.BytesIO(json.dumps(body).encode())
        return handle

    def test_sends_the_query_and_returns_rows(self):
        calls = []

        def opener(request, timeout):
            calls.append(request)
            return self.response({"success": True, "result": [{"results": [{"n": 1}], "success": True}]})

        client = d1.D1("acc", "cf_token", database="aa4d325b-854e-4f68-ab14-b042db05fb6a", opener=opener)
        self.assertEqual(client.query("SELECT ?1 AS n", [1]), [{"n": 1}])
        request = calls[0]
        self.assertEqual(request.full_url, "https://api.cloudflare.com/client/v4/accounts/acc/d1/database/"
                                           "aa4d325b-854e-4f68-ab14-b042db05fb6a/query")
        self.assertEqual(request.get_header("Authorization"), "Bearer cf_token")
        self.assertEqual(json.loads(request.data), {"sql": "SELECT ?1 AS n", "params": [1]})

    def test_errors_name_the_status_but_never_the_token(self):
        def opener(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {},
                                         io.BytesIO(b'{"errors": [{"code": 10000, "message": "Authentication error"}]}'))

        client = d1.D1("acc", "cf_token", database="x" * 36, opener=opener)
        with self.assertRaises(d1.D1Error) as caught:
            client.query("SELECT 1")
        self.assertEqual(str(caught.exception), "D1 answered 403 (error 10000)")

    def test_a_refused_query_is_an_error(self):
        client = d1.D1("acc", "t", database="x" * 36,
                       opener=lambda request, timeout: self.response({"success": False, "errors": [{"code": 7500}]}))
        with self.assertRaises(d1.D1Error):
            client.query("SELECT nope")

    def test_reads_the_database_id_from_the_worker_config(self):
        self.assertRegex(d1.database_id(), r"^[0-9a-f-]{36}$")


class AddTesterTests(unittest.TestCase):
    def test_sql_is_an_upsert_with_quotes_escaped(self):
        sql = add_tester.build_sql("me@example.com", {"target_titles": {"o'brien writer": 1}},
                                   __import__("datetime").datetime(2026, 12, 5), "a" * 32)
        self.assertIn("'maintainer'", sql)
        self.assertIn("o''brien writer", sql)
        self.assertIn("ON CONFLICT(email) DO UPDATE", sql)
        db = new_db(self)
        db.db.executescript(sql)
        db.db.executescript(sql.replace("a" * 32, "b" * 32))  # Again: updates, doesn't add.
        rows = db.query("SELECT id, status, role FROM testers")
        self.assertEqual(rows, [{"id": "a" * 32, "status": "active", "role": "maintainer"}])

    def test_asks_for_the_address_and_runs_wrangler(self):
        runs = []
        with redirect_stdout(io.StringIO()):
            code = add_tester.main(["--local"], ask=lambda prompt: " Me@Example.com ",
                                   run=lambda args, **kw: runs.append(args) or mock.Mock(returncode=0))
        self.assertEqual(code, 0)
        self.assertEqual(runs[0][:6], ["npx", "wrangler", "d1", "execute", "DB", "--local"])
        self.assertIn("'me@example.com'", runs[0][-1])

    def test_refuses_an_address_that_isnt_one(self):
        with redirect_stderr(io.StringIO()):
            code = add_tester.main(["--remote"], ask=lambda prompt: "me'; DROP TABLE testers; --",
                                   run=lambda *a, **k: self.fail("Wrangler must not run"))
        self.assertEqual(code, 1)


class WorkflowTests(unittest.TestCase):
    def test_daily_workflow_never_uses_the_retired_memory_or_address(self):
        workflow = (ROOT / ".github" / "workflows" / "collect.yml").read_text()
        self.assertNotIn("WFHEAVEN_TO_EMAIL", workflow)
        self.assertNotIn("actions/cache", workflow)
        self.assertIn("countries.txt", workflow)

    def test_the_sign_up_country_list_matches_the_place_table(self):
        sys.path.insert(0, str(ROOT / "collector"))
        import places

        offered = json.loads((ROOT / "demo" / "public" / "countries.json").read_text())
        self.assertEqual(offered, sorted(places.COUNTRIES),
                         "Regenerate it: python3 collector/places.py > demo/public/countries.json")


if __name__ == "__main__":
    unittest.main()
