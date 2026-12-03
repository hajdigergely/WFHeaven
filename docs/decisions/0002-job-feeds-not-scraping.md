# 0002 Use job feeds, not scraping

- **Status:** Accepted
- **Date:** 2026-12-03

## Context

WFHeaven needs a steady daily supply of remote job postings. There are two
ways to get them:

- **Feeds and APIs.** Some remote job boards publish their listings as an API
  or RSS feed for others to use.
- **Scraping.** Reading job pages directly from sites that don't offer a feed.

The largest job sites forbid scraping in their terms of service and actively
block it. Scrapers also break whenever a site changes its page layout.

## Decision

Collect jobs only from sources that publish a feed or API and whose terms allow
this use. Check each source's terms before adding it, and record the result in
the [job sources](../sources.md) page.

## Consequences

- WFHeaven won't include jobs from the largest general job sites.
- Sources are stable and legal to use, so the daily job breaks less often.
- Adding a source needs a terms check, which is noted in its pull request.
- If a source changes its terms, it's removed. The
  [knowledge base](../kb/source-returns-no-jobs.md) covers what to do when a
  source stops returning jobs.
