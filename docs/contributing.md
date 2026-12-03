# Contributing

Docs and code live in the same repository and go through the same review.

## Workflow

1. Create a branch: `git switch -c docs/short-description`.
2. Make your change. Preview docs with `mkdocs serve`.
3. Open a pull request. Describe what changed and why.
4. Wait for the checks to pass, then merge.

When the pull request is merged into `main`, the docs site is rebuilt and
published automatically.

## Automatic checks

Every pull request runs these checks. A failing check blocks the merge.

| Check | Tool | What it catches |
| --- | --- | --- |
| Style | [Vale](https://vale.sh) with the Google style | Wordy, passive, or inconsistent writing |
| Formatting | [markdownlint](https://github.com/DavidAnson/markdownlint) | Broken Markdown structure |
| Links | [lychee](https://lychee.cli.rs) | Links that point nowhere |
| Build | `mkdocs build --strict` | Missing pages, broken navigation |

To run the style check on your computer, install Vale and run:

```bash
vale sync
vale docs/
```

## Writing style

- Write for someone who has never seen the project.
- Use short sentences and active voice.
- Put the most important information first.
- Use "you" for the reader.
- Add product terms Vale doesn't know to
  `.github/styles/config/vocabularies/Project/accept.txt`.

## Where things go

| You're writing… | Put it in |
| --- | --- |
| How to use a feature | `docs/user-guide/` |
| How the system is built | `docs/architecture/` |
| Why something was decided | `docs/decisions/` (see [Decisions](decisions/index.md)) |
| How to fix a specific problem | `docs/kb/` (see [Knowledge base](kb/index.md)) |
| What changed in a release | `docs/changelog.md` |
