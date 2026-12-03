# Job sources

WFHeaven only collects jobs from boards that publish a feed or API and whose
terms allow WFHeaven's use (see [ADR 0002](decisions/0002-job-feeds-not-scraping.md)).
This page records which sources are used, what their terms require, and which
sources were considered and rejected.

!!! warning "Terms change"
    Each source's terms were checked on the date shown. Check them again before
    each milestone and before WFHeaven accepts real users. If a source changes
    its terms, follow the [knowledge base article](kb/source-returns-no-jobs.md)
    on removing a source.

## Sources in use

| Source | Feed | Location data | Terms checked |
| --- | --- | --- | --- |
| Himalayas | `https://himalayas.app/jobs/api` | `locationRestrictions` lists allowed countries; empty means worldwide | 2026-12-03 |
| Jobicy | `https://jobicy.com/api/v2/remote-jobs` | `jobGeo`; "Anywhere" means worldwide | 2026-12-03 |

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

- Reads the feed once a day. Himalayas refreshes its data every 24 hours.
- Works without an API key at first. If the shared limit becomes a problem, a
  free key allows 60 requests a minute.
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

- Reads the feed a few times a day at most, never more than once an hour, and
  at a fixed minute that isn't on the hour.
- Checks the `jobGeo` field, but still applies its own location label, because
  `jobGeo` is free text.

## Considered and rejected

| Source | Reason |
| --- | --- |
| Remotive | The free API's terms forbid showing jobs to collect sign-ups or email addresses, which WFHeaven needs to do. Remotive offers a private, paid API that could be reconsidered later. |
| We Work Remotely | The API terms forbid saving or storing their data and building anything that competes with them. WFHeaven stores jobs so it never sends one twice. |
| Remote OK | Allowed, but the feed returns only about 100 recent jobs and the location is free text. Kept as a possible third source. |
| LinkedIn, Indeed | No suitable public feed, and their terms forbid scraping. |

## Adding a source

1. Check that the board publishes a feed or API.
2. Read its terms and check four things: commercial use, storing data,
   collecting email addresses, and attribution.
3. Add the source to this page with the date you checked, in the same pull
   request that adds it to the code.
