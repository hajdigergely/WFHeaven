# WFHeaven

WFHeaven sends job seekers a short daily list of remote jobs that match
their CV and where they can actually work from.

> **Status:** a single-user version runs every day for one profile. Accounts,
> CV upload, and email for other people are planned. See the
> [roadmap](docs/roadmap.md), or read
> [how WFHeaven was built](docs/how-it-was-built.md),
> step by step, in five minutes.

## Why this exists

Remote job boards label many jobs "work from anywhere" that turn out to be
limited to one country or region. WFHeaven reads each posting, decides
where the job can really be done from, and only sends jobs that fit both the
person's CV and their location.

## What runs today

Once a day, a GitHub Actions workflow:

1. **Collects** new postings from three public job feeds: Himalayas, Jobicy,
   and Remote OK.
2. **Labels locations.** Rules read each posting's location field and
   description and decide whether the job is open worldwide, limited to some
   countries or regions, or unclear.
3. **Ranks** the jobs against one profile file, with fixed rules and no AI.
4. **Emails the top 10**, each with why it fits, where it's open, and any
   timezone requirement. Up to three jobs with an unclear location are listed
   as worth checking.
5. **Remembers the picks**, as hashes only, so no job is sent twice.

The profile is a file in this repository, `profiles/gergely.yaml`, and the
email goes to one address.

## What's planned

- Upload a CV and get an editable profile drafted from it.
- Choose where you can work from, role types, and minimum salary in the
  service itself.
- Sign-up, unsubscribe, and email for more than one person.

Read [How matching works](docs/user-guide/how-matching-works.md) for details,
and the [roadmap](docs/roadmap.md) for what comes next.

## Documentation

The documentation lives in [`docs/`](docs/) and is published with
[MkDocs Material](https://squidfunk.github.io/mkdocs-material/).

To preview it on your computer:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-docs.txt
mkdocs serve
```

Then open <http://127.0.0.1:8000>.

## Contributing

Documentation and code changes go through pull requests. Every pull request
runs style, formatting, and link checks. See [Contributing](docs/contributing.md).

## License

To be decided. See [ADR 0001](docs/decisions/0001-record-architecture-decisions.md)
for how decisions like this are recorded.
