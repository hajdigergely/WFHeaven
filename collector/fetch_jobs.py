"""Fetch today's remote jobs from WFHeaven's job sources.

Reads the public Himalayas, Jobicy, and Remote OK feeds, turns every posting
into the same shape, keeps the jobs that can be done from anywhere, removes duplicates, and
saves the result as a JSON file.

Run it from the repository root:

    python collector/fetch_jobs.py

See docs/developer/run-the-collector.md for all options.
Uses only Python's standard library, so there is nothing to install.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ai_training import is_ai_training
from location_label import label_location, split_source_timezone

USER_AGENT = "WFHeaven/0.1 (+https://github.com/hajdigergely/WFHeaven)"
TIMEOUT_SECONDS = 30

HIMALAYAS_SEARCH_URL = "https://himalayas.app/jobs/api/search"
JOBICY_URL = "https://jobicy.com/api/v2/remote-jobs"
REMOTEOK_URL = "https://remoteok.com/api"

# Shown next to every job, as each source's terms require (docs/sources.md).
CREDITS = {
    "himalayas": {"name": "Himalayas", "url": "https://himalayas.app"},
    "jobicy": {"name": "Jobicy", "url": "https://jobicy.com"},
    # Remote OK terms: use the name "Remote OK", never its logo.
    "remoteok": {"name": "Remote OK", "url": "https://remoteok.com"},
}

WORLDWIDE = "worldwide"
RESTRICTED = "restricted"
UNCLEAR = "unclear"


@dataclass
class Job:
    """One job posting, in the same shape whichever source it came from."""

    id: str
    source: str
    title: str
    company: str
    apply_url: str  # The link every "Apply" button must use (source terms).
    posted_at: str  # ISO 8601, UTC.
    expires_at: str | None
    location_scope: str  # WORLDWIDE, RESTRICTED or UNCLEAR, after labelling.
    allowed_locations: list[str] = field(default_factory=list)  # Countries and regions.
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    categories: list[str] = field(default_factory=list)
    description: str = ""
    timezone_requirement: str | None = None
    is_ai_training: bool = False  # An AI-training gig (ADR 0009).  # The sentence that asks for certain hours.
    location_evidence: str = ""  # The text the location label is based on.
    unclear_reason: str | None = None  # Which rule made the job `unclear` (UNCLEAR_REASONS).
    # Names in the source's list of places that WFHeaven doesn't know, on a
    # `restricted` job. The ranker treats the job as open only to profiles
    # whose every country the list names (ADR 0003).
    unknown_source_places: int = 0


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def himalayas_headers() -> dict:
    """The free Himalayas API key, if the run has one: 10,000 requests a day
    instead of the allowance shared by every caller (docs/sources.md). It's
    sent as a header, never in the address, so it stays out of logs."""
    key = os.environ.get("HIMALAYAS_API_KEY", "")
    return {"Authorization": f"Bearer {key}"} if key else {}


def get_json(url: str, params: dict | None = None, retries: int = 1, headers: dict | None = None) -> dict | list:
    """Download a URL and return its JSON. Retries once on a network error."""
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return json.load(response)
        except (urllib.error.URLError, TimeoutError) as error:
            if isinstance(error, urllib.error.HTTPError):
                error.close()  # It holds the open response; close it before retrying.
            if attempt == retries:
                raise
            time.sleep(5)
    raise RuntimeError("unreachable")


def html_to_text(raw: str | None) -> str:
    """Turn an HTML job description into plain text."""
    if not raw:
        return ""
    text = re.sub(r"<(br|/p|/li|/h\d)\s*/?>", "\n", raw, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def to_iso(value: int | float | str | None) -> str | None:
    """Convert a Unix timestamp or an ISO date string to ISO 8601 in UTC."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        moment = datetime.fromtimestamp(value, tz=timezone.utc)
    else:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def apply_label(job: Job, source_evidence: str, source_timezone: str | None = None,
                source_is_list: bool = False) -> Job:
    """Refine the source's location label with the description (ADR 0003),
    and tag AI-training gigs (ADR 0009). source_is_list: the source's
    location field is a structured list of places, one per entry."""
    job.is_ai_training = is_ai_training(job.company, job.title)
    label = label_location(job.location_scope, job.allowed_locations, source_evidence,
                           job.description, source_timezone, job.title, source_is_list)
    job.location_scope = label.scope
    job.allowed_locations = label.allowed
    job.timezone_requirement = label.timezone
    job.location_evidence = label.evidence
    job.unclear_reason = label.reason
    job.unknown_source_places = label.unknown_source_places
    return job


def is_recent(job: Job, since: datetime) -> bool:
    return datetime.fromisoformat(job.posted_at) >= since


def is_expired(job: Job, now: datetime) -> bool:
    return job.expires_at is not None and datetime.fromisoformat(job.expires_at) < now


# ---------------------------------------------------------------------------
# Himalayas
# ---------------------------------------------------------------------------


def himalayas_to_job(raw: dict) -> Job:
    restrictions = raw.get("locationRestrictions") or []
    allowed = [
        place.get("name", "") if isinstance(place, dict) else str(place)
        for place in restrictions
    ]
    job = Job(
        id=f"himalayas:{raw['guid']}",
        source="himalayas",
        title=raw["title"].strip(),
        company=raw["companyName"].strip(),
        apply_url=raw["applicationLink"],
        posted_at=to_iso(raw["pubDate"]),
        expires_at=to_iso(raw.get("expiryDate")),
        # Himalayas: an empty list means the job is open worldwide.
        location_scope=RESTRICTED if allowed else WORLDWIDE,
        allowed_locations=allowed,
        salary_min=raw.get("minSalary"),
        salary_max=raw.get("maxSalary"),
        salary_currency=raw.get("currency"),
        salary_period=raw.get("salaryPeriod"),
        categories=raw.get("parentCategories") or [],
        description=html_to_text(raw.get("description")),
    )
    evidence = (f"Himalayas location restrictions: {', '.join(allowed)}" if allowed
                else "Himalayas lists no location restrictions")
    # locationRestrictions is a list of places from Himalayas' own country picker.
    return apply_label(job, evidence, source_is_list=True)


class HimalayasJobs(list):
    """The jobs of one Himalayas query. cut_off is True if the query
    reached the page limit while its jobs were still recent, so older
    jobs in the time window weren't read."""

    cut_off = False


def fetch_himalayas(since: datetime, max_pages: int, country: str | None = None,
                    hide_ai_training: bool = False) -> HimalayasJobs:
    """Read the newest jobs, page by page, until they get too old.

    Without a country, reads worldwide jobs. With a country, reads only jobs
    restricted to a list of countries that includes it, without the worldwide
    ones, which the first query already has (ADR 0008). With
    hide_ai_training, Himalayas leaves out AI-training gigs (ADR 0009).
    """
    if country:
        params = {"country": country, "exclude_worldwide": "true", "sort": "recent"}
    else:
        params = {"worldwide": "true", "sort": "recent"}
    if hide_ai_training:
        params["ai_training"] = "hide"
    jobs = HimalayasJobs()
    for page in range(1, max_pages + 1):
        data = get_json(HIMALAYAS_SEARCH_URL, {**params, "page": page}, headers=himalayas_headers())
        page_jobs = [himalayas_to_job(raw) for raw in data.get("jobs", [])]
        jobs.extend(page_jobs)
        if not page_jobs or not any(is_recent(job, since) for job in page_jobs):
            break
        if page < max_pages:
            time.sleep(1)  # Be gentle with the free API.
    else:
        jobs.cut_off = True
    return jobs


# ---------------------------------------------------------------------------
# Jobicy
# ---------------------------------------------------------------------------


def jobicy_scope(job_geo: str | None) -> tuple[str, list[str]]:
    """Read Jobicy's free-text jobGeo field, such as "Anywhere" or "Canada, USA"."""
    if not job_geo or not job_geo.strip():
        return UNCLEAR, []
    places = [place.strip() for place in job_geo.split(",") if place.strip()]
    # Worldwide only if every part says so: "Anywhere, except US" isn't.
    if all(place.lower() in {"anywhere", "worldwide"} for place in places):
        return WORLDWIDE, []
    return RESTRICTED, places


def jobicy_to_job(raw: dict) -> Job:
    geo, timezone_note = split_source_timezone(raw.get("jobGeo"))
    scope, allowed = jobicy_scope(geo)
    job = Job(
        id=f"jobicy:{raw['id']}",
        source="jobicy",
        title=html.unescape(raw["jobTitle"]).strip(),
        company=html.unescape(raw["companyName"]).strip(),
        apply_url=raw["url"],  # Jobicy terms: apply links go to the Jobicy page.
        posted_at=to_iso(raw["pubDate"]),
        expires_at=to_iso(raw.get("expiryDate")),
        location_scope=scope,
        allowed_locations=allowed,
        salary_min=raw.get("salaryMin"),
        salary_max=raw.get("salaryMax"),
        salary_currency=raw.get("salaryCurrency"),
        salary_period=raw.get("salaryPeriod"),
        categories=raw.get("jobIndustry") or [],
        description=html_to_text(raw.get("jobDescription")),
    )
    evidence = f'Jobicy location field: "{raw.get("jobGeo") or ""}"'
    return apply_label(job, evidence, timezone_note)


def fetch_jobicy(count: int) -> list[Job]:
    data = get_json(JOBICY_URL, {"count": count})
    return [jobicy_to_job(raw) for raw in data.get("jobs", [])]


# ---------------------------------------------------------------------------
# Remote OK
# ---------------------------------------------------------------------------

# Words that only say "remote" or "anywhere". A location made of nothing else
# is worldwide. Any other word, such as a country, a region, or "only", makes
# it restricted. ADR 0003 plans a stronger check.
REMOTEOK_WORLDWIDE_WORDS = {"remote", "worldwide", "anywhere", "in", "the", "world", "work", "from"}


def remoteok_scope(location: str | None) -> tuple[str, list[str]]:
    """Read Remote OK's free-text location, such as "Worldwide" or "US Only"."""
    if not location or not location.strip():
        return UNCLEAR, []
    words = re.findall(r"[a-z0-9]+", location.lower())
    if words and set(words) <= REMOTEOK_WORLDWIDE_WORDS and set(words) & {"remote", "worldwide", "anywhere"}:
        return WORLDWIDE, []
    places = [place.strip() for place in re.split(r"[,;/|]", location) if place.strip()]
    return RESTRICTED, places


def is_remoteok_job(item: object) -> bool:
    """The feed starts with a legal notice. Only objects with an ID and a position are jobs."""
    return isinstance(item, dict) and bool(item.get("id")) and bool(item.get("position"))


def remoteok_to_job(raw: dict) -> Job:
    location, timezone_note = split_source_timezone(raw.get("location"))
    scope, allowed = remoteok_scope(location)
    salary_min = raw.get("salary_min") or None  # The feed uses 0 for "no salary".
    salary_max = raw.get("salary_max") or None
    has_salary = salary_min is not None or salary_max is not None
    job = Job(
        id=f"remoteok:{raw['id']}",
        source="remoteok",
        title=html.unescape(raw["position"]).strip(),
        company=html.unescape(raw.get("company") or "").strip(),
        # Remote OK terms: link to the job's page on Remote OK, not to apply_url.
        apply_url=raw["url"],
        posted_at=to_iso(raw.get("epoch") or raw.get("date")),
        expires_at=None,
        location_scope=scope,
        allowed_locations=allowed,
        salary_min=salary_min,
        salary_max=salary_max,
        salary_currency="USD" if has_salary else None,  # Remote OK salaries are USD a year.
        salary_period="annual" if has_salary else None,
        categories=raw.get("tags") or [],
        description=html_to_text(raw.get("description")),
    )
    evidence = f'Remote OK location field: "{raw.get("location") or ""}"'
    return apply_label(job, evidence, timezone_note)


def fetch_remoteok() -> list[Job]:
    """Read the whole Remote OK feed in one request. Read it at most once a day."""
    data = get_json(REMOTEOK_URL)
    return [remoteok_to_job(item) for item in data if is_remoteok_job(item)]


# ---------------------------------------------------------------------------
# Combining sources
# ---------------------------------------------------------------------------


def dedupe_key(job: Job) -> tuple[str, str]:
    """Two postings are the same job if company and title match, ignoring case."""

    def simplify(text: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()

    return simplify(job.company), simplify(job.title)


def select_jobs(
    jobs: list[Job], since: datetime, now: datetime, include_restricted: bool
) -> list[Job]:
    """Keep recent, open jobs; drop duplicates; newest first."""
    kept: dict[tuple[str, str], Job] = {}
    for job in sorted(jobs, key=lambda j: j.posted_at, reverse=True):
        if not is_recent(job, since) or is_expired(job, now):
            continue
        if job.location_scope != WORLDWIDE and not include_restricted:
            continue
        kept.setdefault(dedupe_key(job), job)  # The newest copy wins.
    return list(kept.values())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=2, help="how many days back to look (default: 2)")
    parser.add_argument("--out", type=Path, default=Path("data"), help="folder for the output file (default: data)")
    parser.add_argument("--himalayas-pages", type=int, default=25,
                        help="most Himalayas pages to read per query, 20 jobs each (default: 25)")
    parser.add_argument("--jobicy-count", type=int, default=100, help="newest Jobicy jobs to read (default: 100)")
    parser.add_argument("--include-restricted", action="store_true", help="also keep jobs limited to some countries")
    parser.add_argument("--himalayas-country", action="append", default=[],
                        help="also read Himalayas jobs restricted to countries including this one; repeat for more (ADR 0008)")
    parser.add_argument("--himalayas-hide-ai-training", action="store_true", help="ask Himalayas to leave out AI-training gigs (ADR 0009)")
    args = parser.parse_args(argv)

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=args.days)

    fetched: list[Job] = []
    source_counts: dict[str, int | str] = {}
    cut_off: list[str] = []  # Himalayas queries that reached the page limit.
    fetchers = {
        "himalayas": lambda: fetch_himalayas(since, args.himalayas_pages,
                                             hide_ai_training=args.himalayas_hide_ai_training),
        "jobicy": lambda: fetch_jobicy(args.jobicy_count),
        "remoteok": lambda: fetch_remoteok(),
    }
    for country in dict.fromkeys(args.himalayas_country):
        # Counted separately, so the summary shows what each country query adds.
        # Its jobs are still Himalayas jobs, with the Himalayas credit.
        fetchers[f"himalayas:{country}"] = lambda country=country: fetch_himalayas(
            since, args.himalayas_pages, country, args.himalayas_hide_ai_training)
    # The daily run's log is public, and the countries come from testers'
    # profiles, so the output numbers the country queries instead of naming them.
    labels = {name: f"himalayas country query {n}" for n, name in enumerate(
        (name for name in fetchers if ":" in name), start=1)}
    for name, fetch in fetchers.items():
        label = labels.get(name, name)
        try:
            jobs = fetch()
        except Exception as error:  # One broken source must not stop the other.
            print(f"[{label}] failed: {error}", file=sys.stderr)
            source_counts[name] = "failed"
            continue
        # Counts only: how this source's postings were labelled (ADR 0003).
        scopes = Counter(job.location_scope for job in jobs)
        labelled = ", ".join(f"{scope} {scopes[scope]}" for scope in (WORLDWIDE, RESTRICTED, UNCLEAR))
        print(f"[{label}] fetched {len(jobs)} postings ({labelled})")
        # Which rule made each unclear posting unclear: rule names and numbers only.
        reasons = Counter(job.unclear_reason for job in jobs if job.location_scope == UNCLEAR)
        if reasons:
            print(f"[{label}] unclear because: " + ", ".join(f"{why} {n}" for why, n in reasons.most_common()))
        # Jobs labelled from the known places of a list that also names unknown ones.
        listed = [job for job in jobs if job.unknown_source_places]
        if listed:
            print(f"[{label}] restricted, with unknown names in the source's list: {len(listed)} jobs, "
                  f"{sum(job.unknown_source_places for job in listed)} names")
        if getattr(jobs, "cut_off", False):
            cut_off.append(name)
            print(f"[{label}] reached the page limit ({args.himalayas_pages} pages) while jobs were still "
                  "recent: older jobs weren't read")
        source_counts[name] = len(jobs)
        fetched.extend(jobs)

    if all(count == "failed" for name, count in source_counts.items() if ":" not in name):
        print("Every source failed. Nothing was saved.", file=sys.stderr)
        return 1

    selected = select_jobs(fetched, since, now, args.include_restricted)

    args.out.mkdir(parents=True, exist_ok=True)
    out_file = args.out / f"jobs-{now:%Y-%m-%d}.json"
    out_file.write_text(
        json.dumps(
            {
                "fetched_at": now.isoformat(timespec="seconds"),
                "since": since.isoformat(timespec="seconds"),
                "include_restricted": args.include_restricted,
                "sources": source_counts,
                "cut_off": cut_off,
                "credits": CREDITS,
                "job_count": len(selected),
                "jobs": [asdict(job) for job in selected],
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"Saved {len(selected)} jobs to {out_file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
