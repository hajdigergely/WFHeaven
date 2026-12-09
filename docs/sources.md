# Job sources

WFHeaven only collects jobs from boards that publish a feed or API and whose
terms allow WFHeaven's use (see [ADR 0002](decisions/0002-job-feeds-not-scraping.md)).
This page records which sources are used, what their terms require, and which
sources were considered and rejected.

Terms can change. Check them again when a source breaks or before WFHeaven
accepts other users. To take a source out, follow
[A job source returns no jobs](kb/source-returns-no-jobs.md).

## Sources in use

| Source | Feed | Location data | Terms checked |
| --- | --- | --- | --- |
| Himalayas | `https://himalayas.app/jobs/api/search` | `locationRestrictions` lists allowed countries; empty means worldwide. Read with a worldwide query and up to 10 `country` queries ([ADR 0008](decisions/0008-himalayas-country-query.md), [ADR 0013](decisions/0013-email-links-and-the-tester-run.md#the-daily-run)). | 2026-12-03, API docs 2026-12-05 |
| Jobicy | `https://jobicy.com/api/v2/remote-jobs` | `jobGeo`, free text; `Anywhere` means worldwide | 2026-12-03 |
| Remote OK | `https://remoteok.com/api` | `location`, free text; only `Worldwide`, `Anywhere`, or `Remote` means worldwide | 2026-12-04, general terms 2026-12-05 |

### Himalayas

[API documentation](https://himalayas.app/docs/remote-jobs-api) ·
[API terms](https://himalayas.app/terms#api)

**Why it's used:** it's the largest free remote-job feed, and each job has a
structured list of the countries where applicants must live. That's the data
WFHeaven's location rule needs ([ADR 0003](decisions/0003-location-eligibility.md)).

**What the terms require:**

- Show a visible credit and link to Himalayas next to its jobs.
- Send every "Apply" button to the API's `applicationLink`, not to the
  employer's own page.
- Don't pass Himalayas jobs on to other job boards, aggregators, Google Jobs,
  or LinkedIn Jobs, including through feeds or structured data.
- The same rules apply to personal and commercial use.

**How WFHeaven uses it:**

- Reads the search endpoint in one run a day, at 10:37 UTC
  ([ADR 0008](decisions/0008-himalayas-country-query.md)):
    - worldwide jobs (`worldwide=true`), up to 25 pages
    - for each country query, jobs restricted to countries that include it
      (`country=<name>`, `exclude_worldwide=true`), up to 25 pages. The
      daily run picks at least one country of every tester, up to 10
      queries, so a job open in all of a tester's countries is found
      ([ADR 0013](decisions/0013-email-links-and-the-tester-run.md#the-daily-run)).
      For the maintainer alone, that's Hungary, Japan, and Taiwan. Himalayas
      accepts one country per request.
- Asks Himalayas to leave out AI-training gigs (`ai_training=hide`) only
  when every tester's `ai_training` is `hide`. Himalayas' jobs have no field
  that marks these gigs, so WFHeaven tags them itself
  ([ADR 0009](decisions/0009-tag-ai-training-gigs.md)).
- Waits 1 second between pages, and stops a query at the first page with
  no job from the collection window. That's at most 275 requests a day,
  well within the key's limits. Search
  results are cached by Himalayas for about an hour.
- Sends a free API key, `HIMALAYAS_API_KEY`, in an `Authorization: Bearer`
  header. It allows 60 requests a minute and 10,000 a day. Without the key,
  the collector still works, on the allowance shared by every caller.
- Never publishes jobs in a public feed or as search-engine structured data.

### Jobicy

[API and terms](https://jobicy.com/jobs-rss-feed)

**Why it's used:** it's free, allows commercial use without a separate
agreement, and can be filtered by region and industry.

**What the terms require:**

- Credit Jobicy as the source with a clickable link.
- Keep "Apply" links pointing to the job's page on Jobicy.
- Don't present Jobicy jobs as WFHeaven's own postings.
- Mark closed or expired jobs as unavailable and remove them from active
  listings.

**How WFHeaven uses it:**

- Reads the feed once a day, at 10:37 UTC. The terms allow at most once an
  hour, never at minute 00.
- Reads the `jobGeo` field, then applies its own location label from the
  description too, because `jobGeo` is free text
  ([ADR 0003](decisions/0003-location-eligibility.md)).

### Remote OK

[API](https://remoteok.com/api). The terms are in the first element of the
API's response, a legal notice.

**Why it's used:** it's free, and adds jobs that the other two sources don't
have. It was first rejected because the feed is small and its location is free
text. It was added on 2026-12-04, because the first live run found that
Jobicy added no worldwide jobs, so a third source was worth more than a
cleaner location field.

**What the terms require:**

- Link back to the job's URL on Remote OK as a normal, followed link. Never
  mark it `nofollow`.
- Name Remote OK as the source.
- Use the name `Remote OK`, and never the Remote OK logo.

Checked against the four points in [Adding a source](#adding-a-source): the
terms ask for attribution and a link back. The API's legal notice sets no
rules on commercial use, storing data, or collecting email addresses.

**General terms, reviewed 2026-12-05:** the
[terms of service](https://www.remoteok.com/legal), updated 2026-10-26:

- confirm the link-back rule: a hyperlink to Remote OK on the page or screen
  where its data is used
- say Remote OK holds the copyright and the trademarks for its site
- don't address storing job listings or sending them by email, and disclaim
  that the listings are accurate
- are governed by Delaware law, and can change at any time

**Decision:** keep Remote OK for the invite-only demo. For a Remote OK job,
WFHeaven shows only factual fields: the title, the company, the salary, and
its own location label, with a `Remote OK` text credit and a followed link
to the job's page. It never copies job descriptions or the logo. Check the terms again before
going public.

**How WFHeaven uses it:**

- Reads the feed once a day, in one request. The feed holds only about 100
  recent jobs.
- Sends every "Apply" link to the job's page on Remote OK (`url`), not to the
  employer's `apply_url`. The email's links are plain links, without
  `nofollow`.
- Shows `Remote OK` as the source credit, as text with a link, never as a
  logo.
- Shows no text from the job's description, such as the sentence behind a
  location label, a timezone requirement, or the years of experience asked.
  The salary is a factual field, so it's shown. The email says to check the job's page
  instead. A location label quotes only Remote OK's own `location` field. The
  demo site never shows jobs.
- Skips the legal notice at the start of the feed.
- Labels a job `worldwide` only when its location says nothing but
  `Worldwide`, `Anywhere`, or `Remote`. A location that names a known country,
  region, or city is `restricted`. An empty one, or one that names a place
  WFHeaven doesn't know, is `unclear`. The description can change the label
  ([ADR 0003](decisions/0003-location-eligibility.md)).
- Reads salaries as USD a year. A salary of `0` means no salary.

## Considered and rejected

| Source | Reason |
| --- | --- |
| Remotive | The free API's terms forbid showing jobs to collect sign-ups or email addresses, which WFHeaven needs to do. Remotive offers a private, paid API that could be reconsidered later. |
| We Work Remotely | The API terms forbid saving or storing their data and building anything that competes with them. WFHeaven saves each day's jobs to a file while it ranks them, and a job-alert service competes with a job board's own alerts. |
| LinkedIn, Indeed | No suitable public feed, and their terms forbid scraping. |

## Adding a source

1. Check that the board publishes a feed or API.
2. Read its terms and check four things: commercial use, storing data,
   collecting email addresses, and attribution.
3. Add the source to this page with the date you checked, in the same pull
   request that adds it to the code.
