# Run the collector

The collector fetches new remote jobs from WFHeaven's
[job sources](../sources.md), keeps the ones that can be done from anywhere,
and saves them to a JSON file. The [ranker](rank-jobs.md) picks the best of them
for a profile. A later step emails them.

## Before you start

You need Python 3.10 or later. The collector uses only Python's standard
library, so there's nothing else to install.

To check your Python version, run:

```bash
python3 --version
```

## Run it

From the root of the repository, run:

```bash
python3 collector/fetch_jobs.py
```

The collector prints what it fetched from each source and where it saved the
result:

```text
[himalayas] fetched 60 postings
[jobicy] fetched 100 postings
[remoteok] fetched 98 postings
Saved 47 jobs to data/jobs-2026-12-03.json
```

The `data/` folder isn't saved to Git. Each run writes a new file named after
the day, and running it again on the same day replaces that day's file.

## Options

| Option | Default | What it does |
| --- | --- | --- |
| `--days` | `2` | How many days back to look for new postings |
| `--out` | `data` | Folder to save the file in |
| `--himalayas-pages` | `10` | Most Himalayas pages to read, at 20 jobs a page |
| `--jobicy-count` | `100` | How many of the newest Jobicy jobs to read |
| `--include-restricted` | off | Also keep jobs limited to some countries |

For example, to look back a week and keep every job:

```bash
python3 collector/fetch_jobs.py --days 7 --include-restricted
```

## What it does

1. **Fetches.** Reads the newest worldwide jobs from Himalayas, page by page,
   until the postings are older than `--days`. Reads the newest Jobicy jobs in
   one request, and the whole Remote OK feed in one request. Remote OK's feed
   starts with a legal notice, which is skipped.
2. **Normalizes.** Turns each posting into the same shape, whatever its source.
   Descriptions become plain text and dates become UTC.
3. **Labels the location.** Sets `location_scope` to one of:
    - `worldwide`: Himalayas lists no country limits, Jobicy's location is
      `Anywhere`, or Remote OK's location says nothing but `Worldwide`,
      `Anywhere`, or `Remote`.
    - `restricted`: the job is limited to the countries in `allowed_locations`.
    - `unclear`: the source gave no location.
4. **Filters.** Drops jobs that are older than `--days`, already expired, or not
   `worldwide` (unless you use `--include-restricted`).
5. **Removes duplicates.** Treats two postings with the same company and title
   as one job and keeps the newest.
6. **Saves** the jobs, newest first, with a summary and the source credits.

If one source fails, the collector still saves the jobs from the other and
marks the failed source as `"failed"` in the file. If every source fails, it
saves nothing and exits with an error.

## The output file

```json
{
  "fetched_at": "2026-12-03T19:30:00+00:00",
  "since": "2026-12-01T19:30:00+00:00",
  "include_restricted": false,
  "sources": {"himalayas": 60, "jobicy": 100, "remoteok": 98},
  "credits": {
    "himalayas": {"name": "Himalayas", "url": "https://himalayas.app"},
    "jobicy": {"name": "Jobicy", "url": "https://jobicy.com"},
    "remoteok": {"name": "Remote OK", "url": "https://remoteok.com"}
  },
  "job_count": 47,
  "jobs": [
    {
      "id": "himalayas:https://himalayas.app/companies/example/jobs/kb-specialist",
      "source": "himalayas",
      "title": "Knowledge Base Specialist",
      "company": "Example Co",
      "apply_url": "https://himalayas.app/companies/example/jobs/kb-specialist",
      "posted_at": "2026-12-02T12:00:00+00:00",
      "expires_at": "2027-01-02T12:00:00+00:00",
      "location_scope": "worldwide",
      "allowed_locations": [],
      "salary_min": 40000,
      "salary_max": 55000,
      "salary_currency": "USD",
      "salary_period": "annual",
      "categories": ["Customer Support"],
      "description": "Own our help center..."
    }
  ]
}
```

Always use `apply_url` for "Apply" buttons and show the matching entry from
`credits` next to each job. Every source's terms require this. For Remote OK,
`apply_url` is the job's page on Remote OK, and the link must not be marked
`nofollow`.

## Run the tests

The tests use sample postings shaped like real API responses, so they run
without internet access:

```bash
python3 -m unittest discover tests
```

The tests also run automatically on every pull request.

## Known limits

- Remote OK's `location` field is free text too. Anything other than
  `Worldwide`, `Anywhere`, or `Remote` is marked `restricted`, even wording
  like `Worldwide (US timezones)`. Remote OK salaries are assumed to be in
  USD a year.
- Jobicy's `jobGeo` field is free text. A job that says "Europe" or "EMEA" is
  marked `restricted`, which is correct, but unusual wording may be labelled
  wrongly. [ADR 0003](../decisions/0003-location-eligibility.md) plans a
  stronger check.
- Jobicy calls the endpoint used here a legacy endpoint and recommends its newer
  unified API. Moving to it is planned.
- Duplicate detection only matches identical company and title wording.
