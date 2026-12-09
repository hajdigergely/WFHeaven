# Roadmap

WFHeaven is a side project with a budget of 30 to 60 minutes a day. Each
milestone ends with something that works and documentation that describes it.

!!! note "Status"
    Frozen as a portfolio project on 2026-12-09. The invite-only demo stays
    live until 2027-03-31, and testers keep getting daily emails until then.
    [What I'd build next](#what-id-build-next) lists the work that's
    deliberately left for later.

## Milestone 1: docs foundation and single-user version

Target: before mid-January 2027.

- [x] Repository on GitHub with this docs site published on GitHub Pages
- [x] Style, formatting, and link checks running on every pull request
- [x] A script that collects jobs from public feeds: Himalayas and Jobicy,
      then Remote OK as a third source
- [x] Run the script automatically once a day ([ADR 0004](decisions/0004-daily-collection-without-storage.md))
- [x] Rule-based ranking against one profile file ([ADR 0005](decisions/0005-rank-before-location-labelling.md))
- [x] Remember picked jobs so the daily list never repeats one ([ADR 0006](decisions/0006-remember-picks-in-actions-cache.md))
- [x] Location labelling for each job, with rules ([ADR 0003](decisions/0003-location-eligibility.md))
- [x] A daily email with the top picks ([ADR 0007](decisions/0007-send-email-with-resend.md))
- [x] Collect Himalayas jobs that are restricted to regions or countries (not
      only worldwide), so EMEA+APAC jobs can reach the ranker; check the API
      read limits first ([ADR 0008](decisions/0008-himalayas-country-query.md))
- [x] Docs: architecture overview updated to match what was built, first
      knowledge base articles, runbook for a broken job source
      ([A job source returns no jobs](kb/source-returns-no-jobs.md))

## First live run

The collector first ran against the live feeds on 2026-12-04, on a local
computer.

- It kept 74 worldwide jobs, all from Himalayas.
- None of Jobicy's 100 postings passed the worldwide filter.
- About half of the 74 jobs were AI-training gigs, from companies such as
  micro1 and Alignerr.
- None matched a knowledge management or technical writing profile.

What this means for the next steps:

- The worldwide filter alone leaves too few useful jobs. Location labelling
  ([ADR 0003](decisions/0003-location-eligibility.md)) must recognize jobs
  open to a region or country list, not only `worldwide` ones, or Jobicy adds
  nothing. Done: the daily run now keeps those jobs, and the ranker checks
  them against `can_work_from`.
- Ranking needs a way to push down or filter out AI-training gigs. Done:
  they're tagged, and the profile chooses to hide them, show them
  separately, or mix them in
  ([ADR 0009](decisions/0009-tag-ai-training-gigs.md)).
- Because of these findings, ranking was built before location labelling
  ([ADR 0005](decisions/0005-rank-before-location-labelling.md)).

The same day, the scheduled run started more than 8 hours late. See
[The daily collection didn't run on time](kb/daily-collection-late.md).

## Milestone 2: CV upload and preferences

Milestone 2 starts with an invite-only demo for 5 to 10 testers at
`wfheaven.app` ([Demo site plan](architecture/demo-plan.md)).

- [x] Phase 0: plan the demo: hosting on Cloudflare
      ([ADR 0011](decisions/0011-host-the-demo-on-cloudflare.md)), personal
      data ([ADR 0012](decisions/0012-demo-privacy.md)), limits, email
      domain, and the privacy notice
- [x] Phase 1: upload a CV with a personal invite link, and get Claude's
      draft profile on a character sheet, with remarks and questions. Built
      in `demo/` ([Demo site](developer/demo-site.md)). The
      screens and their copy follow mock-up screens the maintainer designed
      and approved first, kept privately in `private/design/`.
- [x] Deploy Phase 1 to `wfheaven.app`: live since 2026-12-05
      ([Deploy](developer/demo-site.md#deploy))
- [x] Send the first invite links: 5 testers by 2026-12-09
- [x] Phase 2: email sign-up with double opt-in, an unsubscribe link in
      every email, and daily picks ranked per tester: collect once, rank per
      tester ([ADR 0013](decisions/0013-email-links-and-the-tester-run.md))
- [x] Deploy Phase 2: apply the database migration, set the new secrets, and
      add the maintainer as the first tester. Deployed 2026-12-05; a test
      email was sent from `picks@wfheaven.app`
      ([Deploy Phase 2](developer/demo-site.md#deploy-phase-2))
- [x] Phase 3: a follow-up chat that answers Claude's questions and updates
      the profile, 20 messages per profile, answered by Haiku 5.5
      ([ADR 0014](decisions/0014-follow-up-chat.md))
- [x] Deploy Phase 3 and measure a chat message's CPU time: live since
      2026-12-05, 2 to 5 ms a message
      ([Deploy Phase 3](developer/demo-site.md#deploy-phase-3))
- [x] Verify `wfheaven.app` in Resend, and add an unsubscribe link, before
      emailing anyone else (Phase 2)
- [x] Review remoteok.com's general terms of service before accepting other
      users: reviewed 2026-12-05, Remote OK jobs never quote descriptions
      ([Job sources](sources.md#remote-ok)) (Phase 2)
- [x] Prototype: draft a profile from a CV with the Claude API, with remarks,
      clarifying questions, and a comparison with a hand-made profile. Runs
      locally only
      ([ADR 0010](decisions/0010-cv-to-profile-with-claude-api.md))
- [x] Conversational onboarding: Claude drafts a profile from the uploaded CV
      and asks clarifying questions before the first picks (Phase 3)
- [x] Choose countries, AI-training gigs, and a minimum salary at sign-up
      (Phase 2)
- [x] Derive the Himalayas country queries from all testers' `can_work_from`
      (at least one country per tester, up to 10, shared job pool, rank per
      tester), and use a Himalayas API key
      ([ADR 0008](decisions/0008-himalayas-country-query.md),
      [ADR 0013](decisions/0013-email-links-and-the-tester-run.md)) (Phase 2)

## Portfolio

- [x] A case study page, [How WFHeaven was built](how-it-was-built.md)
- [x] The README rewritten as a short front page, with a sample daily email
      built from fictional jobs

## Follow-ups

- [x] Late scheduled runs. On 2026-12-04, the daily run scheduled for 06:17
      UTC started at 14:46 UTC, more than 8 hours late. On 2026-12-05, the run
      scheduled for 10:37 UTC still hadn't started at 13:20 UTC. A Cloudflare
      Cron Trigger now starts the run at 10:37 UTC, with GitHub's schedule as
      a fallback and a once-a-day guard
      ([ADR 0015](decisions/0015-trigger-the-daily-run.md),
      [Daily trigger](developer/daily-trigger.md))
- [x] Deploy the daily trigger: create the GitHub token, deploy
      `wfheaven-trigger`, and set its secret
      ([Set it up](developer/daily-trigger.md#set-it-up)). Deployed on
      2026-12-07. On 2026-12-08, the trigger started the run at 10:37 UTC,
      on time
- [x] Stop a late fallback run from taking the next day's run. GitHub's
      15:37 UTC schedule started 13 hours late on 2026-12-07 and 10 hours
      late on 2026-12-08, after midnight UTC. The guard counts runs by UTC
      day, so each late run collected and emailed as the next day's run,
      and on 2026-12-08 the guard stopped the trigger's on-time run. Every
      tester still got one email a day, but at the wrong time. Now a
      fallback run that starts before 15:37 UTC stops
      ([ADR 0015](decisions/0015-trigger-the-daily-run.md))
- [x] Read more Himalayas pages per country query. On 2026-12-06 and
      2026-12-07, four of six country queries hit the 10-page limit of 200
      postings, so their oldest jobs were cut off. The limit is now 25
      pages, and the run summary counts queries that still reach it
      ([ADR 0008](decisions/0008-himalayas-country-query.md))

## Keep the demo running

The demo stays live until 2027-03-31. The [privacy notice](privacy.md)
promises that every tester's data is deleted when the demo ends, at the
latest 6 months after it opened on 2026-12-05: by 2027-06-05. Only
unconfirmed sign-ups (after 7 days) and the hashes of sent jobs (after 60
days) are deleted automatically. Confirmed testers stay until someone
deletes them, so switching the demo off is a required step, not an option.

These keys expire, or may expire, before the demo ends:

| Key | Where it's set | Expires | What breaks if it lapses |
| --- | --- | --- | --- |
| Anthropic API key, `ANTHROPIC_API_KEY` | Secret of the demo Worker | About 90 days after it was created: early March 2027 | CV upload and the chat fail, so no one new can make a profile. Sign-up with a draft already made, and the daily emails, go on. |
| Cloudflare API token `wfheaven-github-d1`, `CLOUDFLARE_API_TOKEN` | Repository secret | About 90 days after it was created: early March 2027 | The daily run can't read the testers from D1. It stops at **Read testers**, before any source is read, and no one gets an email. The site keeps working. |
| Himalayas API key, `HIMALAYAS_API_KEY` | Repository secret | Possibly. Check the key in your Himalayas developer account. | If Himalayas rejects it, its queries fail. The emails still go out, with Jobicy and Remote OK jobs only, so jobs limited to testers' countries mostly disappear. The run is marked as failed, so GitHub emails you. |
| GitHub token `wfheaven-trigger`, the Worker's `GITHUB_TOKEN` | Secret of the trigger Worker | 2027-12-06, after the demo ends | Nothing before 2027-03-31. Don't renew it. |

The Turnstile secret key, the Resend keys, `UNSUBSCRIBE_KEY`, and
`WFHEAVEN_HASH_KEY` have no expiry date.

- [ ] **Early March 2027, before the first key lapses:** renew the
      Anthropic key and the Cloudflare token, and the Himalayas key if it
      expires. Give each new key an expiry after 2027-03-31.
    - Anthropic: create a key in the Claude Console, in the
      `wfheaven-demo` workspace, and set it with
      `npx wrangler secret put ANTHROPIC_API_KEY` in `demo/`
      ([Deploy](developer/demo-site.md#deploy)).
    - Cloudflare: create a token with **D1 Edit** for your account, and set
      it with `gh secret set CLOUDFLARE_API_TOKEN`
      ([Deploy Phase 2](developer/demo-site.md#deploy-phase-2)).
    - Himalayas: create a key and set it with
      `gh secret set HIMALAYAS_API_KEY`.
- [ ] **2027-03-31:** switch the demo off and delete every tester's data
      ([Switch the demo off](developer/demo-site.md#switch-the-demo-off)).
      The docs site and the repository stay live.

## What I'd build next

The project is frozen with these left out on purpose. Each one is a next
step, not a missing piece: the demo works without them.

- **Edit a profile after sign-up:** the **Edit profile** button, and a
  **My profile** page. Today a tester unsubscribes and starts again with
  their CV, and the button says **Coming soon**. The screens would be
  designed as mock-ups first.
- **Go public**, without invite links:
    - Turn off the invite check: set `INVITE_REQUIRED` to `false` and the
      `IP_HASH_KEY` secret. The switch and the per-visitor limit that
      replaces the per-code limit are already built
      ([Going public](developer/demo-site.md#going-public)).
    - Add a per-email limit. Today confirmation emails are limited per
      invite code (`SIGNUP_EMAILS_PER_CODE`) and per visitor.
    - Raise the limits that cap costs: `CVS_PER_DAY` and the Anthropic
      workspace's USD 5 monthly spend limit.
    - Recheck every job source's terms for a public service: Himalayas,
      Jobicy, and Remote OK, whose general terms were last checked on
      2026-12-05 ([Job sources](sources.md)).
    - A public privacy notice that covers everyone, not only invited
      testers ([ADR 0012](decisions/0012-demo-privacy.md)).
- **Tighten DMARC to `p=quarantine`.** The `wfheaven.app` record starts
  with `p=none`, which only reports. Once the reports show that every
  email passes, `p=quarantine` tells inboxes to treat mail that fails as
  spam ([Demo site plan](architecture/demo-plan.md)).
- **More docs:** a user guide, a generated API reference, and a finished
  privacy page.

## Not planned

- Scraping sites whose terms forbid it ([ADR 0002](decisions/0002-job-feeds-not-scraping.md))
- Applying to jobs on the user's behalf
