"""Rank collected jobs against a profile, with simple rules and no AI.

Reads a job file written by the collector and a profile file, removes the jobs
that break the profile's rules, scores the rest, and shows the best ones with
the reasons for each score.

Run it from the repository root:

    python ranker/rank_jobs.py data/jobs-2026-12-04.json

See docs/developer/rank-jobs.md for how scoring works and how to edit the
profile. The design choices are in ADR 0005.
Needs PyYAML to read the profile: pip install -r requirements.txt

The profile is data and ranking is a separate function, so one profile can
later become many: load each profile with load_profile() and pass it to
rank_jobs().

With --seen, the ranker skips jobs it has picked before and remembers today's
picks (see seen_jobs.py and ADR 0006).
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

from seen_jobs import job_hash, load_seen, remember, save_seen

DEFAULT_PROFILE = Path("profiles/gergely.yaml")
DEFAULT_LIMIT = 10
DEFAULT_NEAR_MISSES = 5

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
    worldwide_only: bool = True


WEIGHT_FIELDS = {"target_titles", "skills", "languages"}
LIST_FIELDS = {"exclude_titles", "exclude_seniority", "boost_levels", "exclude_companies"}
NUMBER_FIELDS = {"experience_years", "experience_leeway", "min_salary_usd_per_year"}
BOOL_FIELDS = {"worldwide_only"}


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
    known = WEIGHT_FIELDS | LIST_FIELDS | NUMBER_FIELDS | BOOL_FIELDS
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
        else:
            if not isinstance(value, bool):
                raise ProfileError(f"{name}: must be true or false")
            values[name] = value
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
                text = f"at least {low} years"
            elif len(numbers) == 2:
                text = f"{numbers[0]}-{numbers[1]} years"
            elif "+" in match.group(0) or "more" in match.group(0):
                text = f"{low}+ years"
            else:
                text = f"{low} years"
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

    if profile.worldwide_only and job.get("location_scope") != "worldwide":
        return exclude("not worldwide")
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
        result.score = sum(result.matched_skills.values()) + sum(result.matched_languages.values())
        return exclude("no target title")

    result.score = (
        max(result.matched_titles.values())  # Best title phrase only; see docs.
        + sum(result.matched_skills.values())
        + sum(result.matched_languages.values())
        + LEVEL_BOOST * len(result.matched_levels)
        - (NO_SALARY_PENALTY if result.salary_usd_per_year is None else 0)
    )
    return result


ALREADY_PICKED = "already picked"


def rank_jobs(jobs: list[dict], profile: Profile, limit: int = DEFAULT_LIMIT, seen=None):
    """Return (picks, assessments): the best `limit` jobs and every decision.

    Picks are (job, assessment) pairs, highest score first. Ties go to the job
    with a known salary, then to the newest. `seen` holds hashes of jobs
    picked before (see seen_jobs.py). Those jobs are skipped before any other
    rule, so they can't be picks or near misses again.
    """
    seen = seen or {}
    assessments = [
        Assessment(job_id=job.get("id", ""), excluded=ALREADY_PICKED)
        if job_hash(job.get("id", "")) in seen
        else assess(job, profile)
        for job in jobs
    ]
    candidates = [(job, a) for job, a in zip(jobs, assessments) if a.excluded is None]
    candidates.sort(key=lambda pair: pair[0].get("posted_at") or "", reverse=True)
    candidates.sort(
        key=lambda pair: (pair[1].score, pair[1].salary_usd_per_year is not None), reverse=True
    )
    return candidates[:limit], assessments


def near_misses(jobs: list[dict], assessments: list[Assessment], limit: int = DEFAULT_NEAR_MISSES):
    """Jobs that matched skills or languages but no target title.

    These passed every other rule, so their titles are candidates to add to
    target_titles. Their score is skills plus languages only. Returns
    (job, assessment) pairs, highest score first.
    """
    misses = [
        (job, a) for job, a in zip(jobs, assessments)
        if a.excluded == "no target title" and a.score > 0
    ]
    misses.sort(key=lambda pair: pair[1].score, reverse=True)
    return misses[:limit]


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
        f"- {job.get('title')} at {job.get('company')} (score {a.score:g})",
        f"  Matched {'; '.join(parts)}",
        f"  Apply: {job.get('apply_url')}",
        f"  Source: {_credit(job, credits)}",
    ])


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
    return "\n".join([
        f"{rank}. {job.get('title')} at {job.get('company')} (score {a.score:g})",
        f"   Matched {'; '.join(parts)}",
        f"   Experience: {a.experience}",
        f"   Salary: {salary}",
        f"   Apply: {job.get('apply_url')}",
        f"   Source: {_credit(job, credits)}",
    ])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("jobs_file", type=Path, help="a job file written by the collector")
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE, help=f"profile file (default: {DEFAULT_PROFILE})")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help=f"how many picks to keep (default: {DEFAULT_LIMIT})")
    parser.add_argument("--near-misses", type=int, default=DEFAULT_NEAR_MISSES, help=f"how many near misses to show (default: {DEFAULT_NEAR_MISSES})")
    parser.add_argument("--out", type=Path, help="also save the picks to this JSON file")
    parser.add_argument("--seen", type=Path, help="memory of earlier picks: skip them, then add today's picks")
    parser.add_argument("--quiet", action="store_true", help="print counts only, never job details (for public logs)")
    parser.add_argument("--today", type=date.fromisoformat, default=datetime.now(timezone.utc).date(), help="date to record picks under, YYYY-MM-DD (default: today in UTC)")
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
    misses = near_misses(jobs, assessments, args.near_misses)
    reasons = Counter(a.excluded for a in assessments if a.excluded)
    counts = {
        "jobs": len(jobs),
        "picks": len(picks),
        "near_misses": len(misses),
        "already_picked": reasons.get(ALREADY_PICKED, 0),
    }
    if args.seen:
        counts["newly_remembered"] = remember(seen, [job["id"] for job, _ in picks], args.today)
        counts["remembered"] = len(seen)
        save_seen(args.seen, seen)

    print(f"Read {len(jobs)} jobs. Excluded {sum(reasons.values())}:")
    for reason, count in reasons.most_common():
        print(f"  {count:>4}  {reason}")
    if args.seen:
        print(f"Memory: {counts['remembered']} picked jobs remembered, {counts['newly_remembered']} new today.")
    if args.quiet:
        print(f"Picks: {len(picks)}. Near misses: {len(misses)}.")
    else:
        print(f"\nTop {len(picks)}:\n")
        for rank, (job, a) in enumerate(picks, start=1):
            print(describe_pick(rank, job, a, credits) + "\n")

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
                    "counts": counts,
                    "excluded": dict(reasons),
                    "picks": [{"job": job, "assessment": asdict(a)} for job, a in picks],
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
