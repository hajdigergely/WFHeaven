# WFHeaven

WFHeaven emails a short daily list of remote jobs that match a person's
profile and the countries they can actually work from. Many "work from
anywhere" jobs turn out to be limited to one country or region; WFHeaven
reads each posting, decides where it can really be done from, and explains
every pick. It's a docs-as-code portfolio project, started on December 3,
2026, and frozen on December 9 with 55 reviewed pull requests, 457 tests,
and 15 decision records, one for every significant choice.

**[How WFHeaven was built](https://hajdigergely.github.io/WFHeaven/how-it-was-built/)** ·
[Decision records](https://hajdigergely.github.io/WFHeaven/decisions/) ·
[Docs site](https://hajdigergely.github.io/WFHeaven/)

> **Status:** Frozen as a portfolio project on 2026-12-09. The invite-only demo stays live until 2027-11-29, and testers keep getting daily emails until then.

## What runs today

**An invite-only demo at `wfheaven.app`.** A tester opens their invite link,
uploads a CV, and gets Claude's feedback and a draft profile. A short chat
answers Claude's questions and tunes the profile. At sign-up, the tester
chooses their countries, AI-training gigs, and a minimum salary, and confirms
their email address.

**A daily run.** Once a day, a GitHub Actions workflow:

1. **Collects** new postings from three public job feeds: Himalayas, Jobicy,
   and Remote OK.
2. **Labels locations.** Rules read each posting's location field and
   description and decide whether the job is open worldwide, limited to some
   countries or regions, or unclear.
3. **Ranks** the jobs for each tester, against their profile, with fixed
   rules and no AI.
4. **Emails each tester their top 10**, each with why it fits, where it's
   open, and any timezone requirement. Up to three jobs with an unclear
   location are listed as worth checking. Every email has an unsubscribe
   link.
5. **Remembers the picks**, as keyed hashes only, so no job is sent twice.

Opening the demo to everyone is planned: see the
[roadmap](docs/roadmap.md).

## What it looks like

The live demo, with a fictional CV:

<img src="docs/assets/screenshots/landing.png" width="640"
     alt="The demo's landing page: the headline 'Remote jobs you can actually take, from where you'll actually be' and the first step, a card to upload a CV with a consent checkbox and a passed bot check.">

<img src="docs/assets/screenshots/feedback.png" width="640"
     alt="The feedback page: a character sheet for a content operations coordinator, junior with about 3 years, with target roles weighted by how strongly they count, next to 'What stood out', a list of what the CV shows and what it leaves out.">

The follow-up chat at phone width, in the local preview with fictional data:

<img src="docs/assets/screenshots/feedback-phone.png" width="260"
     alt="The 'Tune your profile' chat at phone width: Claude's question about target roles, the answer 'Add Notion to my skills', Claude's reply, a green 'Sheet updated: Notion added, strength 3' note with Undo, and the next question with Yes, No, and Skip quick replies.">

## A sample daily email

Built by the email's test mode from the fictional jobs in
[`samples/jobs-sample.json`](samples/jobs-sample.json). The jobs aren't real.

<img src="docs/assets/sample-email.png" width="480"
     alt="A sample WFHeaven email: three picks, each with why it fits, its location, and an apply link, then sections for jobs worth checking, AI-training gigs, and near misses.">

## Architecture at a glance

```mermaid
flowchart LR
    F[Job feeds] --> C[Collect]
    C --> L[Label locations]
    L --> R[Rank for each tester]
    R --> E[Email each tester]
    E --> M[Remember picks as hashes]
    M -.->|skip next time| R
```

Read more in the [architecture overview](docs/architecture/overview.md).

## Contributing

Every change goes through a pull request with style, formatting, link, and
test checks. See [Contributing](docs/contributing.md). License: to be
decided.
