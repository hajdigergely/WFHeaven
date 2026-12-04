# Architecture overview

!!! note "Planned design"
    This page describes the design before it's built. When a part ships, its
    section is updated to match the code and the note is removed.

WFHeaven has four parts: profiles, job collection, matching, and delivery.
A scheduled job runs collection, matching, and delivery once a day.

```mermaid
flowchart LR
    U[User] -->|uploads CV, sets preferences| P[Profile service]
    P --> DB[(Database)]
    F[Public job feeds] -->|daily| C[Collector]
    C -->|cleaned postings + location label| DB
    DB --> M[Matcher]
    P -->|profile file| M
    M -->|top 10-15 per user| D[Email delivery]
    D -->|daily email| U
    M <-->|hashes of picked jobs| K[(Actions cache)]
```

## Profiles

The user uploads a CV as PDF or Word. The profile service extracts the text and
asks an AI model to turn it into a structured profile:

- roles and seniority
- skills and tools
- languages and level
- years of experience

The user reviews and corrects the profile, then adds preferences: where they
want to work from, role types, minimum salary, and how often to get email.
The user's corrections always win over what the model extracted.

## Job collection

!!! success "Built"
    The collector reads three sources: Himalayas, Jobicy, and Remote OK. See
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
    evidence. A restriction in the description wins over the source field. No
    AI is used. An AI fallback for `unclear` jobs is an open question, outside
    the daily run. See
    [How locations are labelled](../developer/run-the-collector.md#how-locations-are-labelled).

## Matching

!!! success "Built: rule-based ranking"
    A first ranker exists. It scores jobs against one profile file with fixed
    rules and no AI, and shows the best 10 with the reasons for each score. It
    runs in the daily workflow, which emails the picks. See
    [Rank jobs](../developer/rank-jobs.md)
    and [ADR 0005](../decisions/0005-rank-before-location-labelling.md), which
    explains why ranking was built before location labelling.

The rule-based ranker works like this:

1. **Exclude.** Removes jobs that aren't open in every country of the
   profile's `can_work_from` list, come from excluded companies, have a senior or excluded title, ask for too many years of
   experience, pay too little, or match no target title.
2. **Score.** Adds points for the best matching title, skills, languages, and
   level words, and takes points off when there's no salary.
3. **Keep the top 10**, each with the keywords it matched, the experience it
   found, where it's open, and any timezone requirement as a **Watch out**
   line.
   Jobs that would be picks but have an unclear location go to a "Worth
   checking" list of up to three.

The profile is a data file and ranking is a separate function, so supporting
many users in Milestone 2 means loading many profiles, not rewriting the
ranker.

The planned design below may later replace or add to the rules. It runs in two
steps to keep costs low:

1. **Shortlist.** A similarity search compares each user's profile with the
   day's postings and keeps about 50 per user. Jobs that break the user's
   location rule are removed here.
2. **Rank.** An AI model reads the shortlist, picks the best 10 to 15, and
   writes one line on why each fits and one line on any catch.

Jobs a user has already received are never sent again.

!!! success "Built: memory of picked jobs"
    The ranker remembers the SHA-256 hash of every job it picks for 60 days and
    skips those jobs on later days. The daily workflow keeps the hashes in the
    GitHub Actions cache: no job data is stored, and a lost cache only causes a
    few repeats. See [Remember picked jobs](../developer/remember-picks.md) and
    [ADR 0006](../decisions/0006-remember-picks-in-actions-cache.md).

## Delivery

!!! success "Built: daily email for one user"
    The daily workflow emails the picks and near misses with Resend's HTTP
    API, from Resend's test sender to one address. The memory of picked jobs is
    saved only after the email is sent. A "test email" mode sends an email
    built from sample jobs. See [Daily email](../developer/daily-email.md) and
    [ADR 0007](../decisions/0007-send-email-with-resend.md).

The delivery step sends one email per user with an unsubscribe link. Sending
uses a transactional email service, Resend. Before it sends to other users,
it needs a verified domain and the unsubscribe link.

## Planned stack

| Part | Choice | Why |
| --- | --- | --- |
| Backend | Python with FastAPI | Simple, and FastAPI generates an API description for the reference docs |
| Database and login | Supabase (PostgreSQL with pgvector) | One service for data, login, and similarity search |
| Daily job | GitHub Actions on a schedule | Free at this scale, same place as the code |
| Email | Resend ([ADR 0007](../decisions/0007-send-email-with-resend.md)) | Simple HTTP API, idempotency keys, ready for many users |
| Docs | MkDocs Material on GitHub Pages | Docs-as-code, free hosting |
