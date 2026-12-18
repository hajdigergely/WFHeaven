---
title: "Job feed API returns no jobs: causes and fixes"
description: "A job source (Remote OK, Jobicy or Himalayas) returns zero jobs in the daily collection? How to check the feed, find the cause and fix it."
---

# A job source returns no jobs

- **State:** Not validated
- **Last updated:** 2026-12-04

## Issue

The [daily collection](../developer/daily-collection.md) run fails at the
**Summarize and check sources** step. The run summary shows `0` or `failed`
for one source, and says:

```text
Problem with: Jobicy. See the knowledge base article A job source returns no jobs.
```

The other sources returned jobs, and the daily email was still sent with
their picks.

If every source failed, the **Collect jobs** step fails instead, with
`Every source failed. Nothing was saved.`, and no email is sent.

## Environment

- Daily collection workflow, `.github/workflows/collect.yml`
- `collector/fetch_jobs.py`
- One of the [job sources](../sources.md): Himalayas, Jobicy, or Remote OK

## Resolution

Don't start another `daily` run to test a fix. Each run reads every source,
and Himalayas and Remote OK allow one read a day.

1. Open the failed run and click the **Collect jobs** step. Find the line for
   the source:
    - `[jobicy] failed: HTTP Error 403: Forbidden` or another error: the
      source refused or broke. Go to step 2.
    - `[jobicy] fetched 0 postings`: the source answered with no jobs. Go to
      step 3.
2. If it failed, check the error:
    - `403` or `401`: the source may now need an API key, or blocks the
      collector's `User-Agent`. Read the source's API page, linked from
      [Job sources](../sources.md).
    - `429`: the source was read too often. Check that the schedule in
      `collect.yml` still follows the read limits in
      [Job sources](../sources.md), and that nobody started extra runs that
      day.
    - `500`, `503`, a timeout, or `URLError`: the source is down. Wait for the
      next scheduled run. If it fails for three days in a row, go to step 4.
    - `JSONDecodeError` or `KeyError`: the feed's format changed. Go to
      step 3.
3. Open the source's feed once in a browser and compare it with what the
   collector expects. A browser visit counts as a read, so do this once.

    | Source | Feed | The collector expects |
    | --- | --- | --- |
    | Himalayas | `https://himalayas.app/jobs/api/search?worldwide=true&sort=recent`, and for the country row `https://himalayas.app/jobs/api/search?country=Taiwan&exclude_worldwide=true&sort=recent` | A `jobs` list. Each job has `guid`, `title`, `companyName`, `applicationLink`, `pubDate`, and `locationRestrictions`. |
    | Jobicy | `https://jobicy.com/api/v2/remote-jobs?count=100` | A `jobs` list. Each job has `id`, `jobTitle`, `companyName`, `url`, `pubDate`, and `jobGeo`. |
    | Remote OK | `https://remoteok.com/api` | A list whose first item is a legal notice. Each later item has `id`, `position`, `company`, `url`, `epoch` or `date`, and `location`. |

    - If the fields have new names, update the matching `*_to_job` function in
      `collector/fetch_jobs.py`, and update the sample postings in
      `tests/test_fetch_jobs.py` to the new shape, in a `feature/` pull
      request.
    - If the feed is empty, the source may be having a problem. Check its
      announcements and wait for the next scheduled run.
4. Check whether the source stopped its feed or changed its terms: read its
   API page and terms, linked from [Job sources](../sources.md). If its terms
   no longer allow WFHeaven's use
   ([ADR 0002](../decisions/0002-job-feeds-not-scraping.md)), take the source
   out:
    1. Remove it from `fetchers` in `main()` in `collector/fetch_jobs.py`,
       and from `CREDITS`.
    2. Move it to **Considered and rejected** in [Job sources](../sources.md),
       with the reason and the date.
    3. Add a line to the [changelog](../changelog.md), and update every page
       that names the sources.
5. After the fix is merged, check the next scheduled run's summary. The
   source should show more than `0` postings.

## Cause

Usually one of: the source changed its feed format, the source is down, or the
source changed its access rules or terms. The collector catches the error,
so the other sources still work, and the run summary fails the run so GitHub
emails the maintainer.
