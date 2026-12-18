---
title: "Architecture decision records: 15 real examples"
description: "15 architecture decision records (ADRs) from WFHeaven, a small docs-as-code project: job feeds, email, hosting, privacy and AI, each with options and consequences."
---

# Decisions

Architecture decision records (ADRs) explain why WFHeaven is built the way
it is. Each record covers one decision, the options considered, and the
consequences.

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](0002-job-feeds-not-scraping.md) | Use job feeds, not scraping | Accepted |
| [0003](0003-location-eligibility.md) | Label where a job can be done | Accepted |
| [0004](0004-daily-collection-without-storage.md) | Collect daily without keeping the job file | Accepted |
| [0005](0005-rank-before-location-labelling.md) | Rank with rules before labelling locations | Accepted |
| [0006](0006-remember-picks-in-actions-cache.md) | Remember picked jobs as hashes in the Actions cache | Superseded by 0012 and 0013 |
| [0007](0007-send-email-with-resend.md) | Send the daily email with Resend | Accepted |
| [0008](0008-himalayas-country-query.md) | Read restricted Himalayas jobs with one country query | Accepted |
| [0009](0009-tag-ai-training-gigs.md) | Tag AI-training gigs and let the profile decide | Accepted |
| [0010](0010-cv-to-profile-with-claude-api.md) | Draft profiles from CVs with the Claude API | Accepted |
| [0011](0011-host-the-demo-on-cloudflare.md) | Host the invite-only demo on Cloudflare | Accepted |
| [0012](0012-demo-privacy.md) | Keep the demo's personal data to a minimum | Accepted |
| [0013](0013-email-links-and-the-tester-run.md) | Secure the email links, and run the daily email per tester | Accepted |
| [0014](0014-follow-up-chat.md) | Keep the follow-up chat in the browser, and answer it with Haiku | Accepted |
| [0015](0015-trigger-the-daily-run.md) | Start the daily run from a Cloudflare Cron Trigger | Accepted |

## Writing a new ADR

1. Copy the most recent ADR and give it the next number.
2. Fill in Context, Decision, and Consequences.
3. Set the status to **Proposed** and open a pull request.
4. Change it to **Accepted** when the pull request is merged.

Don't edit an accepted ADR to change the decision. Write a new ADR that
replaces it and set the old one to **Superseded by ADR NNNN**.
