"""Rank collected jobs against a profile, with simple rules and no AI.

Reads a job file written by the collector and a profile file, removes the jobs
that break the profile's rules, scores the rest, and shows the best ones with
the reasons for each score.

Run it from the repository root:

    python ranker/rank_jobs.py data/jobs-2026-12-04.json

See docs/developer/rank-jobs.md for how scoring works and how to edit the
profile. The design choices are in ADR 0005.
Needs PyYAML to read the profile: pip install -r requirements.txt

The profile is data and ranking is a separate function. The daily run ranks
once per tester: daily/daily_run.py builds each profile with
profile_from_dict() and calls rank_result().

With --seen, the ranker skips jobs it has picked before. It only reads the
memory: seen_jobs.py adds today's picks, after the email is sent (ADR 0006,
ADR 0007).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

import yaml

from seen_jobs import job_hash, load_seen

# The place table lives with the location labeller in collector/ (ADR 0003).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collector"))
from places import canonical_country, covers  # noqa: E402

DEFAULT_PROFILE = Path("profiles/gergely.yaml")
DEFAULT_LIMIT = 10
DEFAULT_NEAR_MISSES = 5
DEFAULT_WORTH_CHECKING = 3
DEFAULT_AI_TRAINING_GIGS = 3
AI_TRAINING_MODES = ("hide", "separate", "mixed")  # ADR 0009

LEVEL_BOOST = 2  # Points for each boost_levels word found.
NO_SALARY_PENALTY = 3  # Points taken off when a job shows no usable salary.

# How many times a salary is paid in a year.
PERIODS_PER_YEAR = {
    "annual": 1, "annually": 1, "yearly": 1, "year": 1,
    "monthly": 12, "month": 12,
    "weekly": 52, "week": 52,
    "daily": 260, "day": 260,
    "hourly": 2080, "hour": 2080,
}


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------


@dataclass
class Profile:
    """What one person wants. Loaded from a profile file; see load_profile()."""

    target_titles: dict[str, float]
    skills: dict[str, float] = field(default_factory=dict)
    languages: dict[str, float] = field(default_factory=dict)
    exclude_titles: list[str] = field(default_factory=list)
    exclude_seniority: list[str] = field(default_factory=list)
    boost_levels: list[str] = field(default_factory=list)
    exclude_companies: list[str] = field(default_factory=list)
    experience_years: int = 0
    experience_leeway: int = 0
    min_salary_usd_per_year: float = 0
    can_work_from: list[str] = field(default_factory=list)  # Canonical country names.
    ai_training: str = "separate"  # What to do with AI-training gigs: AI_TRAINING_MODES.


WEIGHT_FIELDS = {"target_titles", "skills", "languages"}
LIST_FIELDS = {"exclude_titles", "exclude_seniority", "boost_levels", "exclude_companies"}
NUMBER_FIELDS = {"experience_years", "experience_leeway", "min_salary_usd_per_year"}
COUNTRY_FIELDS = {"can_work_from"}
CHOICE_FIELDS = {"ai_training": AI_TRAINING_MODES}


class ProfileError(ValueError):
    """The profile file can't be read. The message names the line."""


def _check_text(name: str, phrases) -> None:
    """Every phrase must be text. YAML reads some bare words, such as `no` or
    `on`, as true or false, and numbers as numbers."""
    for phrase in phrases:
        if not isinstance(phrase, str):
            raise ProfileError(f"{name}: {phrase!r} isn't text; put it in quotes")


def profile_from_dict(data: dict) -> Profile:
    """Check every field and build a Profile. Unknown fields are errors."""
    known = WEIGHT_FIELDS | LIST_FIELDS | NUMBER_FIELDS | COUNTRY_FIELDS | set(CHOICE_FIELDS)
    unknown = set(data) - known
    if unknown:
        raise ProfileError(f"unknown field(s): {', '.join(sorted(unknown))}")
    if not data.get("target_titles"):
        raise ProfileError("target_titles is required and can't be empty")

    values: dict = {}
    for name, value in data.items():
        if name in WEIGHT_FIELDS:
            if not isinstance(value, dict) or not all(
                isinstance(w, (int, float)) and not isinstance(w, bool) for w in value.values()
            ):
                raise ProfileError(f"{name}: every entry must be `phrase: number`")
            _check_text(name, value.keys())
            values[name] = {phrase.lower(): float(w) for phrase, w in value.items()}
        elif name in LIST_FIELDS:
            if not isinstance(value, list):
                raise ProfileError(f"{name}: must be a list like [a, b]")
            _check_text(name, value)
            values[name] = [item.lower() for item in value]
        elif name in NUMBER_FIELDS:
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ProfileError(f"{name}: must be a number")
            values[name] = value
        elif name in CHOICE_FIELDS:
            if value not in CHOICE_FIELDS[name]:
                raise ProfileError(f"{name}: must be one of {', '.join(CHOICE_FIELDS[name])}")
            values[name] = value
        else:
            if not isinstance(value, list):
                raise ProfileError(f"{name}: must be a list of countries like [Hungary, Japan]")
            _check_text(name, value)
            countries = []
            for item in value:
                country = canonical_country(item)
                if country is None:
                    raise ProfileError(f"{name}: {item!r} isn't a country the place table knows (collector/places.py)")
                countries.append(country)
            values[name] = countries
    return Profile(**values)


def load_profile(path: Path) -> Profile:
    """Read a profile file. Raises ProfileError naming the file and the problem."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ProfileError("the file must contain `name: value` lines")
        return profile_from_dict(data)
    except yaml.YAMLError as error:
        raise ProfileError(f"{path}: not valid YAML: {error}") from None
    except ProfileError as error:
        raise ProfileError(f"{path}: {error}") from None


# ---------------------------------------------------------------------------
# Matching words and phrases
# ---------------------------------------------------------------------------


_pattern_cache: dict[str, re.Pattern] = {}


def phrase_pattern(phrase: str) -> re.Pattern:
    """Match a phrase as whole words, ignoring case.

    Spaces and hyphens count as the same, so `entry-level` matches
    "entry level". A plural `s` is allowed, so `engineer` matches "Engineers"
    but not "Engineering".
    """
    if phrase not in _pattern_cache:
        words = [re.escape(word) for word in re.split(r"[\s-]+", phrase.strip().lower()) if word]
        _pattern_cache[phrase] = re.compile(
            r"(?<![a-z0-9])" + r"[\s-]+".join(words) + r"s?(?![a-z0-9])"
        )
    return _pattern_cache[phrase]


def found(phrases, text: str) -> list[str]:
    """The phrases that appear in text (text must already be lowercase)."""
    return [phrase for phrase in phrases if phrase_pattern(phrase).search(text)]


# ---------------------------------------------------------------------------
# Experience
# ---------------------------------------------------------------------------

WORD_NUMBERS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15,
    "twenty": 20,
}
_NUM = r"(\d{1,2}|" + "|".join(WORD_NUMBERS) + r")(?:\s*\(\d{1,2}\))?"  # "two (2)"
_YEARS = r"(?:years?|yrs?)\b"
_DASH = r"\s*(?:-|–|—|to)\s*"

YEARS_PATTERN = re.compile(
    r"\b(?:"
    rf"(?P<least>at\s+least|a\s+minimum\s+of|minimum\s+of|minimum|min\.?)\s+{_NUM}\+?\s*{_YEARS}"
    rf"|{_NUM}{_DASH}{_NUM}\s*\+?\s*{_YEARS}"
    rf"|{_NUM}\s*\+\s*{_YEARS}"
    rf"|{_NUM}\s+or\s+more\s+{_YEARS}"
    rf"|{_NUM}\s+{_YEARS}(?:'|’)?\s+(?:of\s+)?(?:[a-z/&-]+\s+){{0,4}}?(?:experience|exp)\b"
    r")"
)


def _number(text: str | None) -> int | None:
    if text is None:
        return None
    return int(text) if text.isdigit() else WORD_NUMBERS[text]


@dataclass
class YearsMention:
    low: int  # The fewest years the posting accepts.
    text: str  # How to show it, such as "2-4 years" or "5+ years".


def find_required_years(description: str) -> list[YearsMention]:
    """Find every "N years of experience" style requirement in a description.

    A mention only counts if its sentence also says "experience" (or "exp"),
    so "founded 10 years ago" or "a 2-year contract" is ignored.
    """
    mentions: list[YearsMention] = []
    for sentence in re.split(r"(?<=[.!?;])\s+|\n+", description.lower()):
        if not re.search(r"\bexp(?:erience|erienced)?\b", sentence):
            continue
        for match in YEARS_PATTERN.finditer(sentence):
            numbers = [_number(g) for g in match.groups()[1:] if g is not None]
            low = numbers[0]
            if match.group("least"):
                text = f"at least {low} {'year' if low == 1 else 'years'}"
            elif len(numbers) == 2:
                text = f"{numbers[0]}-{numbers[1]} years"
            elif "+" in match.group(0) or "more" in match.group(0):
                text = f"{low}+ years"
            else:
                text = f"{low} {'year' if low == 1 else 'years'}"
            mentions.append(YearsMention(low, text))
    return mentions


# ---------------------------------------------------------------------------
# Salary
# ---------------------------------------------------------------------------


def yearly_usd(job: dict) -> float | None:
    """The most a job pays in a year, in US dollars, or None if unknown.

    Uses the top of the range when there is one, because a range that reaches
    the minimum can still be negotiated into it. A missing period is read as
    yearly. Salaries in other currencies count as unknown: the ranker has no
    exchange rates.
    """
    amounts = [job.get("salary_max"), job.get("salary_min")]
    amount = next((a for a in amounts if isinstance(a, (int, float)) and a > 0), None)
    if amount is None or (job.get("salary_currency") or "").upper() != "USD":
        return None
    period = (job.get("salary_period") or "yearly").strip().lower()
    if period not in PERIODS_PER_YEAR:
        return None
    return float(amount) * PERIODS_PER_YEAR[period]


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------


@dataclass
class Assessment:
    """What the ranker decided about one job, and why."""

    job_id: str
    excluded: str | None = None  # Reason, or None if the job can be picked.
    score: float = 0
    matched_titles: dict[str, float] = field(default_factory=dict)
    matched_skills: dict[str, float] = field(default_factory=dict)
    matched_languages: dict[str, float] = field(default_factory=dict)
    matched_levels: list[str] = field(default_factory=list)
    experience: str = "no years mentioned"
    salary_usd_per_year: float | None = None
    location: str = ""  # Where the job can be done, in words.
    location_evidence: str = ""  # The text the location label is based on.
    timezone_requirement: str | None = None  # Shown as "Watch out" in the email.
    ai_training_gig: bool = False  # Tagged "AI-training gig" wherever it's shown.


LOCATION_NOT_OPEN = "location not open to you"
LOCATION_UNCLEAR = "location unclear"
AI_TRAINING_HIDDEN = "AI-training gig (hidden)"
AI_TRAINING_SEPARATE = "AI-training gig"


def location_check(job: dict, profile: Profile) -> tuple[str | None, str]:
    """Is the job open where the profile can work from? Returns (reason, description).

    A job passes if it's worldwide, or if its allowed places cover every
    country in can_work_from, directly or through a region. With an empty
    can_work_from, only worldwide jobs pass.

    If the source's list of places also named places WFHeaven doesn't know
    (unknown_source_places), a job passes only if the list names every
    country in can_work_from itself. For any other profile it's unclear,
    because an unknown name might be another way of writing their country.
    """
    scope = job.get("location_scope")
    allowed = job.get("allowed_locations") or []
    if scope == "worldwide":
        return None, "worldwide"
    if scope == "restricted":
        described = f"open to {', '.join(allowed)}"
        if job.get("unknown_source_places") and profile.can_work_from:
            if all(country in allowed for country in profile.can_work_from):
                return None, described
            return LOCATION_UNCLEAR, "unclear"
        if profile.can_work_from and all(covers(allowed, c) for c in profile.can_work_from):
            return None, described
        return LOCATION_NOT_OPEN, described
    return LOCATION_UNCLEAR, "unclear"


def assess(job: dict, profile: Profile) -> Assessment:
    """Apply the profile's rules to one job and score it.

    Rules run in a fixed order and the first one that fails excludes the job.
    The checks are strict on purpose: a wrong job in the email costs the reader
    more than a missed one.
    """
    title = (job.get("title") or "").lower()
    description = (job.get("description") or "").lower()
    company = (job.get("company") or "").lower()
    result = Assessment(job_id=job.get("id", ""))

    def exclude(reason: str) -> Assessment:
        result.excluded = reason
        return result

    location_problem, result.location = location_check(job, profile)
    result.location_evidence = job.get("location_evidence") or ""
    result.timezone_requirement = job.get("timezone_requirement")
    if location_problem == LOCATION_NOT_OPEN:
        return exclude(LOCATION_NOT_OPEN)
    result.ai_training_gig = bool(job.get("is_ai_training"))
    if result.ai_training_gig and profile.ai_training == "hide":
        return exclude(AI_TRAINING_HIDDEN)
    if found(profile.exclude_companies, company):
        return exclude("excluded company")

    # Experience: every signal is checked and the strictest one wins.
    signals = []
    seniority = found(profile.exclude_seniority, title)
    mentions = find_required_years(description)
    result.matched_levels = found(profile.boost_levels, f"{title}\n{description}")
    if mentions:
        strictest = max(mentions, key=lambda m: m.low)
        signals.append(f"asks {strictest.text}")
    if seniority:
        signals.append(f"title says {', '.join(seniority)}")
    if result.matched_levels:
        signals.append(f"mentions {', '.join(result.matched_levels)}")
    if signals:
        result.experience = "; ".join(signals)

    if seniority:
        return exclude("senior title")
    if found(profile.exclude_titles, title):
        return exclude("excluded title")
    limit = profile.experience_years + profile.experience_leeway
    if mentions and max(m.low for m in mentions) > limit:
        return exclude("asks too many years")

    result.salary_usd_per_year = yearly_usd(job)
    if result.salary_usd_per_year is not None and result.salary_usd_per_year < profile.min_salary_usd_per_year:
        return exclude("salary too low")

    result.matched_skills = {p: profile.skills[p] for p in found(profile.skills, description)}
    result.matched_languages = {
        p: profile.languages[p] for p in found(profile.languages, f"{title}\n{description}")
    }
    result.matched_titles = {p: profile.target_titles[p] for p in found(profile.target_titles, title)}
    if not result.matched_titles:
        # Kept for near_misses(): its skills and languages are already known.
        # A job whose location is unclear isn't known to be open to you, so
        # it's never a near miss.
        result.score = sum(result.matched_skills.values()) + sum(result.matched_languages.values())
        return exclude(LOCATION_UNCLEAR if location_problem == LOCATION_UNCLEAR else "no target title")

    result.score = (
        max(result.matched_titles.values())  # Best title phrase only; see docs.
        + sum(result.matched_skills.values())
        + sum(result.matched_languages.values())
        + LEVEL_BOOST * len(result.matched_levels)
        - (NO_SALARY_PENALTY if result.salary_usd_per_year is None else 0)
    )
    if location_problem == LOCATION_UNCLEAR:
        # Checked last, so the score is known: see worth_checking().
        return exclude(LOCATION_UNCLEAR)
    if result.ai_training_gig and profile.ai_training == "separate":
        # A job that would be a pick, kept for ai_training_gigs().
        return exclude(AI_TRAINING_SEPARATE)
    return result


ALREADY_PICKED = "already picked"


def rank_jobs(jobs: list[dict], profile: Profile, limit: int = DEFAULT_LIMIT, seen=None, hash_job=job_hash):
    """Return (picks, assessments): the best `limit` jobs and every decision.

    Picks are (job, assessment) pairs, highest score first. Ties go to the job
    with a known salary, then to the newest. `seen` holds hashes of jobs
    picked before (see seen_jobs.py). Those jobs are skipped before any other
    rule, so they can't be picks or near misses again. `hash_job` turns a job
    ID into the hash `seen` holds: the daily run passes a keyed hash for each
    tester (ADR 0012).
    """
    seen = seen or {}
    assessments = [
        Assessment(job_id=job.get("id", ""), excluded=ALREADY_PICKED)
        if hash_job(job.get("id", "")) in seen
        else assess(job, profile)
        for job in jobs
    ]
    candidates = [(job, a) for job, a in zip(jobs, assessments) if a.excluded is None]
    candidates.sort(key=lambda pair: pair[0].get("posted_at") or "", reverse=True)
    candidates.sort(
        key=lambda pair: (pair[1].score, pair[1].salary_usd_per_year is not None), reverse=True
    )
    return candidates[:limit], assessments


def near_misses(jobs: list[dict], assessments: list[Assessment], limit: int = DEFAULT_NEAR_MISSES,
                include_ai_training: bool = True):
    """Jobs that matched skills or languages but no target title.

    These passed every other rule, so their titles are candidates to add to
    target_titles. Their score is skills plus languages only. Returns
    (job, assessment) pairs, highest score first. With include_ai_training
    False (profile set to `separate`), AI-training gigs are left out: they
    only appear in their own list.
    """
    misses = [
        (job, a) for job, a in zip(jobs, assessments)
        if a.excluded == "no target title" and a.score > 0 and (include_ai_training or not a.ai_training_gig)
    ]
    misses.sort(key=lambda pair: pair[1].score, reverse=True)
    return misses[:limit]


def worth_checking(jobs: list[dict], assessments: list[Assessment], limit: int = DEFAULT_WORTH_CHECKING,
                   include_ai_training: bool = True):
    """Jobs that would be picks, except that their location is unclear.

    They passed every other rule. The email shows them with the location
    evidence, so a person can decide. Returns (job, assessment) pairs,
    highest score first. include_ai_training works as in near_misses().
    """
    unclear = [
        (job, a) for job, a in zip(jobs, assessments)
        if a.excluded == LOCATION_UNCLEAR and a.matched_titles and (include_ai_training or not a.ai_training_gig)
    ]
    unclear.sort(key=lambda pair: pair[1].score, reverse=True)
    return unclear[:limit]


def ai_training_gigs(jobs: list[dict], assessments: list[Assessment], limit: int = DEFAULT_AI_TRAINING_GIGS):
    """AI-training gigs that would be picks, for a profile set to `separate`.

    They passed every rule and are ranked by the same score as picks.
    Returns (job, assessment) pairs, highest score first.
    """
    gigs = [(job, a) for job, a in zip(jobs, assessments) if a.excluded == AI_TRAINING_SEPARATE]
    gigs.sort(key=lambda pair: pair[1].score, reverse=True)
    return gigs[:limit]


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def _weights(matches: dict[str, float]) -> str:
    return ", ".join(f"{p} ({w:g})" for p, w in matches.items())


def _credit(job: dict, credits: dict) -> str:
    credit = credits.get(job.get("source"), {"name": job.get("source"), "url": ""})
    return f"{credit['name']} ({credit['url']})"


def describe_near_miss(job: dict, a: Assessment, credits: dict) -> str:
    parts = []
    if a.matched_skills:
        parts.append(f"skills: {_weights(a.matched_skills)}")
    if a.matched_languages:
        parts.append(f"languages: {_weights(a.matched_languages)}")
    return "\n".join([
        f"- {job.get('title')} at {job.get('company')} (score {a.score:g}){_tag(a)}",
        f"  Matched {'; '.join(parts)}",
        f"  Apply: {job.get('apply_url')}",
        f"  Source: {_credit(job, credits)}",
    ])


def _tag(a: Assessment) -> str:
    return " [AI-training gig]" if a.ai_training_gig else ""


def describe_pick(rank: int, job: dict, a: Assessment, credits: dict) -> str:
    parts = [f"titles: {_weights(a.matched_titles)}"]
    if a.matched_skills:
        parts.append(f"skills: {_weights(a.matched_skills)}")
    if a.matched_languages:
        parts.append(f"languages: {_weights(a.matched_languages)}")
    if a.matched_levels:
        parts.append("levels: " + ", ".join(f"{lv} (+{LEVEL_BOOST})" for lv in a.matched_levels))
    salary = (
        f"about USD {a.salary_usd_per_year:,.0f} a year"
        if a.salary_usd_per_year is not None
        else f"not usable (-{NO_SALARY_PENALTY})"
    )
    lines = [
        f"{rank}. {job.get('title')} at {job.get('company')} (score {a.score:g}){_tag(a)}",
        f"   Matched {'; '.join(parts)}",
        f"   Experience: {a.experience}",
        f"   Salary: {salary}",
        f"   Location: {a.location}",
    ]
    if a.timezone_requirement:
        lines.append(f"   Watch out: {a.timezone_requirement}")
    lines += [f"   Apply: {job.get('apply_url')}", f"   Source: {_credit(job, credits)}"]
    return "\n".join(lines)


def describe_worth_checking(job: dict, a: Assessment, credits: dict) -> str:
    lines = [
        f"- {job.get('title')} at {job.get('company')} (score {a.score:g}){_tag(a)}",
        f"  Location unclear: {a.location_evidence}",
    ]
    if a.timezone_requirement:
        lines.append(f"  Watch out: {a.timezone_requirement}")
    lines += [f"  Apply: {job.get('apply_url')}", f"  Source: {_credit(job, credits)}"]
    return "\n".join(lines)


def describe_ai_training_gig(job: dict, a: Assessment, credits: dict) -> str:
    lines = [
        f"- {job.get('title')} at {job.get('company')} (score {a.score:g}){_tag(a)}",
        f"  Matched titles: {_weights(a.matched_titles)}",
        f"  Location: {a.location}",
    ]
    if a.timezone_requirement:
        lines.append(f"  Watch out: {a.timezone_requirement}")
    lines += [f"  Apply: {job.get('apply_url')}", f"  Source: {_credit(job, credits)}"]
    return "\n".join(lines)


def rank_result(jobs: list[dict], credits: dict, profile: Profile, today: date, *, seen=None,
                hash_job=job_hash, limit: int = DEFAULT_LIMIT, worth_checking_limit: int = DEFAULT_WORTH_CHECKING,
                ai_training_limit: int = DEFAULT_AI_TRAINING_GIGS, near_miss_limit: int = DEFAULT_NEAR_MISSES) -> dict:
    """Rank jobs for one profile, as the picks file that the mailer reads.

    The same shape `--out` writes, without the file names.
    """
    seen = seen or {}
    picks, assessments = rank_jobs(jobs, profile, limit, seen, hash_job)
    mixed = profile.ai_training == "mixed"
    misses = near_misses(jobs, assessments, near_miss_limit, include_ai_training=mixed)
    checking = worth_checking(jobs, assessments, worth_checking_limit, include_ai_training=mixed)
    gigs = ai_training_gigs(jobs, assessments, ai_training_limit)
    reasons = Counter(a.excluded for a in assessments if a.excluded)
    counts = {
        "jobs": len(jobs),
        "picks": len(picks),
        "worth_checking": len(checking),
        "ai_training_gigs": len(gigs),
        "near_misses": len(misses),
        "already_picked": reasons.get(ALREADY_PICKED, 0),
        "remembered_before": len(seen),
    }
    return {
        "credits": credits,
        "date": today.isoformat(),
        "counts": counts,
        "excluded": dict(reasons),
        "picks": [{"job": job, "assessment": asdict(a)} for job, a in picks],
        "worth_checking": [{"job": job, "assessment": asdict(a)} for job, a in checking],
        "ai_training_gigs": [{"job": job, "assessment": asdict(a)} for job, a in gigs],
        "near_misses": [{"job": job, "assessment": asdict(a)} for job, a in misses],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("jobs_file", type=Path, help="a job file written by the collector")
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE, help=f"profile file (default: {DEFAULT_PROFILE})")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help=f"how many picks to keep (default: {DEFAULT_LIMIT})")
    parser.add_argument("--worth-checking", type=int, default=DEFAULT_WORTH_CHECKING, help=f"how many jobs with an unclear location to show (default: {DEFAULT_WORTH_CHECKING})")
    parser.add_argument("--ai-training-gigs", type=int, default=DEFAULT_AI_TRAINING_GIGS, help=f"with ai_training: separate, how many AI-training gigs to show (default: {DEFAULT_AI_TRAINING_GIGS})")
    parser.add_argument("--near-misses", type=int, default=DEFAULT_NEAR_MISSES, help=f"how many near misses to show (default: {DEFAULT_NEAR_MISSES})")
    parser.add_argument("--out", type=Path, help="also save the picks to this JSON file")
    parser.add_argument("--seen", type=Path, help="memory of earlier picks to skip (read only; see seen_jobs.py)")
    parser.add_argument("--quiet", action="store_true", help="print counts only, never job details (for public logs)")
    parser.add_argument("--today", type=date.fromisoformat, default=datetime.now(timezone.utc).date(), help="date of this run, YYYY-MM-DD (default: today in UTC)")
    args = parser.parse_args(argv)

    try:
        profile = load_profile(args.profile)
    except (OSError, ProfileError) as error:
        print(f"Can't read the profile: {error}", file=sys.stderr)
        return 1
    data = json.loads(args.jobs_file.read_text(encoding="utf-8"))
    jobs, credits = data.get("jobs", []), data.get("credits", {})

    seen = load_seen(args.seen, args.today) if args.seen else {}
    picks, assessments = rank_jobs(jobs, profile, args.limit, seen)
    mixed = profile.ai_training == "mixed"
    misses = near_misses(jobs, assessments, args.near_misses, include_ai_training=mixed)
    checking = worth_checking(jobs, assessments, args.worth_checking, include_ai_training=mixed)
    gigs = ai_training_gigs(jobs, assessments, args.ai_training_gigs)
    reasons = Counter(a.excluded for a in assessments if a.excluded)
    counts = {
        "jobs": len(jobs),
        "picks": len(picks),
        "worth_checking": len(checking),
        "ai_training_gigs": len(gigs),
        "near_misses": len(misses),
        "already_picked": reasons.get(ALREADY_PICKED, 0),
    }
    if args.seen:
        counts["remembered_before"] = len(seen)

    print(f"Read {len(jobs)} jobs. Excluded {sum(reasons.values())}:")
    for reason, count in reasons.most_common():
        print(f"  {count:>4}  {reason}")
    if args.seen:
        print(f"Memory: {counts['remembered_before']} picked jobs remembered before today.")
    if args.quiet:
        print(f"Picks: {len(picks)}. Worth checking: {len(checking)}. "
              f"AI-training gigs: {len(gigs)}. Near misses: {len(misses)}.")
    else:
        print(f"\nTop {len(picks)}:\n")
        for rank, (job, a) in enumerate(picks, start=1):
            print(describe_pick(rank, job, a, credits) + "\n")

    if checking and not args.quiet:
        print("Worth checking: these would be picks, but their location is unclear.\n")
        for job, a in checking:
            print(describe_worth_checking(job, a, credits) + "\n")

    if gigs and not args.quiet:
        print("AI-training gigs (optional): these would be picks, but they're AI-training gigs.\n")
        for job, a in gigs:
            print(describe_ai_training_gig(job, a, credits) + "\n")

    if misses and not args.quiet:
        print("Near misses: no target title, but matched skills or languages.")
        print("Add a title to target_titles if it's a job you want.\n")
        for job, a in misses:
            print(describe_near_miss(job, a, credits) + "\n")

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(
                {
                    "jobs_file": str(args.jobs_file),
                    "profile": str(args.profile),
                    "credits": credits,
                    "date": args.today.isoformat(),
                    "counts": counts,
                    "excluded": dict(reasons),
                    "picks": [{"job": job, "assessment": asdict(a)} for job, a in picks],
                    "worth_checking": [{"job": job, "assessment": asdict(a)} for job, a in checking],
                    "ai_training_gigs": [{"job": job, "assessment": asdict(a)} for job, a in gigs],
                    "near_misses": [{"job": job, "assessment": asdict(a)} for job, a in misses],
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        print(f"Saved {len(picks)} picks to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
