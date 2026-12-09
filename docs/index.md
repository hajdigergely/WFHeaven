# WFHeaven

WFHeaven sends you a short daily list of remote jobs that match your CV and
where you can actually work from.

!!! note "Status: frozen as a portfolio project"
    Frozen as a portfolio project on 2026-12-09. The invite-only demo stays
    live until 2027-11-29, and testers keep getting daily emails until then.

    Every day, WFHeaven collects jobs from three job feeds, labels where each
    job can be done from, ranks the jobs for each tester, emails each one
    their top 10, and remembers the picks so none repeats. Testers join
    through the invite-only demo at `wfheaven.app`: they upload a CV, get
    Claude's feedback and a draft profile, tune it in a short chat, and sign
    up for the daily email. The [roadmap](roadmap.md) shows what's built
    and what I'd build next, and
    [How WFHeaven was built](how-it-was-built.md) tells the story in 15
    steps.

## What works today and what's planned

| Feature | Status |
| --- | --- |
| Daily collection from Himalayas, Jobicy, and Remote OK | Works today |
| Location labels: worldwide, limited to some places, or unclear | Works today |
| Upload a CV and get Claude's feedback and a draft profile | Works today, with an invite link |
| Tune the profile in a chat that answers Claude's questions | Works today, with an invite link |
| Choose your countries, AI-training gigs, and a minimum salary | Works today, at sign-up |
| Sign-up with a confirmation email, and an unsubscribe link in every email | Works today |
| Daily picks ranked for each tester, with the reasons for each pick | Works today |
| No job sent twice | Works today |
| Open to everyone, without an invite | Not built: see [What I'd build next](roadmap.md#what-id-build-next) |

## Who it's for

People who want a fully remote job they can do from anywhere, or from a
specific set of countries, and who are tired of "remote" postings that turn
out to be limited to one country.

## Where to start

| If you want to… | Read |
| --- | --- |
| Understand how jobs are picked for you | [How matching works](user-guide/how-matching-works.md) |
| See how the system is built | [Architecture overview](architecture/overview.md) |
| Know why it's built that way | [Decisions](decisions/index.md) |
| Fix a problem | [Knowledge base](kb/index.md) |
| Know what happens to your CV and your chat | [Privacy](privacy.md) |
| Run or change the demo site | [Demo site](developer/demo-site.md) |
| Help write the docs or code | [Contributing](contributing.md) |
