# A job source returns no jobs

- **State:** Not validated
- **Last updated:** 2026-12-03

## Issue

The [daily collection](../developer/daily-collection.md) run fails, and its
summary shows `0` or `failed` for one source, while other sources return jobs
as usual.

## Environment

- Daily collection job
- Any single job source

## Resolution

1. Open the source's feed URL in a browser.
2. If the page shows jobs, the feed format may have changed. Compare one
   posting with the fields the collector expects and open an issue with the
   difference.
3. If the page shows an error or is empty, check the source's status page or
   announcements.
4. If the source has stopped its feed or changed its terms, remove it from the
   source list and add a note to the changelog (see
   [ADR 0002](../decisions/0002-job-feeds-not-scraping.md)).
5. If the feed works in the browser but not in the job, check whether the
   source now needs an API key or limits how often it can be read.

## Cause

Usually one of: the source changed its feed format, the source is down, or the
source changed its access rules.
