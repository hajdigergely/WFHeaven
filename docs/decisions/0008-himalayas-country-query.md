# 0008 Read restricted Himalayas jobs with one country query

- **Status:** Proposed
- **Date:** 2026-12-05

## Context

The collector asks Himalayas only for worldwide jobs (`worldwide=true`). A job
open to, say, Europe and Asia-Pacific never reaches the ranker, even when it
covers every country in the profile's `can_work_from` list: Hungary, Japan,
and Taiwan ([ADR 0003](0003-location-eligibility.md)).

What the [Himalayas API documentation](https://himalayas.app/docs/remote-jobs-api)
says, read on 2026-12-05:

- The search endpoint, `https://himalayas.app/jobs/api/search`, has a
  `country` filter. It takes one country per request: the documentation says
  `country=BR,AR` returns `400`.
- With a country filter, worldwide jobs are included unless
  `exclude_worldwide=true` is set.
- There's no region filter. A job's `locationRestrictions` is a list of full
  country names, so a job open to Asia-Pacific lists each country by name. An
  empty list means worldwide.
- Without an API key, every caller shares one public request allowance, with
  no number given. A free key allows 60 requests a minute and 10,000 a day.
- Search results are cached for about an hour. The terms ask API users to
  cache job data where they can and to stay within their request limits. They
  set no fixed number of reads a day. WFHeaven's own rule is to read Himalayas in one
  run a day ([Job sources](../sources.md)).
- The page size of the search endpoint isn't documented. The collector reads
  pages until one is empty, too old, or the page limit is reached.

The key fact: a job open in all three countries must list Taiwan, and also
Hungary and Japan. A query for any one of them finds every job that could
pass. The location labeller and the ranker already check the rest of the list.

## Options considered

Requests are counted per daily run. The worldwide query that exists today
reads up to 10 pages; the first live run read 6.

| Option | Extra requests a day | Finds EMEA+APAC-type jobs | Terms |
| --- | --- | --- | --- |
| A. Keep the worldwide query only | 0 | No | Within the terms |
| B. One query per `can_work_from` country, keep the jobs that appear in all three | 3 queries, each up to 10 pages: about 3 to 30 | Yes | Within the terms, but triple the requests of option C for the same jobs |
| C. One query for one `can_work_from` country, with `exclude_worldwide=true`, and check the rest locally | 1 query, up to 10 pages: about 1 to 10 | Yes, the same jobs as option B | Within the terms: one more query in the same daily run |
| D. A query without `worldwide` or `country`, filtered locally | 1 query, but it returns every Himalayas job, most limited to the US. A two-day window needs far more than 10 pages. | Only if every page is read | Many requests on the shared allowance, against the terms' request to stay within request limits |

## Decision

Option C. The daily run adds one country query, for Taiwan, with
`exclude_worldwide=true`, so the worldwide jobs the first query already has
aren't read twice. It uses the same page limit (`--himalayas-pages`, 10) and
stops at the first page whose jobs are all older than the collection window.

- **Why Taiwan:** any of the three countries finds the same jobs, so the
  choice only changes how many pages are read. Taiwan is the smallest job
  market of the three, so it should need the fewest.
- **Where:** the collector gets a `--himalayas-country` option. The daily
  workflow passes `--himalayas-country Taiwan`. A test checks that the
  country is in the profile's `can_work_from` list, so the two can't drift
  apart.
- **The rest stays the same:** the jobs go through the same location labels
  and the same ranker. A job whose `locationRestrictions` lists Taiwan but
  not Hungary or Japan is labelled `restricted` and excluded as
  `location not open to you`.
- **Counted separately:** the run summary shows the country query as its own
  row, `Himalayas (restricted, incl. Taiwan)`. A day with no such jobs isn't
  a fault, so only a failed query fails the run. Its jobs keep the Himalayas
  credit and `applicationLink`.

## Consequences

- At most 10 more requests a day, in the same daily run, with a 1-second
  pause between pages. Still one run a day, and still no API key.
- Jobs open in all three countries can reach the ranker for the first time.
  On the first live run, all 74 kept jobs were worldwide.
- The documentation doesn't say in words that `country=Taiwan` matches every
  job whose `locationRestrictions` lists Taiwan. The first runs show it:
  the summary's new row should show postings, and the `restricted` count
  under **Location labels** should grow.
- If the profile's countries change, the workflow's country must be one of
  the new ones. The test fails until it is.
- For many users in Milestone 2, one query per country that appears in some
  profile would be needed, which grows with the number of countries, not
  users.
- If the shared allowance becomes a problem (`429` answers), a free API key
  allows 10,000 requests a day.

## Open questions

- Himalayas has an `ai_training=hide` filter. Could it replace some of the
  `exclude_companies` entries that remove AI-training gigs today?
