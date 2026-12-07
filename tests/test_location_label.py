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

    def test_sub_regions_cover_only_their_countries(self):
        """H4: "Southeast Asia" isn't all of Asia, "Western Europe" isn't all of Europe."""
        cases = {
            "Southeast Asia": ({"Singapore", "Vietnam"}, {"Japan", "Taiwan", "India"}),
            "South Asia": ({"India", "Sri Lanka"}, {"Japan", "Singapore"}),
            "East Asia": ({"Japan", "Taiwan", "South Korea"}, {"India", "Vietnam"}),
            "Central Asia": ({"Kazakhstan"}, {"Japan", "Taiwan"}),
            "Western Europe": ({"Germany", "France"}, {"Hungary", "Spain"}),
            "Eastern Europe": ({"Hungary", "Poland"}, {"Germany"}),
            "Northern Europe": ({"Sweden", "United Kingdom"}, {"Hungary"}),
            "Southern Europe": ({"Spain", "Italy"}, {"Hungary"}),
            "Central Europe": ({"Hungary", "Austria"}, {"France"}),
        }
        for region, (inside, outside) in cases.items():
            with self.subTest(region=region):
                self.assertEqual(places.find_places(f"Open in {region}"), [region])
                for country in inside:
                    self.assertTrue(places.covers([region], country), country)
                for country in outside:
                    self.assertFalse(places.covers([region], country), country)

    def test_adjectives_name_the_sub_region(self):
        self.assertEqual(places.find_places("Southeast Asian candidates"), ["Southeast Asia"])
        self.assertEqual(places.find_places("Western European time"), ["Western Europe"])

    def test_compass_word_makes_an_unknown_place(self):
        self.assertEqual(places.find_places("Northern Mexico"), [])
        self.assertEqual(places.find_places("Northeast Asia"), [])
        # A whole name in the table is still read: North Korea isn't South Korea.
        self.assertEqual(places.find_places("North Korea"), ["North Korea"])
        self.assertEqual(places.find_places("Northern Ireland"), ["United Kingdom"])

    def test_republic_of_china_is_taiwan(self):
        """L: Taiwan's official name contains the word China."""
        self.assertEqual(places.find_places("Republic of China"), ["Taiwan"])
        self.assertEqual(places.find_places("People's Republic of China"), ["China"])
        self.assertEqual(places.find_places("Taiwan, ROC"), ["Taiwan"])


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
        self.assertEqual(result.evidence, 'The description says: "Candidates must reside in the United States."')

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
        self.assertIn('"You must reside in Ruritania."', result.evidence)


class CityTests(unittest.TestCase):
    """L1: major cities are known places, narrower than their country."""

    def test_cities_of_the_profile_countries(self):
        for city, country in (("Budapest", "Hungary"), ("Tokyo", "Japan"), ("Osaka", "Japan"),
                              ("Taipei", "Taiwan"), ("New Taipei City", "Taiwan")):
            with self.subTest(city=city):
                found = places.find_places(city)
                self.assertEqual(len(found), 1)
                self.assertEqual(places.CITIES[found[0]][1], country)

    def test_city_in_a_description_is_restricted_to_the_city(self):
        result = label("You must live in Osaka, Japan.")
        self.assertEqual((result.scope, result.allowed), (ll.RESTRICTED, ["Osaka"]))

    def test_city_never_covers_its_whole_country(self):
        self.assertFalse(places.covers(["Budapest"], "Hungary"))
        self.assertTrue(places.contained_in("Budapest", ["Hungary"]))
        self.assertFalse(places.contained_in("Hungary", ["Budapest"]))

    def test_greater_china_is_china_hong_kong_and_taiwan(self):
        self.assertEqual(places.find_places("Greater China"), ["Greater China"])
        for country in ("China", "Hong Kong", "Taiwan"):
            self.assertTrue(places.covers(["Greater China"], country))
        self.assertFalse(places.covers(["Greater China"], "Japan"))


class PartialMatchTests(unittest.TestCase):
    """L2: a known name inside a longer, different name isn't that place."""

    def test_names_that_contain_a_known_name(self):
        for text in ("Northern Mexico", "New Mexico", "New South Wales", "Northeast Asia", "America",
                     "Bank of America"):
            with self.subTest(text=text):
                self.assertEqual(places.find_places(text), [])

    def test_real_names_still_match(self):
        self.assertEqual(places.find_places("New Zealand"), ["New Zealand"])
        self.assertEqual(places.find_places("the Americas"), ["Americas"])
        self.assertEqual(places.find_places("Latin America"), ["Latin America"])
        self.assertEqual(places.find_places("United States of America"), ["United States"])

    def test_middle_east_has_no_sub_saharan_countries(self):
        for region in ("Middle East", "MENA"):
            for country in ("Kenya", "Nigeria", "South Africa"):
                with self.subTest(region=region, country=country):
                    self.assertFalse(places.covers([region], country))
        self.assertTrue(places.covers(["MENA"], "Morocco"))
        self.assertTrue(places.covers(["EMEA"], "Kenya"))


class SourceFieldTests(unittest.TestCase):
    """M6: source fields follow the same rules as the description."""

    def remoteok(self, location):
        return fetch_jobs.remoteok_to_job(remoteok_raw(location=location))

    def test_unknown_place_in_a_source_field_is_unclear(self):
        for location in ("Ruritania", "San Francisco, CA", "New Mexico", "West Africa", "America"):
            with self.subTest(location=location):
                job = self.remoteok(location)
                self.assertEqual((job.location_scope, job.allowed_locations), ("unclear", []))
                self.assertIn("doesn't know the place", job.location_evidence)

    def test_same_unknown_place_same_label_everywhere(self):
        in_description = label("You must reside in Ruritania.")
        in_source = self.remoteok("Ruritania")
        self.assertEqual(in_description.scope, in_source.location_scope)

    def test_remote_is_never_a_place(self):
        job = self.remoteok("Remote, Japan")
        self.assertEqual((job.location_scope, job.allowed_locations), ("restricted", ["Japan"]))
        job = self.remoteok("Remote - Hungary")
        self.assertEqual(job.allowed_locations, ["Hungary"])

    def test_city_in_a_source_field(self):
        self.assertEqual(self.remoteok("Tokyo").allowed_locations, ["Tokyo"])
        self.assertEqual(self.remoteok("Taipei, Taiwan").allowed_locations, ["Taipei"])

    def test_exception_in_a_jobicy_field(self):
        job = fetch_jobs.jobicy_to_job(jobicy_raw(jobGeo="Anywhere, except US"))
        self.assertEqual((job.location_scope, job.allowed_locations), ("unclear", []))


class NarrowerSourceTests(unittest.TestCase):
    """M4: the description may narrow the source's places, never widen them."""

    def test_wider_description_is_a_conflict(self):
        result = label("Candidates based in Europe are welcome.", scope="restricted", allowed=["Germany"],
                       evidence="Himalayas location restrictions: Germany")
        self.assertEqual((result.scope, result.allowed), (ll.UNCLEAR, []))
        self.assertIn("Himalayas location restrictions: Germany", result.evidence)
        self.assertIn('"Candidates based in Europe are welcome."', result.evidence)

    def test_different_country_is_a_conflict(self):
        result = label("You must reside in Hungary.", scope="restricted", allowed=["Germany"])
        self.assertEqual(result.scope, ll.UNCLEAR)

    def test_narrower_description_is_kept(self):
        for allowed, sentence, expected in (
            (["Europe"], "Candidates must be based in Germany.", ["Germany"]),
            (["EMEA"], "You must reside in the EU.", ["EU"]),
            (["Hungary"], "You must reside in Budapest.", ["Budapest"]),
        ):
            with self.subTest(sentence=sentence):
                result = label(sentence, scope="restricted", allowed=allowed)
                self.assertEqual((result.scope, result.allowed), (ll.RESTRICTED, expected))


class UnclearHasNoPlacesTests(unittest.TestCase):
    """L3: an unclear label never carries places, so nothing later can treat
    unconfirmed places as true."""

    def test_source_and_description_disagree(self):
        result = label("Work from anywhere in the world!", scope="restricted", allowed=["United States"],
                       evidence='Remote OK location field: "US"')
        self.assertEqual((result.scope, result.allowed), (ll.UNCLEAR, []))

    def test_every_unclear_label_is_empty(self):
        for description, scope, allowed in (
            ("We cannot hire in Hungary.", "restricted", ["Hungary"]),
            ("You must reside in Ruritania.", "restricted", ["Germany"]),
            ("Candidates based in Europe are welcome.", "restricted", ["Germany"]),
            ("Write docs.", "restricted", ["Ruritania"]),
        ):
            with self.subTest(description=description):
                result = label(description, scope=scope, allowed=allowed)
                self.assertEqual((result.scope, result.allowed), (ll.UNCLEAR, []))


class SafetyPrincipleTests(unittest.TestCase):
    """When a sentence mentions location but the rules can't read it with
    confidence, the job is unclear, with that sentence as evidence."""

    def check_unclear(self, sentences, scope="worldwide", allowed=()):
        for sentence in sentences:
            with self.subTest(sentence=sentence):
                result = label(f"Remote role. {sentence} Apply now.", scope=scope, allowed=allowed)
                self.assertEqual(result.scope, ll.UNCLEAR)
                self.assertIn(f'"{sentence}"', result.evidence)
                self.assertEqual(result.allowed, [])

    def test_negations_never_become_permissions(self):
        """H1"""
        self.check_unclear([
            "We cannot hire in Germany.",
            "We are unable to hire candidates in India or Brazil.",
            "Unfortunately we're unable to hire in the UK.",
            "This role is not open to candidates in California.",
            "We can't employ people in the EU at this time.",
            "We do not currently support employees based in Hungary.",
        ])

    def test_negation_wins_over_a_source_that_lists_the_country(self):
        self.check_unclear(["We cannot hire in Hungary."], scope="restricted", allowed=["Hungary", "Japan"])

    def test_sponsorship_negation_is_not_about_location(self):
        self.assertEqual(label("We are not able to sponsor visas.").scope, ll.WORLDWIDE)
        result = label("You must be authorized to work in the US; we are not able to sponsor visas.")
        self.assertEqual((result.scope, result.allowed), (ll.RESTRICTED, ["United States"]))

    def test_exceptions_never_become_permissions(self):
        """H3"""
        self.check_unclear([
            "Work from anywhere except the US.",
            "Remote worldwide, excluding India and China.",
            "We hire globally, outside of the EU.",
            "Open to candidates anywhere other than Russia.",
            "You must live in the US (excluding California).",
        ])

    def test_exception_in_the_source_field(self):
        result = label("Write docs.", scope="restricted", allowed=["Worldwide except US"],
                       evidence='Remote OK location field: "Worldwide except US"')
        self.assertEqual((result.scope, result.allowed), (ll.UNCLEAR, []))
        self.assertIn("Worldwide except US", result.evidence)

    def test_preferences_are_unclear(self):
        """M3"""
        self.check_unclear([
            "We prefer candidates in Europe but are open to anywhere.",
            "Candidates in the EU are preferred.",
            "US-based contributors are preferred, though highly qualified professionals from other "
            "locations will be considered.",
        ])

    def test_location_rule_without_a_place(self):
        """H2"""
        self.check_unclear([
            "We only employ people in countries where we have an entity.",
            "You must be based in one of our supported countries.",
        ])

    def test_sentences_that_disagree(self):
        """M1: every sentence is read, not just the first."""
        result = label("You must reside in the US. Applicants must be eligible to work in Germany.")
        self.assertEqual(result.scope, ll.UNCLEAR)
        self.assertIn('"You must reside in the US."', result.evidence)
        self.assertIn('"Applicants must be eligible to work in Germany."', result.evidence)
        result = label("We hire from anywhere. Candidates must reside in the US.")
        self.assertEqual(result.scope, ll.UNCLEAR)

    def test_sentences_that_agree(self):
        result = label("You must reside in the US. Candidates must be authorized to work in the United States.")
        self.assertEqual((result.scope, result.allowed), (ll.RESTRICTED, ["United States"]))

    def test_later_sentence_is_read(self):
        """M1: a restriction in the fifth sentence still counts."""
        result = label("We make tools. We are remote. We love docs. We value kindness. US residents only.")
        self.assertEqual((result.scope, result.allowed), (ll.RESTRICTED, ["United States"]))


class MoreRestrictionPhrasingTests(unittest.TestCase):
    """H2 and M5"""

    def test_phrasings(self):
        cases = {
            "This position is remote within the US.": ["United States"],
            "Fully remote across Europe.": ["Europe"],
            "US citizens only.": ["United States"],
            "You must be a citizen of Canada.": ["Canada"],
            "You must be a resident of the EU.": ["EU"],
            "Must be a US citizen or permanent resident.": ["United States"],
            "Open to US-based candidates.": ["United States"],
            "Candidates must reside in one of the following countries: US, Canada, UK.":
                ["United States", "Canada", "United Kingdom"],
            "Hungary, Japan only.": ["Hungary", "Japan"],
            "Remote (US and Canada only)": ["United States", "Canada"],
            "Open to US and Canada residents only.": ["United States", "Canada"],
            "Candidates must be based in Southeast Asia.": ["Southeast Asia"],
        }
        for description, expected in cases.items():
            with self.subTest(description=description):
                result = label(description)
                self.assertEqual((result.scope, result.allowed), (ll.RESTRICTED, expected))

    def test_not_open_to_candidates_in(self):
        self.assertEqual(label("Not open to candidates in Hungary.").scope, ll.UNCLEAR)


class OtherTopicsTests(unittest.TestCase):
    """M2: places that are about customers, teams, skills, or languages."""

    def test_ignored(self):
        for sentence in (
            "You must be able to work in English.",
            "Experience with EU-only data regulations is a must.",
            "Our customers are in the US and Europe.",
            "Our team is spread across Europe and Asia.",
            "Experience in US healthcare is preferred.",
            "Knowledge of UK GAAP is required.",
            "We are a US-based company hiring worldwide.",
        ):
            with self.subTest(sentence=sentence):
                self.assertEqual(label(sentence).scope, ll.WORLDWIDE)

    def test_restriction_next_to_another_topic(self):
        for sentence in ("You must be based in the US to work with our clients in Europe.",
                         "We are hiring in the US and serve customers in Europe."):
            with self.subTest(sentence=sentence):
                result = label(sentence)
                self.assertEqual((result.scope, result.allowed), (ll.RESTRICTED, ["United States"]))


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

    def test_timezones_never_decide_scope(self):
        """H5: a place used as a timezone isn't a place to live."""
        for sentence in ("Remote within US time zones.", "You must be located in a US time zone.",
                         "Must be based in EST.", "Preferably based in EU time zones."):
            with self.subTest(sentence=sentence):
                result = label(sentence)
                self.assertEqual(result.scope, ll.WORLDWIDE)
                self.assertIsNotNone(result.timezone)

    def test_source_field_timezone_notes(self):
        """H5"""
        cases = {
            "Anywhere (UTC)": ("Anywhere", "UTC"),
            "Americas (EST)": ("Americas", "EST"),
            "(CET +/- 3)": ("", "CET +/- 3"),
            "Europe, CET": ("Europe", "CET"),
            "UTC-5 to UTC+3": ("", "UTC-5 to UTC+3"),
            "Worldwide [GMT+8]": ("Worldwide", "GMT+8"),
        }
        for field, expected in cases.items():
            with self.subTest(field=field):
                self.assertEqual(ll.split_source_timezone(field), expected)

    def test_source_timezone_note_through_the_collector(self):
        job = fetch_jobs.remoteok_to_job(remoteok_raw(location="Anywhere (UTC)"))
        self.assertEqual((job.location_scope, job.timezone_requirement), ("worldwide", "UTC"))
        job = fetch_jobs.remoteok_to_job(remoteok_raw(location="Americas (EST)"))
        self.assertEqual((job.location_scope, job.allowed_locations), ("restricted", ["Americas"]))
        job = fetch_jobs.jobicy_to_job(jobicy_raw(jobGeo="(CET +/- 3)", jobDescription="<p>Write docs.</p>"))
        self.assertEqual((job.location_scope, job.timezone_requirement), ("unclear", "CET +/- 3"))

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
        self.assertIn('"Candidates must reside in the United States."', job.location_evidence)

    def test_jobicy_country_list_is_normalized(self):
        job = fetch_jobs.jobicy_to_job(jobicy_raw(jobGeo="Canada, USA"))
        self.assertEqual(job.allowed_locations, ["Canada", "United States"])
        self.assertEqual(job.location_evidence, 'Jobicy location field: "Canada, USA"')

    def test_jobicy_empty_location_with_worldwide_description(self):
        job = fetch_jobs.jobicy_to_job(jobicy_raw(jobGeo="", jobDescription="<p>We hire from anywhere.</p>"))
        self.assertEqual(job.location_scope, "worldwide")



class TitleTests(unittest.TestCase):
    """A title can name where the job is, even when the source and the
    description don't. Real case: "Project Manager - India (Gift City)" at
    Alpaca reached a near-miss list for a Hungary, Japan, and Taiwan profile."""

    ALPACA = "Project Manager - India (Gift City)"

    def test_worldwide_source_with_a_place_in_the_title_is_unclear(self):
        result = ll.label_location("worldwide", [], WORLDWIDE_SOURCE, "Join our team.", title=self.ALPACA)
        self.assertEqual((result.scope, result.allowed), ("unclear", []))
        self.assertEqual(result.evidence, f'The title names a place: "{self.ALPACA}"')

    def test_region_in_the_title_is_unclear_too(self):
        for title in ("EMEA Support Specialist", "Documentation Writer - LATAM"):
            with self.subTest(title=title):
                result = ll.label_location("worldwide", [], WORLDWIDE_SOURCE, "", title=title)
                self.assertEqual(result.scope, "unclear")

    def test_title_inside_the_allowed_places_keeps_the_label(self):
        result = ll.label_location("restricted", ["India"], "Himalayas restricts to India", "", title=self.ALPACA)
        self.assertEqual((result.scope, result.allowed), ("restricted", ["India"]))
        result = ll.label_location("restricted", ["Asia"], "Himalayas restricts to Asia", "", title=self.ALPACA)
        self.assertEqual(result.scope, "restricted")

    def test_title_outside_the_allowed_places_is_unclear(self):
        result = ll.label_location("restricted", ["Japan"], "Himalayas restricts to Japan", "", title=self.ALPACA)
        self.assertEqual(result.scope, "unclear")

    def test_language_and_customer_words_are_not_places(self):
        for title in ("Japanese Support Specialist", "Spanish Translator", "Customer Success, US Customers",
                      "Support Specialist (Remote, Worldwide)"):
            with self.subTest(title=title):
                result = ll.label_location("worldwide", [], WORLDWIDE_SOURCE, "", title=title)
                self.assertEqual(result.scope, "worldwide")

    def test_the_collector_passes_the_title(self):
        job = fetch_jobs.himalayas_to_job(himalayas_raw(title=self.ALPACA))
        self.assertEqual(job.location_scope, "unclear")
        job = fetch_jobs.remoteok_to_job(remoteok_raw(position=self.ALPACA, location="Worldwide"))
        self.assertEqual(job.location_scope, "unclear")
        job = fetch_jobs.jobicy_to_job(jobicy_raw(jobTitle=self.ALPACA, jobGeo="Anywhere"))
        self.assertEqual(job.location_scope, "unclear")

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

    def test_cities_never_pass(self):
        result = self.assess_location(location_scope="restricted", allowed_locations=["Budapest", "Tokyo", "Taipei"])
        self.assertEqual(result.excluded, "location not open to you")

    def test_greater_china_counts_for_taiwan_only(self):
        passes = self.assess_location(location_scope="restricted",
                                      allowed_locations=["Greater China", "Hungary", "Japan"])
        self.assertIsNone(passes.excluded)
        fails = self.assess_location(location_scope="restricted", allowed_locations=["Greater China", "Hungary"])
        self.assertEqual(fails.excluded, "location not open to you")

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


class BenefitTextTests(unittest.TestCase):
    """Benefit text names where a perk applies, not where you can work. Real
    case: Himalayas worldwide jobs whose benefits said "In certain countries
    medical, dental..." were labelled `unclear`."""

    def test_benefits_in_certain_countries_keep_a_worldwide_job_worldwide(self):
        for sentence in (
            # Real wording, from four Jobicy postings on 2026-12-06:
            "In certain countries medical, dental and vision is fully covered for employees & their dependents.",
            "In certain countries medical, dental and vision insurance is provided.",
            "We offer health insurance in certain countries.",
            "Employees in eligible countries receive a 401(k) match.",
            "Paid parental leave in select countries.",
            "A home office stipend, plus pension contributions in supported countries.",
        ):
            with self.subTest(sentence=sentence):
                result = label(f"Write our docs. {sentence} Join us.")
                self.assertEqual((result.scope, result.reason), ("worldwide", None))

    def test_benefit_text_keeps_a_restricted_job_restricted(self):
        result = label("In certain countries medical, dental and vision insurance is provided.",
                       scope="restricted", allowed=["Japan"], evidence="Himalayas location restrictions: Japan")
        self.assertEqual((result.scope, result.allowed), ("restricted", ["Japan"]))

    def test_a_vague_rule_about_who_may_apply_stays_unclear(self):
        for sentence in (
            "Candidates in certain countries get health insurance.",
            "We hire in select countries and offer medical benefits.",
            "This role is open to applicants in approved locations, with full benefits.",
            "You must be based in one of our supported countries.",
            "We can only hire in countries where we have an entity.",
        ):
            with self.subTest(sentence=sentence):
                result = label(sentence)
                self.assertEqual((result.scope, result.reason), ("unclear", ll.VAGUE_RULE))


class UnclearReasonTests(unittest.TestCase):
    """Every `unclear` label says which rule made it unclear, so the daily log
    can count them. Other labels have no reason."""

    def test_each_rule_has_its_reason(self):
        japan = ("restricted", ["Japan"], "Himalayas location restrictions: Japan")
        cases = [
            (ll.NEGATION_RULE, ("We cannot hire in Germany.",)),
            (ll.EXCEPTION_RULE, ("Work from anywhere except the United States.",)),
            (ll.PREFERENCE_RULE, ("Candidates based in Europe preferred.",)),
            (ll.VAGUE_RULE, ("We hire in select countries.",)),
            (ll.DISAGREES, ("You must reside in the United States. Work from anywhere in the world.",)),
            (ll.DIFFERENT_PLACES, ("You must reside in the United States. Candidates must be based in Canada.",)),
            (ll.WIDER_THAN_SOURCE, ("Candidates must be based in Europe.", *japan)),
            (ll.SOURCE_VS_WORLDWIDE, ("Work from anywhere in the world.", *japan)),
            (ll.NOT_STATED, ("Join our team.", "unclear", [], "Jobicy location field: none")),
            (ll.SOURCE_UNKNOWN_PLACE, ("Join our team.", "restricted", ["Atlantis"], "Himalayas: Atlantis")),
        ]
        for reason, args in cases:
            with self.subTest(reason=reason):
                result = label(*args)
                self.assertEqual((result.scope, result.reason), ("unclear", reason))

    def test_a_place_in_the_title_has_its_reason(self):
        result = ll.label_location("worldwide", [], WORLDWIDE_SOURCE, "", title="Support Engineer - India")
        self.assertEqual(result.reason, ll.TITLE_NAMES_PLACE)

    def test_worldwide_and_restricted_labels_have_no_reason(self):
        self.assertIsNone(label("Join our team.").reason)
        self.assertIsNone(label("You must reside in the United States.").reason)

    def test_reasons_are_short_and_different(self):
        self.assertEqual(len(set(ll.UNCLEAR_REASONS)), len(ll.UNCLEAR_REASONS))
        for reason in ll.UNCLEAR_REASONS:
            self.assertLessEqual(len(reason), 45)

    def test_the_collector_keeps_the_reason_on_the_job(self):
        job = fetch_jobs.himalayas_to_job(himalayas_raw(description="<p>We hire in select countries.</p>"))
        self.assertEqual((job.location_scope, job.unclear_reason), ("unclear", ll.VAGUE_RULE))
        job = fetch_jobs.himalayas_to_job(himalayas_raw())
        self.assertIsNone(job.unclear_reason)



# A Himalayas locationRestrictions list as a job open in "EMEA" spells it out,
# with one name WFHeaven doesn't know: Transnistria isn't in ISO 3166.
EMEA_LIST = [
    "Albania", "Andorra", "Austria", "Belgium", "Bosnia and Herzegovina", "Bulgaria", "Croatia",
    "Cyprus", "Czechia", "Denmark", "Estonia", "Faroe Islands", "Finland", "France", "Germany",
    "Gibraltar", "Greece", "Guernsey", "Hungary", "Iceland", "Ireland", "Isle of Man", "Italy",
    "Jersey", "Kosovo", "Latvia", "Liechtenstein", "Lithuania", "Luxembourg", "Malta", "Moldova",
    "Monaco", "Montenegro", "Netherlands", "North Macedonia", "Norway", "Poland", "Portugal",
    "Romania", "San Marino", "Serbia", "Slovakia", "Slovenia", "Spain", "Sweden", "Switzerland",
    "Ukraine", "United Kingdom", "Vatican City", "Bahrain", "Egypt", "Israel", "Jordan", "Kuwait",
    "Lebanon", "Oman", "Qatar", "Saudi Arabia", "Türkiye", "United Arab Emirates", "Ghana", "Kenya",
    "Morocco", "Nigeria", "Réunion", "Côte d'Ivoire", "South Africa", "Transnistria",
]


class AllCountriesTests(unittest.TestCase):
    """Every ISO 3166-1 country and territory is known, with its region."""

    def test_every_iso_entry_is_in_the_table(self):
        # ISO 3166-1's 249 entries, plus Kosovo, which has no ISO code yet.
        self.assertEqual(len(places.COUNTRIES), 250)
        self.assertEqual(set(places.SUBREGION), set(places.COUNTRIES))

    def test_every_alias_reads_as_its_own_country(self):
        for country, aliases in places.COUNTRIES.items():
            for name in [country, *aliases]:
                with self.subTest(name=name):
                    self.assertEqual(places.canonical_country(name), country)

    def test_names_that_used_to_make_jobs_unclear_are_known(self):
        names = ["Andorra", "Monaco", "San Marino", "Isle of Man", "Jersey", "Gibraltar", "Puerto Rico",
                 "Russia", "Belarus", "Myanmar", "Eswatini", "Côte d'Ivoire", "Réunion", "Curaçao",
                 "Åland Islands", "São Tomé and Príncipe", "Korea, Republic of", "Türkiye",
                 "Congo, The Democratic Republic of the", "Iran, Islamic Republic of", "Viet Nam",
                 "Taiwan, Province of China", "Holy See (Vatican City State)", "Russian Federation"]
        for name in names:
            with self.subTest(name=name):
                source = ll.read_source_places([name])
                self.assertEqual(source.unknown, [])
                self.assertEqual(len(source.known), 1)
        self.assertEqual(ll.read_source_places(["Korea, Republic of"]).known, ["South Korea"])
        self.assertEqual(ll.read_source_places(["Taiwan, Province of China"]).known, ["Taiwan"])
        self.assertEqual(ll.read_source_places(["Congo, The Democratic Republic of the"]).known,
                         ["Democratic Republic of the Congo"])

    def test_accented_names_are_one_word(self):
        # Before, "Réunion" was read as the words "R" and "union".
        self.assertEqual(places.find_places("Open in Réunion and Curaçao"), ["Réunion", "Curaçao"])
        self.assertEqual(ll.read_source_places(["Reunion"]).known, ["Réunion"])
        unknown = ll.read_source_places(["Île Imaginaire"])
        self.assertEqual((unknown.known, unknown.unknown), ([], ["Île Imaginaire"]))

    def test_names_that_are_also_words_are_read_only_in_lists(self):
        for name in ("Georgia", "Jordan", "Chad", "Jersey"):
            with self.subTest(name=name):
                self.assertEqual(places.find_places(f"You must be based in {name}."), [])
                self.assertEqual(ll.read_source_places([name]).known, [name])
        # So the US state stays an unknown place in a description.
        self.assertEqual(label("You must reside in Georgia.").scope, ll.UNCLEAR)
        self.assertEqual(places.find_places("New Jersey"), [])
        self.assertEqual(places.find_places("a company reunion"), [])

    def test_regions_cover_their_new_countries(self):
        self.assertTrue(places.covers(["EMEA"], "Ghana"))
        self.assertTrue(places.covers(["Europe"], "Andorra"))
        self.assertTrue(places.covers(["Africa"], "Egypt"))
        self.assertFalse(places.covers(["Sub-Saharan Africa"], "Egypt"))
        self.assertTrue(places.covers(["Sub-Saharan Africa"], "Kenya"))
        self.assertTrue(places.covers(["Oceania"], "Fiji"))
        self.assertTrue(places.covers(["APAC"], "Fiji"))
        self.assertTrue(places.covers(["Latin America"], "Mexico"))
        self.assertFalse(places.covers(["South America"], "Mexico"))
        self.assertTrue(places.covers(["Central America"], "Panama"))
        self.assertTrue(places.covers(["Greater China"], "Macao"))

    def test_sanctioned_countries_are_in_no_region(self):
        for country in places.SANCTIONED:
            for region, (_, countries) in places.REGIONS.items():
                with self.subTest(country=country, region=region):
                    self.assertNotIn(country, countries)


class UnknownNamesInAListTests(unittest.TestCase):
    """A name WFHeaven doesn't know in a list of places can only add a place
    where the job is open. It doesn't hide the places the list does name."""

    def himalayas(self, places_list, description="<p>Write our help center.</p>"):
        return fetch_jobs.himalayas_to_job(himalayas_raw(locationRestrictions=places_list,
                                                         description=description))

    def assess(self, job, countries):
        return rank_jobs.assess(fetch_jobs.asdict(job),
                                make_profile(can_work_from=countries))

    def test_an_emea_list_with_one_unknown_name_is_restricted(self):
        job = self.himalayas(EMEA_LIST)
        self.assertEqual(job.location_scope, ll.RESTRICTED)
        self.assertEqual(len(job.allowed_locations), len(EMEA_LIST) - 1)
        self.assertIn("Jordan", job.allowed_locations)
        self.assertIn("Réunion", job.allowed_locations)
        self.assertEqual(job.unknown_source_places, 1)
        self.assertIsNone(job.unclear_reason)
        self.assertIn("doesn't know 1 of these places", job.location_evidence)

    def test_open_to_a_tester_whose_countries_the_list_names(self):
        job = self.himalayas(EMEA_LIST)
        for countries in (["Hungary"], ["Hungary", "Ghana"], ["Turkey", "Jersey"]):
            with self.subTest(countries=countries):
                self.assertIsNone(self.assess(job, countries).excluded)

    def test_unclear_to_any_other_tester(self):
        job = self.himalayas(EMEA_LIST)
        for countries in (["Japan"], ["Hungary", "Japan"]):
            with self.subTest(countries=countries):
                self.assertEqual(self.assess(job, countries).excluded, rank_jobs.LOCATION_UNCLEAR)

    def test_a_region_in_the_list_isnt_enough(self):
        # The list must name the tester's country itself.
        job = self.himalayas(["Europe", "Transnistria"])
        self.assertEqual((job.location_scope, job.unknown_source_places), (ll.RESTRICTED, 1))
        self.assertEqual(self.assess(job, ["Hungary"]).excluded, rank_jobs.LOCATION_UNCLEAR)

    def test_a_list_without_unknown_names_works_as_before(self):
        job = self.himalayas(["Europe", "Japan"])
        self.assertEqual(job.unknown_source_places, 0)
        self.assertIsNone(self.assess(job, ["Hungary", "Japan"]).excluded)
        self.assertEqual(self.assess(job, ["Taiwan"]).excluded, rank_jobs.LOCATION_NOT_OPEN)

    def test_still_unclear_when_the_list_is_not_just_names(self):
        for places_list in (["Transnistria"], ["Germany (contractors)", "France"],
                            ["Germany", "Residents only"], ["Germany", "Zone 3"]):
            with self.subTest(places_list=places_list):
                job = self.himalayas(places_list)
                self.assertEqual((job.location_scope, job.unclear_reason), (ll.UNCLEAR, ll.SOURCE_UNKNOWN_PLACE))
                self.assertEqual(job.unknown_source_places, 0)

    def test_free_text_location_fields_stay_unclear(self):
        # Remote OK's location is free text, not a list of places.
        job = fetch_jobs.remoteok_to_job(remoteok_raw(location="Germany, Transnistria"))
        self.assertEqual((job.location_scope, job.unclear_reason), (ll.UNCLEAR, ll.SOURCE_UNKNOWN_PLACE))

    def test_the_description_still_decides_first(self):
        job = self.himalayas(EMEA_LIST, "<p>You must reside in Germany.</p>")
        self.assertEqual((job.location_scope, job.allowed_locations, job.unknown_source_places),
                         (ll.RESTRICTED, ["Germany"], 0))
        job = self.himalayas(EMEA_LIST, "<p>Work from anywhere in the world.</p>")
        self.assertEqual((job.location_scope, job.unclear_reason), (ll.UNCLEAR, ll.SOURCE_VS_WORLDWIDE))
        job = self.himalayas(EMEA_LIST, "<p>We cannot hire in Germany.</p>")
        self.assertEqual((job.location_scope, job.unclear_reason), (ll.UNCLEAR, ll.NEGATION_RULE))


if __name__ == "__main__":
    unittest.main()
