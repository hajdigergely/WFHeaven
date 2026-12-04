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
3. **Labels the location.** Combines the source's location field with the
   description. See [How locations are labelled](#how-locations-are-labelled).
4. **Filters.** Drops jobs that are older than `--days`, already expired, or not
   `worldwide` (unless you use `--include-restricted`).
5. **Removes duplicates.** Treats two postings with the same company and title
   as one job and keeps the newest.
6. **Saves** the jobs, newest first, with a summary and the source credits.

If one source fails, the collector still saves the jobs from the other and
marks the failed source as `"failed"` in the file. If every source fails, it
saves nothing and exits with an error.

## How locations are labelled

Every job gets four location fields
([ADR 0003](../decisions/0003-location-eligibility.md)):

| Field | What it holds |
| --- | --- |
| `location_scope` | `worldwide`, `restricted`, or `unclear` |
| `allowed_locations` | Countries and regions, such as `["EMEA", "APAC"]`, when the scope is `restricted` |
| `timezone_requirement` | The sentence that asks for certain working hours, or `null` |
| `location_evidence` | The exact sentence or source field the label is based on |

First, the source field gives a starting label:

- Himalayas: no country limits means `worldwide`. A list of countries means
  `restricted`.
- Jobicy: `Anywhere` means `worldwide`. Other places mean `restricted`. An
  empty field means `unclear`.
- Remote OK: a location that says nothing but `Worldwide`, `Anywhere`, or
  `Remote` means `worldwide`. A place means `restricted`. An empty field means
  `unclear`.

A timezone note in a source field is taken out first: `Worldwide (US
timezones)` is `worldwide`, with `US timezones` as the timezone requirement.

Then the description refines it, in this order:

1. A sentence that limits where you must live or work, such as `Candidates
   must reside in the United States`, `based in the EU`, `eligible to work in
   Germany`, or `US only`, makes the job `restricted` to the places it names.
   It wins over the source field.
2. Such a sentence naming a place that `collector/places.py` doesn't know makes
   the job `unclear`.
3. A source that names countries while the description says `work from
   anywhere` makes the job `unclear`, with both as evidence.
4. A source with no location and a `work from anywhere` sentence make the job
   `worldwide`.

The first sentence that asks for working hours in a timezone, such as `At
least 4 hours overlap with CET` or `UTC-5 to UTC+1`, becomes
`timezone_requirement`. It never changes the scope.

Known country and region names, with the countries each region covers, are in
`collector/places.py`. To teach the labeller a new place, add it there and add
a test.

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
      "timezone_requirement": null,
      "location_evidence": "Himalayas lists no location restrictions",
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

- Remote OK salaries are assumed to be in USD a year.
- Location rules only recognize the phrasings and places they know. Unusual
  wording can be labelled wrongly. Each wrong label found should become a test.
- Himalayas is asked only for worldwide jobs, so its jobs limited to a list of
  countries aren't collected, even if they cover every country you can work
  from.
- Jobicy calls the endpoint used here a legacy endpoint and recommends its newer
  unified API. Moving to it is planned.
- Duplicate detection only matches identical company and title wording.
