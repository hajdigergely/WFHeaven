"""Tests for location labelling (ADR 0003): collector/places.py,
collector/location_label.py, and how the collector and ranker use them.

The phrasings are written the way real postings word them. Run from the
repository root:

    python -m unittest discover tests
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collector"))
sys.path.insert(0, str(ROOT / "ranker"))
sys.path.insert(0, str(ROOT / "tests"))

import fetch_jobs  # noqa: E402
import location_label as ll  # noqa: E402
import places  # noqa: E402
import rank_jobs  # noqa: E402
from test_fetch_jobs import himalayas_raw, jobicy_raw, remoteok_raw  # noqa: E402
from test_rank_jobs import make_job, make_profile  # noqa: E402

WORLDWIDE_SOURCE = "Himalayas lists no location restrictions"


def label(description, scope="worldwide", allowed=(), evidence=WORLDWIDE_SOURCE, timezone=None):
    return ll.label_location(scope, list(allowed), evidence, description, timezone)


class PlacesTests(unittest.TestCase):
    def test_aliases_become_canonical_names(self):
        self.assertEqual(places.find_places("Open in the USA, the UK and Türkiye"),
                         ["United States", "United Kingdom", "Turkey"])

    def test_short_aliases_need_capitals(self):
        self.assertEqual(places.find_places("Join us and tell us about your uk experience"), [])
        self.assertEqual(places.find_places("US only"), ["United States"])

    def test_longest_name_wins(self):
        self.assertEqual(places.find_places("Latin America"), ["Latin America"])
        self.assertEqual(places.find_places("United States of America"), ["United States"])

    def test_regions_cover_countries(self):
        self.assertTrue(places.covers(["EMEA"], "Hungary"))
        self.assertTrue(places.covers(["CEE"] and ["Central and Eastern Europe"], "Hungary"))
        self.assertTrue(places.covers(["APAC"], "Taiwan"))
        self.assertTrue(places.covers(["Asia"], "Japan"))
        self.assertFalse(places.covers(["Europe"], "Japan"))
        self.assertFalse(places.covers(["United States", "Canada"], "Hungary"))


class RestrictionInDescriptionTests(unittest.TestCase):
    def check(self, description, expected_places):
        result = label(description)
        self.assertEqual(result.scope, ll.RESTRICTED, description)
        self.assertEqual(result.allowed, expected_places)
        return result

    def test_real_world_phrasings(self):
        cases = {
            "Candidates must reside in the United States.": ["United States"],
            "You must be based in the EU and have the right to work there.": ["EU"],
            "This role is open to applicants based in Canada or the US.": ["Canada", "United States"],
            "Applicants must be legally authorized to work in the United Kingdom.": ["United Kingdom"],
            "You must be eligible to work in Germany without sponsorship.": ["Germany"],
            "We are only able to hire in Spain, Portugal and Poland at this time.": ["Spain", "Portugal", "Poland"],
            "Location: Remote (US Only)": ["United States"],
            "This is a USA-only position.": ["United States"],
            "Work from anywhere in LATAM!": ["Latin America"],
            "You're located within APAC.": ["APAC"],
            "Open to residents of Hungary, Romania and Czech Republic.": ["Hungary", "Romania", "Czechia"],
        }
        for description, expected in cases.items():
            with self.subTest(description=description):
                self.check(f"We build great tools. {description} Apply now.", expected)

    def test_evidence_is_the_exact_sentence(self):
        result = self.check("Great team. Candidates must reside in the United States. Apply now.", ["United States"])
        self.assertEqual(result.evidence, "Candidates must reside in the United States.")

    def test_company_location_is_not_a_restriction(self):
        for description in (
            "Our company is based in San Francisco, and we hire people from anywhere.",
            "We have offices in Berlin and Tokyo.",
            "Our customers are based in the US and Europe.",
        ):
            with self.subTest(description=description):
                self.assertEqual(label(description).scope, ll.WORLDWIDE)

    def test_no_place_after_trigger_is_ignored(self):
        result = label("You must be eligible to work in your country of residence.")
        self.assertEqual(result.scope, ll.WORLDWIDE)

    def test_unknown_place_makes_it_unclear(self):
        result = label("You must reside in Ruritania.")
        self.assertEqual(result.scope, ll.UNCLEAR)
        self.assertEqual(result.evidence, "You must reside in Ruritania.")


class ContradictionTests(unittest.TestCase):
    def test_worldwide_source_but_description_restricts(self):
        result = label("Remote role. You must be based in the US or Canada.")
        self.assertEqual((result.scope, result.allowed), (ll.RESTRICTED, ["United States", "Canada"]))

    def test_restricted_source_but_description_says_anywhere(self):
        result = label("Work from anywhere in the world!", scope="restricted", allowed=["United States"],
                       evidence='Remote OK location field: "US"')
        self.assertEqual(result.scope, ll.UNCLEAR)
        self.assertIn('Remote OK location field: "US"', result.evidence)
        self.assertIn("Work from anywhere in the world!", result.evidence)

    def test_description_restriction_wins_over_source_countries(self):
        result = label("Applicants must reside in Germany.", scope="restricted",
                       allowed=["Germany", "Japan", "Taiwan", "Hungary"])
        self.assertEqual(result.allowed, ["Germany"])

    def test_anywhere_in_a_country_is_not_worldwide(self):
        result = label("Work from anywhere in the US.", scope="unclear", allowed=[], evidence="no field")
        self.assertEqual((result.scope, result.allowed), (ll.RESTRICTED, ["United States"]))

    def test_unclear_source_and_worldwide_description(self):
        result = label("We are a fully remote team and hire talent worldwide.", scope="unclear",
                       evidence='Jobicy location field: ""')
        self.assertEqual(result.scope, ll.WORLDWIDE)

    def test_unclear_source_and_silent_description(self):
        result = label("Write great docs.", scope="unclear", evidence='Jobicy location field: ""')
        self.assertEqual(result.scope, ll.UNCLEAR)
        self.assertIn("doesn't say where you can work from", result.evidence)

    def test_source_countries_are_normalized(self):
        result = label("Write docs.", scope="restricted", allowed=["USA", "Europe"], evidence="field")
        self.assertEqual(result.allowed, ["United States", "Europe"])


class TimezoneTests(unittest.TestCase):
    def test_real_world_phrasings(self):
        for sentence in (
            "You must work within US time zones.",
            "At least 4 hours overlap with CET is required.",
            "You'll need to overlap with EST/PST business hours.",
            "We work from UTC-5 to UTC+1.",
            "Must be available 9am-5pm EST.",
            "Our team works in the GMT+8 timezone.",
        ):
            with self.subTest(sentence=sentence):
                result = label(f"Remote role. {sentence} Apply now.")
                self.assertEqual(result.timezone, sentence)
                self.assertEqual(result.scope, ll.WORLDWIDE)  # A timezone never decides the scope.

    def test_mentions_without_a_requirement(self):
        for sentence in ("Our team is spread across time zones.", "We ship updates to millions of users."):
            with self.subTest(sentence=sentence):
                self.assertIsNone(label(sentence).timezone)

    def test_source_field_timezone_is_split_off(self):
        self.assertEqual(ll.split_source_timezone("Worldwide (US timezones)"), ("Worldwide", "US timezones"))
        self.assertEqual(ll.split_source_timezone("Anywhere, overlap with CET hours"),
                         ("Anywhere", "overlap with CET hours"))
        self.assertEqual(ll.split_source_timezone("Canada, USA"), ("Canada, USA", None))


class CollectorLabelTests(unittest.TestCase):
    def test_remoteok_worldwide_with_timezone_note(self):
        job = fetch_jobs.remoteok_to_job(remoteok_raw(location="Worldwide (US timezones)"))
        self.assertEqual(job.location_scope, "worldwide")
        self.assertEqual(job.timezone_requirement, "US timezones")
        self.assertEqual(job.location_evidence, 'Remote OK location field: "Worldwide (US timezones)"')

    def test_himalayas_worldwide_but_description_says_us_only(self):
        raw = himalayas_raw(description="<p>Remote.</p><p>Candidates must reside in the United States.</p>")
        job = fetch_jobs.himalayas_to_job(raw)
        self.assertEqual((job.location_scope, job.allowed_locations), ("restricted", ["United States"]))
        self.assertEqual(job.location_evidence, "Candidates must reside in the United States.")

    def test_jobicy_country_list_is_normalized(self):
        job = fetch_jobs.jobicy_to_job(jobicy_raw(jobGeo="Canada, USA"))
        self.assertEqual(job.allowed_locations, ["Canada", "United States"])
        self.assertEqual(job.location_evidence, 'Jobicy location field: "Canada, USA"')

    def test_jobicy_empty_location_with_worldwide_description(self):
        job = fetch_jobs.jobicy_to_job(jobicy_raw(jobGeo="", jobDescription="<p>We hire from anywhere.</p>"))
        self.assertEqual(job.location_scope, "worldwide")


class EligibilityTests(unittest.TestCase):
    profile = make_profile()  # can_work_from: Hungary, Japan, Taiwan

    def assess_location(self, **job_fields):
        return rank_jobs.assess(make_job(**job_fields), self.profile)

    def test_worldwide_passes(self):
        result = self.assess_location(location_scope="worldwide")
        self.assertIsNone(result.excluded)
        self.assertEqual(result.location, "worldwide")

    def test_regions_covering_all_three_pass(self):
        for allowed in (["EMEA", "APAC"], ["Europe", "Asia"], ["Hungary", "Japan", "Taiwan"],
                        ["EU", "Japan", "Taiwan"], ["Central and Eastern Europe", "APAC"]):
            with self.subTest(allowed=allowed):
                result = self.assess_location(location_scope="restricted", allowed_locations=allowed)
                self.assertIsNone(result.excluded)

    def test_missing_one_country_fails(self):
        for allowed in (["Europe"], ["EU", "Japan"], ["APAC"], ["United States"], ["Hungary", "Japan"]):
            with self.subTest(allowed=allowed):
                result = self.assess_location(location_scope="restricted", allowed_locations=allowed)
                self.assertEqual(result.excluded, "location not open to you")

    def test_empty_can_work_from_means_worldwide_only(self):
        job = make_job(location_scope="restricted", allowed_locations=["EMEA", "APAC"])
        self.assertEqual(rank_jobs.assess(job, make_profile(can_work_from=[])).excluded, "location not open to you")

    def test_timezone_alone_never_excludes(self):
        result = self.assess_location(location_scope="worldwide",
                                      timezone_requirement="You must work within US time zones.")
        self.assertIsNone(result.excluded)
        self.assertEqual(result.timezone_requirement, "You must work within US time zones.")

    def test_unclear_jobs_are_worth_checking_not_picks(self):
        jobs = [
            make_job(id="clear"),
            make_job(id="unclear-good", location_scope="unclear", location_evidence="no field",
                     title="Knowledge Base Specialist", description="KCS and Confluence."),
            make_job(id="unclear-senior", location_scope="unclear", title="Senior Technical Writer"),
            make_job(id="unclear-ok", location_scope="unclear"),
        ]
        picks, assessments = rank_jobs.rank_jobs(jobs, self.profile)
        self.assertEqual([job["id"] for job, _ in picks], ["clear"])
        checking = rank_jobs.worth_checking(jobs, assessments)
        self.assertEqual([job["id"] for job, _ in checking], ["unclear-good", "unclear-ok"])
        self.assertEqual(checking[0][1].location_evidence, "no field")
        self.assertEqual(assessments[2].excluded, "senior title")  # Other rules still apply first.

    def test_worth_checking_is_limited_to_three(self):
        jobs = [make_job(id=str(n), location_scope="unclear") for n in range(5)]
        _, assessments = rank_jobs.rank_jobs(jobs, self.profile)
        self.assertEqual(len(rank_jobs.worth_checking(jobs, assessments)), 3)


class EmailTests(unittest.TestCase):
    def test_watch_out_and_worth_checking_in_both_versions(self):
        sys.path.insert(0, str(ROOT / "mailer"))
        import send_email

        pick = {"job": make_job(), "assessment": {
            "matched_titles": {"technical writer": 10}, "experience": "no years mentioned",
            "location": "worldwide", "timezone_requirement": "At least 4 hours overlap with CET is required."}}
        unclear = {"job": make_job(id="u", title="Help Center Writer"), "assessment": {
            "location_evidence": "You must reside in Ruritania.", "timezone_requirement": None}}
        data = {"date": "2026-12-05", "credits": {}, "picks": [pick], "worth_checking": [unclear],
                "near_misses": []}
        for body in (send_email.build_text(data, False), send_email.build_html(data, False)):
            self.assertIn("Watch out", body)
            self.assertIn("At least 4 hours overlap with CET is required.", body)
            self.assertIn("Worth checking", body)
            self.assertIn("Help Center Writer", body)
            self.assertIn("You must reside in Ruritania.", body)


if __name__ == "__main__":
    unittest.main()
