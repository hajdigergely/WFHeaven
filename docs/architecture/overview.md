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
    M -->|top 10-15 per user| D[Email delivery]
    D -->|daily email| U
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
    The first version of the collector exists. See
    [Run the collector](../developer/run-the-collector.md). It runs once a
    day as a health check, without keeping the jobs yet. See
    [Daily collection](../developer/daily-collection.md).

Once a day, the collector reads new postings from job boards that publish feeds
or APIs (see [ADR 0002](../decisions/0002-job-feeds-not-scraping.md)). For each
posting it:

1. Normalizes the fields: title, company, salary, posting date, link.
2. Drops duplicates that appear on more than one board.
3. Labels where the job can be done from (see
   [ADR 0003](../decisions/0003-location-eligibility.md)).

## Matching

Matching runs in two steps to keep costs low:

1. **Shortlist.** A similarity search compares each user's profile with the
   day's postings and keeps about 50 per user. Jobs that break the user's
   location rule are removed here.
2. **Rank.** An AI model reads the shortlist, picks the best 10 to 15, and
   writes one line on why each fits and one line on any catch.

Jobs a user has already received are never sent again.

## Delivery

The delivery step sends one email per user with an unsubscribe link. Sending
uses a transactional email service.

## Planned stack

| Part | Choice | Why |
| --- | --- | --- |
| Backend | Python with FastAPI | Simple, and FastAPI generates an API description for the reference docs |
| Database and login | Supabase (PostgreSQL with pgvector) | One service for data, login, and similarity search |
| Daily job | GitHub Actions on a schedule | Free at this scale, same place as the code |
| Email | Resend or Postmark | Easy setup, good delivery |
| Docs | MkDocs Material on GitHub Pages | Docs-as-code, free hosting |
