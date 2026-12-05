"""Tests for AI-training gigs (ADR 0009): tagging in the collector, the
profile's ai_training setting in the ranker, and the email section.

Run from the repository root:

    python -m unittest discover tests
"""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for folder in ("collector", "ranker", "mailer", "tests"):
    sys.path.insert(0, str(ROOT / folder))

import ai_training  # noqa: E402
import fetch_jobs  # noqa: E402
import rank_jobs  # noqa: E402
import send_email  # noqa: E402
from test_fetch_jobs import LAST_MONTH, himalayas_raw, jobicy_raw, remoteok_raw  # noqa: E402
from test_rank_jobs import make_job, make_profile  # noqa: E402


class TaggingTests(unittest.TestCase):
    def test_known_companies(self):
        for company in ("micro1", "Alignerr", "Mercor", "Turing", "micro1 Inc."):
            with self.subTest(company=company):
                self.assertTrue(ai_training.is_ai_training(company, "Geopolitical Risk Advisor"))

    def test_title_words(self):
        for title in ("AI Trainer - Spanish", "Technical Writer (AI Training)", "Data Annotation Specialist",
                      "Medical Annotator"):
            with self.subTest(title=title):
                self.assertTrue(ai_training.is_ai_training("Example Co", title))

    def test_ordinary_jobs_are_not_tagged(self):
        for company, title in (("Example Co", "Technical Writer"), ("Turingo Labs", "Support Specialist"),
                               ("Example Co", "Trainer for AI-powered support tools"),
                               ("Mercury", "Knowledge Base Specialist")):
            with self.subTest(company=company, title=title):
                self.assertFalse(ai_training.is_ai_training(company, title))

    def test_every_source_is_tagged(self):
        jobs = [
            fetch_jobs.himalayas_to_job(himalayas_raw(companyName="micro1")),
            fetch_jobs.jobicy_to_job(jobicy_raw(companyName="Alignerr")),
            fetch_jobs.remoteok_to_job(remoteok_raw(position="AI Trainer")),
        ]
        self.assertTrue(all(job.is_ai_training for job in jobs))
        self.assertFalse(fetch_jobs.himalayas_to_job(himalayas_raw()).is_ai_training)


class HimalayasQueryTests(unittest.TestCase):
    def query(self, **kwargs):
        with mock.patch.object(fetch_jobs, "get_json", side_effect=[{"jobs": []}]) as get:
            fetch_jobs.fetch_himalayas(LAST_MONTH, 10, **kwargs)
        return get.call_args[0][1]

    def test_ai_training_gigs_are_collected_by_default(self):
        self.assertNotIn("ai_training", self.query())
        self.assertNotIn("ai_training", self.query(country="Taiwan"))

    def test_hide_asks_himalayas_to_leave_them_out(self):
        self.assertEqual(self.query(hide_ai_training=True)["ai_training"], "hide")
        self.assertEqual(self.query(country="Taiwan", hide_ai_training=True)["ai_training"], "hide")

    def test_command_line_option_reaches_both_queries(self):
        calls = []

        def fake(since, pages, country=None, hide_ai_training=False):
            calls.append(hide_ai_training)
            return []

        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(fetch_jobs, "fetch_himalayas", side_effect=fake), \
                mock.patch.object(fetch_jobs, "fetch_jobicy", return_value=[]), \
                mock.patch.object(fetch_jobs, "fetch_remoteok", return_value=[]):
            fetch_jobs.main(["--out", folder, "--himalayas-country", "Taiwan", "--himalayas-hide-ai-training"])
        self.assertEqual(calls, [True, True])

    def test_workflow_hides_only_when_every_tester_hides(self):
        # daily_run.py writes "true" only if every tester's ai_training is hide
        # (tests/test_daily_run.py); the workflow adds the flag only then.
        workflow = (ROOT / ".github" / "workflows" / "collect.yml").read_text()
        self.assertRegex(workflow, r'hide_ai_training\.txt"\)" = "true" \]; then\s+args\+=\(--himalayas-hide-ai-training\)')


class ProfileTests(unittest.TestCase):
    def test_modes(self):
        for mode in ("hide", "separate", "mixed"):
            profile = rank_jobs.profile_from_dict({"target_titles": {"writer": 10}, "ai_training": mode})
            self.assertEqual(profile.ai_training, mode)

    def test_default_is_separate(self):
        self.assertEqual(rank_jobs.profile_from_dict({"target_titles": {"writer": 10}}).ai_training, "separate")

    def test_unknown_mode_is_an_error(self):
        with self.assertRaisesRegex(rank_jobs.ProfileError, "ai_training: must be one of hide, separate, mixed"):
            rank_jobs.profile_from_dict({"target_titles": {"writer": 10}, "ai_training": "maybe"})


class RankingTests(unittest.TestCase):
    def setUp(self):
        self.jobs = [
            make_job(id="normal"),
            make_job(id="gig-good", is_ai_training=True, description="Confluence, KCS, Zendesk, style guide."),
            make_job(id="gig-ok", is_ai_training=True),
            make_job(id="gig-no-title", is_ai_training=True, title="Geopolitical Risk Advisor",
                     description="Confluence and KCS."),
            make_job(id="gig-unclear", is_ai_training=True, location_scope="unclear"),
        ]

    def run_mode(self, mode):
        profile = make_profile(ai_training=mode)
        picks, assessments = rank_jobs.rank_jobs(self.jobs, profile)
        mixed = mode == "mixed"
        ids = lambda pairs: [job["id"] for job, _ in pairs]  # noqa: E731
        return (ids(picks), ids(rank_jobs.ai_training_gigs(self.jobs, assessments)),
                ids(rank_jobs.near_misses(self.jobs, assessments, include_ai_training=mixed)),
                ids(rank_jobs.worth_checking(self.jobs, assessments, include_ai_training=mixed)), assessments)

    def test_hide_never_shows_them(self):
        picks, gigs, misses, checking, assessments = self.run_mode("hide")
        self.assertEqual((picks, gigs, misses, checking), (["normal"], [], [], []))
        self.assertEqual(assessments[1].excluded, "AI-training gig (hidden)")

    def test_separate_keeps_them_out_of_picks(self):
        picks, gigs, misses, checking, _ = self.run_mode("separate")
        self.assertEqual(picks, ["normal"])
        self.assertEqual(gigs, ["gig-good", "gig-ok"])  # Same score order as picks.
        self.assertEqual((misses, checking), ([], []))  # Only in their own section.

    def test_separate_shows_at_most_three(self):
        jobs = [make_job(id=str(n), is_ai_training=True) for n in range(5)]
        _, assessments = rank_jobs.rank_jobs(jobs, make_profile(ai_training="separate"))
        self.assertEqual(len(rank_jobs.ai_training_gigs(jobs, assessments)), 3)

    def test_mixed_ranks_them_with_everything_and_tags_them(self):
        picks, gigs, misses, checking, assessments = self.run_mode("mixed")
        self.assertEqual(picks[0], "gig-good")  # Highest score wins, gig or not.
        self.assertIn("gig-ok", picks)
        self.assertEqual(gigs, [])
        self.assertEqual((misses, checking), (["gig-no-title"], ["gig-unclear"]))
        self.assertTrue(assessments[1].ai_training_gig)
        self.assertFalse(assessments[0].ai_training_gig)

    def test_other_rules_still_apply_first(self):
        jobs = [make_job(id="senior-gig", is_ai_training=True, title="Senior Technical Writer")]
        _, assessments = rank_jobs.rank_jobs(jobs, make_profile(ai_training="separate"))
        self.assertEqual(assessments[0].excluded, "senior title")

    def test_old_job_files_without_the_field(self):
        job = make_job()
        job.pop("is_ai_training", None)
        self.assertFalse(rank_jobs.assess(job, make_profile()).ai_training_gig)

    def test_command_line_output_and_counts(self):
        with tempfile.TemporaryDirectory() as folder:
            jobs_file, profile_file, out = (Path(folder) / name for name in ("jobs.json", "p.yaml", "o.json"))
            jobs_file.write_text(json.dumps({"jobs": self.jobs, "credits": {}}))
            profile_file.write_text("target_titles: {technical writer: 10, knowledge base: 10}\n"
                                    "skills: {confluence: 4, kcs: 4}\nai_training: separate\n")
            with mock.patch("sys.stdout") as stdout:
                rank_jobs.main([str(jobs_file), "--profile", str(profile_file), "--out", str(out), "--quiet"])
            printed = "".join(call.args[0] for call in stdout.write.call_args_list)
            saved = json.loads(out.read_text())
        self.assertIn("AI-training gigs: 2.", printed)
        self.assertEqual(saved["counts"]["ai_training_gigs"], 2)
        self.assertEqual(len(saved["ai_training_gigs"]), 2)
        self.assertNotIn("Technical Writer", printed)  # --quiet prints counts only.


class EmailTests(unittest.TestCase):
    def data(self):
        gig = {"job": make_job(id="g", title="AI Content Writer"),
               "assessment": {"ai_training_gig": True, "location": "worldwide", "matched_titles": {"writer": 10}}}
        pick = {"job": make_job(id="m", title="Docs Writer"),
                "assessment": {"ai_training_gig": True, "location": "worldwide", "matched_titles": {"writer": 10},
                               "experience": "no years mentioned"}}
        return {"date": "2026-12-06", "credits": {}, "picks": [pick], "ai_training_gigs": [gig], "near_misses": []}

    def test_section_and_tags_in_both_versions(self):
        for body in (send_email.build_text(self.data(), False), send_email.build_html(self.data(), False)):
            self.assertIn("AI-training gigs (optional)", body)
            self.assertIn("AI Content Writer", body)
            self.assertIn("Docs Writer [AI-training gig]", body)  # Tagged pick, mixed mode.
            self.assertIn("irregular hours and income", body)

    def test_no_section_without_gigs(self):
        data = self.data()
        data["ai_training_gigs"] = []
        self.assertNotIn("AI-training gigs (optional)", send_email.build_text(data, False))
        self.assertNotRegex(send_email.build_html(data, False), re.escape("AI-training gigs (optional)"))


if __name__ == "__main__":
    unittest.main()
