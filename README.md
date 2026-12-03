# Remote Radar

Remote Radar sends job seekers a short daily list of remote jobs that match
their CV and where they can actually work from.

> **Status:** planning. Nothing is built yet. This repository starts with the
> documentation, and the code follows. See the [roadmap](docs/roadmap.md).

## Why this exists

Remote job boards label many jobs "work from anywhere" that turn out to be
limited to one country or region. Remote Radar reads each posting, decides
where the job can really be done from, and only sends jobs that fit both the
person's CV and their location.

## How it works

1. You upload your CV and confirm the profile Remote Radar builds from it.
2. You choose where you want to work from and the kinds of roles you want.
3. Every morning, Remote Radar collects new postings from public job feeds.
4. It ranks them against your profile and emails you the best 10 to 15, with
   one line on why each job fits.

Read [How matching works](docs/user-guide/how-matching-works.md) for details.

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
