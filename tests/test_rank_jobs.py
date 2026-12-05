"""Tests for ranker/rank_jobs.py.

The sample jobs have the shape the collector writes (see
docs/developer/run-the-collector.md), so the tests run without internet access.

Run from the repository root:

    python -m unittest discover tests
"""

import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ranker"))

import rank_jobs  # noqa: E402
from rank_jobs import ProfileError, assess, find_required_years, rank_jobs as rank  # noqa: E402


def make_profile(**overrides):
    values = dict(
        target_titles={"technical writer": 10, "knowledge base": 10, "documentation": 9, "editorial": 4},
        skills={"confluence": 4, "kcs": 4, "style guide": 3, "docs-as-code": 3},
        languages={"japanese": 5, "hungarian": 4},
        exclude_titles=["engineer", "sales"],
        exclude_seniority=["senior", "lead", "head of"],
        boost_levels=["junior", "entry-level"],
        exclude_companies=["micro1", "alignerr"],
        experience_years=3,
        experience_leeway=1,
        min_salary_usd_per_year=40000,
        can_work_from=["Hungary", "Japan", "Taiwan"],
    )
    values.update(overrides)
    return rank_jobs.Profile(**values)


def make_job(**overrides):
    job = {
        "id": "himalayas:1",
        "source": "himalayas",
        "title": "Technical Writer",
        "company": "Example Co",
        "apply_url": "https://himalayas.app/companies/example/jobs/1",
        "posted_at": "2026-12-03T12:00:00+00:00",
        "location_scope": "worldwide",
        "salary_min": 45000,
        "salary_max": 60000,
        "salary_currency": "USD",
        "salary_period": "annual",
        "description": "Write and maintain our product docs.",
    }
    job.update(overrides)
    return job


def lows(text):
    return [mention.low for mention in find_required_years(text)]


class ProfileFileTests(unittest.TestCase):
    def test_real_profile_file_loads(self):
        profile = rank_jobs.load_profile(ROOT / "profiles" / "gergely.yaml")
        self.assertEqual(profile.target_titles["technical writer"], 10)
        self.assertEqual(profile.ai_training, "separate")
        self.assertNotIn("micro1", profile.exclude_companies)  # Tagged instead (ADR 0009).
        self.assertEqual(profile.experience_years + profile.experience_leeway, 4)
        self.assertEqual(profile.can_work_from, ["Hungary", "Japan", "Taiwan"])
        self.assertNotIn("staff", profile.exclude_seniority)  # See rank-jobs.md.
        self.assertIn("lead", profile.exclude_seniority)

    def load(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "profile.yaml")
            path.write_text(text)
            return rank_jobs.load_profile(path)

    def test_phrases_are_lowercased(self):
        profile = self.load(
            "target_titles:\n"
            "  Technical Writer: 10\n"
            "exclude_titles: [Engineer, sales]\n"
            "can_work_from: [hungary, Republic of Korea]\n"
        )
        self.assertEqual(profile.target_titles, {"technical writer": 10})
        self.assertEqual(profile.exclude_titles, ["engineer", "sales"])
        self.assertEqual(profile.can_work_from, ["Hungary", "South Korea"])

    def test_unknown_country_is_an_error(self):
        with self.assertRaisesRegex(ProfileError, "Narnia"):
            self.load("target_titles:\n  writer: 10\ncan_work_from: [Hungary, Narnia]\n")

    def test_old_worldwide_only_field_is_an_error(self):
        with self.assertRaisesRegex(ProfileError, "worldwide_only"):
            self.load("target_titles:\n  writer: 10\nworldwide_only: true\n")

    def test_bare_yes_or_no_must_be_quoted(self):
        # YAML reads a bare `no` as false, which would never match a job.
        with self.assertRaisesRegex(ProfileError, "put it in quotes"):
            self.load("target_titles:\n  writer: 10\nexclude_titles: [no, sales]\n")
        profile = self.load("target_titles:\n  writer: 10\nexclude_titles: ['no', sales]\n")
        self.assertEqual(profile.exclude_titles, ["no", "sales"])

    def test_invalid_yaml_is_an_error(self):
        with self.assertRaisesRegex(ProfileError, "not valid YAML"):
            self.load("target_titles:\n  writer: 10\n exclude_titles: [a\n")

    def test_empty_file_is_an_error(self):
        with self.assertRaises(ProfileError):
            self.load("# nothing here\n")

    def test_unknown_field_is_an_error(self):
        with self.assertRaises(ProfileError):
            rank_jobs.profile_from_dict({"target_titles": {"writer": 1}, "salary": 5})

    def test_weight_must_be_a_number(self):
        with self.assertRaises(ProfileError):
            rank_jobs.profile_from_dict({"target_titles": {"writer": "high"}})

    def test_target_titles_are_required(self):
        with self.assertRaises(ProfileError):
            rank_jobs.profile_from_dict({"skills": {"jira": 3}})


class PhraseMatchingTests(unittest.TestCase):
    def test_case_is_ignored(self):
        self.assertEqual(rank_jobs.found(["kcs"], "we use kcs daily"), ["kcs"])

    def test_whole_words_only(self):
        self.assertEqual(rank_jobs.found(["media"], "multimedia producer"), [])
        self.assertEqual(rank_jobs.found(["engineer"], "engineering manager"), [])

    def test_plural_matches(self):
        self.assertEqual(rank_jobs.found(["engineer"], "hiring engineers"), ["engineer"])

    def test_space_and_hyphen_are_the_same(self):
        self.assertEqual(rank_jobs.found(["entry-level"], "an entry level role"), ["entry-level"])
        self.assertEqual(rank_jobs.found(["docs-as-code"], "docs as code workflow"), ["docs-as-code"])


class ExperienceParsingTests(unittest.TestCase):
    def test_plus(self):
        self.assertEqual(lows("You have 5+ years of experience."), [5])

    def test_range(self):
        self.assertEqual(lows("3-5 years of experience in support."), [3])
        self.assertEqual(lows("2 to 4 years experience writing docs."), [2])
        self.assertEqual(lows("Experience: 1–3 yrs."), [1])

    def test_at_least_and_minimum(self):
        self.assertEqual(lows("At least two years of experience."), [2])
        self.assertEqual(lows("A minimum of 4 years experience is required."), [4])
        self.assertEqual(lows("Minimum 6+ years of relevant experience."), [6])

    def test_written_out_numbers(self):
        self.assertEqual(lows("Three years of professional experience."), [3])
        self.assertEqual(lows("Two (2) or more years of experience."), [2])
        self.assertEqual(lows("five to seven years of experience"), [5])
        self.assertEqual(lows("Zero to two years of professional experience."), [0])

    def test_or_more(self):
        self.assertEqual(lows("4 or more years of experience with Jira."), [4])

    def test_time_window_is_not_a_requirement(self):
        text = "At least 3 years of experience within the past 5 years."
        self.assertEqual(lows(text), [3])

    def test_years_without_experience_are_ignored(self):
        self.assertEqual(lows("We were founded 10 years ago."), [])
        self.assertEqual(lows("This is a 2-year contract."), [])

    def test_no_years_mentioned(self):
        self.assertEqual(lows("Experience with Confluence is a plus."), [])

    def test_one_year_is_singular(self):
        texts = [m.text for m in find_required_years("At least one year of experience.")]
        self.assertEqual(texts, ["at least 1 year"])

    def test_shown_text(self):
        texts = [m.text for m in find_required_years("2-4 years of experience. 5+ years of experience.")]
        self.assertEqual(texts, ["2-4 years", "5+ years"])


class ExperienceRuleTests(unittest.TestCase):
    profile = make_profile()

    def test_senior_title_is_always_excluded(self):
        job = make_job(title="Senior Technical Writer", description="1-2 years of experience.")
        self.assertEqual(assess(job, self.profile).excluded, "senior title")

    def test_head_of_is_a_seniority_phrase(self):
        job = make_job(title="Head of Documentation")
        self.assertEqual(assess(job, self.profile).excluded, "senior title")

    def test_too_many_years_is_excluded(self):
        job = make_job(description="You bring 5+ years of experience.")
        self.assertEqual(assess(job, self.profile).excluded, "asks too many years")

    def test_years_within_leeway_are_accepted(self):
        result = assess(make_job(description="At least four years of experience."), self.profile)
        self.assertIsNone(result.excluded)
        self.assertEqual(result.experience, "asks at least 4 years")

    def test_range_uses_its_lowest_number(self):
        result = assess(make_job(description="3-6 years of experience."), self.profile)
        self.assertIsNone(result.excluded)

    def test_junior_title_with_too_many_years_is_excluded(self):
        # Conflicting signals: the strictest one wins.
        job = make_job(title="Junior Technical Writer", description="6+ years of experience.")
        result = assess(job, self.profile)
        self.assertEqual(result.excluded, "asks too many years")
        self.assertEqual(result.experience, "asks 6+ years; mentions junior")

    def test_two_mentions_use_the_strictest(self):
        job = make_job(description="2+ years of writing experience. 5+ years of SaaS experience.")
        self.assertEqual(assess(job, self.profile).excluded, "asks too many years")

    def test_boost_level_adds_points(self):
        plain = assess(make_job(), self.profile)
        boosted = assess(make_job(title="Junior Technical Writer"), self.profile)
        self.assertEqual(boosted.score - plain.score, 2)
        self.assertEqual(boosted.matched_levels, ["junior"])

    def test_no_years_is_neutral(self):
        result = assess(make_job(), self.profile)
        self.assertIsNone(result.excluded)
        self.assertEqual(result.experience, "no years mentioned")


class ExclusionTests(unittest.TestCase):
    profile = make_profile()

    def test_restricted_to_a_country_you_cant_work_from(self):
        job = make_job(location_scope="restricted", allowed_locations=["United States"])
        self.assertEqual(assess(job, self.profile).excluded, "location not open to you")

    def test_excluded_company(self):
        job = make_job(company="Alignerr", title="Technical Writer (AI training)")
        self.assertEqual(assess(job, self.profile).excluded, "excluded company")

    def test_excluded_title(self):
        job = make_job(title="Documentation Engineer")
        self.assertEqual(assess(job, self.profile).excluded, "excluded title")

    def test_no_target_title(self):
        job = make_job(title="Customer Support Agent", description="Confluence and KCS.")
        self.assertEqual(assess(job, self.profile).excluded, "no target title")


class SalaryTests(unittest.TestCase):
    profile = make_profile()

    def test_hourly_is_converted_to_yearly(self):
        job = make_job(salary_min=25, salary_max=30, salary_period="hourly")
        self.assertEqual(rank_jobs.yearly_usd(job), 30 * 2080)

    def test_monthly_is_converted_to_yearly(self):
        job = make_job(salary_min=3000, salary_max=None, salary_period="monthly")
        self.assertEqual(rank_jobs.yearly_usd(job), 36000)
        self.assertEqual(assess(job, self.profile).excluded, "salary too low")

    def test_top_of_range_is_used(self):
        job = make_job(salary_min=35000, salary_max=45000)
        self.assertIsNone(assess(job, self.profile).excluded)

    def test_missing_salary_is_kept_but_ranked_lower(self):
        with_salary = assess(make_job(), self.profile)
        without = assess(make_job(salary_min=None, salary_max=None), self.profile)
        self.assertIsNone(without.excluded)
        self.assertEqual(with_salary.score - without.score, 3)

    def test_other_currency_counts_as_unknown(self):
        job = make_job(salary_currency="EUR")
        self.assertIsNone(rank_jobs.yearly_usd(job))


class ScoringTests(unittest.TestCase):
    profile = make_profile()

    def test_best_title_phrase_counts_once(self):
        result = assess(make_job(title="Technical Writer, Documentation"), self.profile)
        self.assertEqual(result.matched_titles, {"technical writer": 10, "documentation": 9})
        self.assertEqual(result.score, 10)

    def test_skills_and_languages_add_up(self):
        job = make_job(description="You know Confluence, KCS and a style guide. Japanese is a plus.")
        result = assess(job, self.profile)
        self.assertEqual(result.matched_skills, {"confluence": 4, "kcs": 4, "style guide": 3})
        self.assertEqual(result.matched_languages, {"japanese": 5})
        self.assertEqual(result.score, 10 + 11 + 5)

    def test_rank_orders_and_limits(self):
        jobs = [
            make_job(id="a", title="Editorial Assistant"),
            make_job(id="b", title="Knowledge Base Specialist", description="KCS."),
            make_job(id="c", title="Senior Technical Writer"),
            make_job(id="d", title="Technical Writer"),
        ]
        picks, assessments = rank(jobs, self.profile, limit=2)
        self.assertEqual([job["id"] for job, _ in picks], ["b", "d"])
        self.assertEqual(len(assessments), 4)

    def test_tie_goes_to_known_salary_then_newest(self):
        jobs = [
            make_job(id="old", posted_at="2026-12-01T00:00:00+00:00"),
            make_job(id="new", posted_at="2026-12-03T00:00:00+00:00"),
            make_job(id="nosalary", salary_min=None, salary_max=None, description="Jira, KCS."),
        ]
        # nosalary: 10 + 4 (KCS) - 3 = 11, beats 10. Then newest wins the tie.
        picks, _ = rank(jobs, self.profile)
        self.assertEqual([job["id"] for job, _ in picks], ["nosalary", "new", "old"])


class NearMissTests(unittest.TestCase):
    profile = make_profile()

    def test_skills_without_target_title_are_near_misses(self):
        jobs = [
            make_job(id="pick"),
            make_job(id="kcs", title="Support Content Specialist", description="KCS and Confluence."),
            make_job(id="japanese", title="Customer Success Associate", description="Japanese required."),
            make_job(id="nothing", title="Customer Success Rep", description="Phones."),
        ]
        _, assessments = rank(jobs, self.profile)
        misses = rank_jobs.near_misses(jobs, assessments)
        self.assertEqual([job["id"] for job, _ in misses], ["kcs", "japanese"])
        self.assertEqual(misses[0][1].score, 8)
        self.assertEqual(misses[0][1].matched_skills, {"kcs": 4, "confluence": 4})

    def test_jobs_removed_by_other_rules_are_not_near_misses(self):
        jobs = [make_job(title="Senior Support Specialist", description="KCS and Confluence.")]
        _, assessments = rank(jobs, self.profile)
        self.assertEqual(rank_jobs.near_misses(jobs, assessments), [])

    def test_jobs_with_an_unclear_location_are_never_near_misses(self):
        # Real case: an unclear job without a target title was excluded as
        # "no target title" before the location rule ran, and reached the list.
        jobs = [make_job(id="unclear", title="Project Manager - India (Gift City)", location_scope="unclear",
                         description="KCS and Confluence.")]
        _, assessments = rank(jobs, self.profile)
        self.assertEqual(assessments[0].excluded, rank_jobs.LOCATION_UNCLEAR)
        self.assertEqual(rank_jobs.near_misses(jobs, assessments), [])
        # Worth checking is for jobs that would be picks: this one has no target title.
        self.assertEqual(rank_jobs.worth_checking(jobs, assessments), [])

    def test_jobs_not_open_to_you_are_never_near_misses(self):
        jobs = [make_job(title="Project Manager", location_scope="restricted", allowed_locations=["India"],
                         description="KCS and Confluence.")]
        _, assessments = rank(jobs, self.profile)
        self.assertEqual(rank_jobs.near_misses(jobs, assessments), [])

    def test_near_misses_are_limited(self):
        jobs = [
            make_job(id=str(n), title="Support Specialist", description="KCS. " + "Confluence. " * (n % 2))
            for n in range(8)
        ]
        _, assessments = rank(jobs, self.profile)
        misses = rank_jobs.near_misses(jobs, assessments, limit=5)
        self.assertEqual(len(misses), 5)
        self.assertEqual(misses[0][1].score, 8)


class CommandLineTests(unittest.TestCase):
    def test_prints_picks_with_credit_and_saves_file(self):
        with tempfile.TemporaryDirectory() as folder:
            jobs_file = Path(folder, "jobs.json")
            jobs_file.write_text(json.dumps({
                "credits": {"himalayas": {"name": "Himalayas", "url": "https://himalayas.app"}},
                "jobs": [
                    make_job(),
                    make_job(id="x", title="Sales Lead"),
                    make_job(id="y", title="Support Specialist", description="We use KCS."),
                ],
            }))
            out = Path(folder, "picks.json")
            output = StringIO()
            with redirect_stdout(output):
                code = rank_jobs.main([str(jobs_file), "--out", str(out)])
            self.assertEqual(code, 0)
            self.assertIn("1. Technical Writer at Example Co", output.getvalue())
            self.assertIn("Source: Himalayas (https://himalayas.app)", output.getvalue())
            self.assertIn("- Support Specialist at Example Co (score 4)", output.getvalue())
            saved = json.loads(out.read_text())
            self.assertEqual(len(saved["picks"]), 1)
            self.assertEqual(saved["excluded"], {"senior title": 1, "no target title": 1})
            self.assertEqual([m["job"]["id"] for m in saved["near_misses"]], ["y"])


if __name__ == "__main__":
    unittest.main()
