# Architecture overview

WFHeaven has four parts: profiles, job collection, matching, and delivery.
A scheduled job runs collection, matching, and delivery once a day.

Each section says what's built today and what's still planned. Today's
version serves one person with a profile file. The planned version serves
many people with CV upload and a database.

## What runs today

A GitHub Actions workflow runs once a day at 10:37 UTC
([Daily collection](../developer/daily-collection.md)):

```mermaid
flowchart LR
    F[Himalayas, Jobicy, Remote OK] -->|once a day| C[Collector + location labels]
    C -->|job file, deleted after the run| R[Ranker]
    P[Profile file in the repository] --> R
    K[(Actions cache: hashes of picked jobs)] -->|already picked| R
    R -->|top 10, worth checking, near misses| E[Mailer: Resend]
    E -->|daily email| U[One address]
    E -->|only after sending| S[Remember picks]
    S --> K
```

No job data is kept after the run
([ADR 0004](../decisions/0004-daily-collection-without-storage.md)), and the
only thing remembered is a SHA-256 hash of each picked job's ID
([ADR 0006](../decisions/0006-remember-picks-in-actions-cache.md)).

## Planned design

!!! success "Live: demo site, Phase 1"
    The Worker and its two screens, built in `demo/`, are live at
    `wfheaven.app` since 2026-12-05: invite links, CV upload with a bot check, and Claude's draft profile,
    remarks, and questions. See [Demo site](../developer/demo-site.md).

Milestone 2 starts with an invite-only demo for 5 to 10 testers, hosted on
Cloudflare ([ADR 0011](../decisions/0011-host-the-demo-on-cloudflare.md)).
A Worker at `wfheaven.app` takes an invite code and a CV, asks Claude for a
draft profile, and stores confirmed testers in a D1 database in the EU. The
daily GitHub Actions run collects once, ranks for each tester, and sends
each one an email. The job data still never leaves the runner, and the CV is
never stored ([ADR 0012](../decisions/0012-demo-privacy.md)).

```mermaid
flowchart LR
    T[Tester] -->|code, CV, sign-up| W[Worker at wfheaven.app]
    W -->|CV, once| A[Claude API]
    W <--> D[(D1, EU)]
    F[Public job feeds] -->|daily| G[GitHub Actions: collect once, rank per tester]
    D <-->|profiles, keyed hashes| G
    G -->|one email per tester| R[Resend]
    R --> T
```

See the [Demo site plan](demo-plan.md) for the endpoints, the limits, the
email domain, and the phases.

## Profiles

!!! success "Built: profile file"
    Today the profile is a YAML file, `profiles/gergely.yaml`: target titles,
    skills, languages, experience, minimum salary, excluded companies and
    titles, and the countries you can work from (`can_work_from`). The
    repository is public, so the file holds non-sensitive preferences only.
    See [Rank jobs](../developer/rank-jobs.md#edit-the-profile).

!!! success "Prototype: draft a profile from a CV"
    `profiler/cv_to_profile.py` runs on the maintainer's computer, not in
    the daily workflow. It sends one CV from the git-ignored `private/`
    folder to the Claude API once, and writes a draft profile, remarks, and
    3 to 5 clarifying questions back to `private/`. It checks the draft with
    the profile rules the ranker uses before saving it, and can compare it
    with a hand-made profile. See
    [Draft a profile from a CV](../developer/cv-to-profile.md) and
    [ADR 0010](../decisions/0010-cv-to-profile-with-claude-api.md).

    ```mermaid
    flowchart LR
        CV[CV in private/] -->|once| A[Claude API: Sonnet 5.5]
        A -->|draft, remarks, questions| V[Check with the profile rules]
        V --> D[private/profile-draft.yaml]
        D -->|the person reviews and edits| P[profiles/*.yaml]
    ```

!!! note "Planned: Milestone 2"
    Everything below in this section is planned.

The user uploads a CV as PDF or Word. The demo's Worker sends it to the
Claude API, as the prototype does, to turn it into a structured profile:

- roles and seniority
- skills and tools
- languages and level
- years of experience

The user reviews and corrects the profile, then adds preferences: where they
want to work from, role types, minimum salary, and how often to get email.
The user's corrections always win over what the model extracted.

## Job collection

!!! success "Built"
    The collector reads three sources: Himalayas, Jobicy, and Remote OK. From
    Himalayas it reads worldwide jobs and, with one more query, jobs
    restricted to a list of countries that includes Taiwan
    ([ADR 0008](../decisions/0008-himalayas-country-query.md)). See
    [Run the collector](../developer/run-the-collector.md). It runs once a
    day, together with the ranker, without keeping the jobs. See
    [Daily collection](../developer/daily-collection.md).

Once a day, the collector reads new postings from job boards that publish feeds
or APIs (see [ADR 0002](../decisions/0002-job-feeds-not-scraping.md)). For each
posting it:

1. Normalizes the fields: title, company, salary, posting date, link.
2. Drops duplicates that appear on more than one board.
3. Labels where the job can be done from (see
   [ADR 0003](../decisions/0003-location-eligibility.md)).

!!! success "Built: rule-based location labels"
    The collector combines each source's location field with the description.
    It stores the scope (`worldwide`, `restricted`, or `unclear`), the allowed
    countries and regions, any timezone requirement, and the sentence used as
    evidence. A restriction in the description may narrow the source field.
    When the rules can't read a location sentence safely, the job is
    `unclear`, never a pass. No AI is used. An AI fallback for `unclear` jobs
    is an open question, outside the daily run. See
    [How locations are labelled](../developer/run-the-collector.md#how-locations-are-labelled).

## Matching

!!! success "Built: rule-based ranking"
    The ranker scores jobs against one profile file with fixed rules and no
    AI, and keeps the best 10 with the reasons for each score. It runs in the
    daily workflow, which emails the picks. See
    [Rank jobs](../developer/rank-jobs.md)
    and [ADR 0005](../decisions/0005-rank-before-location-labelling.md), which
    explains why ranking was built before location labelling.

The rule-based ranker works like this:

1. **Exclude.** Removes jobs that were already picked, aren't open in every
   country of the profile's `can_work_from` list, come from excluded
   companies, have a senior or excluded title, ask for too many years of
   experience, pay too little, match no target title, or have an unclear
   location.
2. **Score.** Adds points for the best matching title, skills, languages, and
   level words, and takes points off when there's no salary.
3. **Keep the top 10**, each with the keywords it matched, the experience it
   found, where it's open, and any timezone requirement as a **Watch out**
   line. Jobs that would be picks but have an unclear location go to a
   **Worth checking** list of up to three. Jobs with no target title but
   matching skills go to a list of up to five near misses.

The profile is a data file and ranking is a separate function, so supporting
many users in Milestone 2 means loading many profiles, not rewriting the
ranker.

!!! note "Planned: may replace or add to the rules"
    Nothing below in this section is built.

The planned AI matching runs in two steps to keep costs low:

1. **Shortlist.** A similarity search compares each user's profile with the
   day's postings and keeps about 50 per user. Jobs that break the user's
   location rule are removed here.
2. **Rank.** An AI model reads the shortlist, picks the best 10, and writes
   one line on why each fits and one line on any catch.

Jobs a user has already received are never sent again.

!!! success "Built: memory of picked jobs"
    The ranker remembers the SHA-256 hash of every job it picks for 60 days and
    skips those jobs on later days. The daily workflow keeps the hashes in the
    GitHub Actions cache: no job data is stored, and a lost cache only causes a
    few repeats. See [Remember picked jobs](../developer/remember-picks.md) and
    [ADR 0006](../decisions/0006-remember-picks-in-actions-cache.md).

## Delivery

!!! success "Built: daily email for one user"
    The daily workflow emails the picks, the jobs worth checking, and the near
    misses with Resend's HTTP API, from Resend's test sender to one address. The memory of picked jobs is
    saved only after the email is sent. A "test email" mode sends an email
    built from sample jobs. See [Daily email](../developer/daily-email.md) and
    [ADR 0007](../decisions/0007-send-email-with-resend.md).

Planned: one email per tester, from `picks@wfheaven.app`, with an
"Unsubscribe and delete my data" link and one-click unsubscribe headers. See
[Email from the WFHeaven domain](demo-plan.md#email-from-the-wfheaven-domain).

## Stack

| Part | Today | Why |
| --- | --- | --- |
| Code | Python: standard library, plus PyYAML for the profile | Small, no server to run |
| Daily job | GitHub Actions on a schedule | Free at this scale, same place as the code |
| Memory of picks | GitHub Actions cache | No database needed for one user |
| Email | Resend ([ADR 0007](../decisions/0007-send-email-with-resend.md)) | Simple HTTP API, idempotency keys, ready for many users |
| Docs | MkDocs Material on GitHub Pages | Docs-as-code, free hosting |
| CV to profile (local prototype) | Claude API, `claude-sonnet-5-5`, with Anthropic's Python SDK ([ADR 0010](../decisions/0010-cv-to-profile-with-claude-api.md)) | One call per CV; reads PDFs directly; structured output |

## Planned stack

For the demo ([ADR 0011](../decisions/0011-host-the-demo-on-cloudflare.md)):

| Part | Choice | Why |
| --- | --- | --- |
| Site and server-side endpoints | Cloudflare Workers with static assets, in TypeScript | Free at this scale, keys stay server-side, and the domain is already at Cloudflare |
| Database | Cloudflare D1, EU jurisdiction | Free, encrypted at rest, reachable from GitHub Actions over HTTP |
| Bot check | Cloudflare Turnstile | Free, with unlimited checks |
| Email | Resend, from `picks@wfheaven.app` | Already used; needs the domain verified |
| Daily job | GitHub Actions, Python | Unchanged; collects once and ranks per tester |
