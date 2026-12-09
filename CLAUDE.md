# CLAUDE.md

Context for Claude Code when working in this repository.

## The project

WFHeaven is a service that emails people a daily list of remote jobs
matching their CV and where they can actually work from. A single-user
version (Milestone 1) runs daily for one profile file; CV upload and more
users are planned. Its main purpose is a
docs-as-code portfolio project for Gergely Hajdi, who is moving into technical
writing and knowledge management. The documentation matters as much as the code.

- Live docs: <https://hajdigergely.github.io/WFHeaven/>
- Roadmap and status: `docs/roadmap.md`
- Design: `docs/architecture/overview.md` and the ADRs in `docs/decisions/`
- Job sources and their terms: `docs/sources.md`

## How we work

- Gergely reviews and merges every pull request. Never push to `main` directly.
- Branch names: `docs/<topic>` for documentation, `feature/<topic>` for code.
- Commit messages: short, start with a verb ("Add collector tests").
- Explain changes in plain language in the pull request description. Gergely
  is learning; he must be able to explain every page and decision in an
  interview.
- End every pull request description with a short paragraph headed
  `TL;DR: coding / architecture` that sums up the code changes and the design
  changes in two or three sentences.
- Every code change comes with its documentation in the same pull request.
- Record significant decisions as a new ADR in `docs/decisions/`.

## Checks (run all of them before pushing)

```bash
markdownlint-cli2 "**/*.md"
vale sync && vale --minAlertLevel=error docs
lychee --no-progress --exclude 127.0.0.1 "./**/*.md"
mkdocs build --strict
python3 -m pip install -r requirements.txt   # once, for the tests
python3 -m unittest discover tests
(cd demo && npm ci && npm run typecheck && npm test)   # the demo Worker
(cd trigger && npm ci && npm run typecheck && npm test)   # the daily trigger
```

CI fails Vale only on errors (`vale_flags: "--minAlertLevel=error"`), but read
the warnings and fix the reasonable ones.

## Writing style

Google developer documentation style, enforced by Vale.

- Short sentences, active voice, "you" for the reader. Don't write `please`.
- Periods and commas go inside quotation marks. Put literal values in
  backticks instead of quotes: `Anywhere`, `worldwide`.
- Nested list items under a numbered item are indented with 4 spaces.
- One blank line between blocks, never two.
- Add new product names to
  `.github/styles/config/vocabularies/Project/accept.txt`.

## Job source rules

Read `docs/sources.md` before touching the collector. In short:

- Only Himalayas, Jobicy, and Remote OK. No scraping (ADR 0002).
- Himalayas: one worldwide query and up to 10 `country=` queries per daily
  run, chosen by `daily/daily_run.py` from testers' countries (ADR 0008,
  ADR 0013). Logs number the queries, never name the countries.
- Apply links: Himalayas `applicationLink`, Jobicy job page URL, Remote OK job
  page `url` (never its `apply_url`, never `nofollow`).
- Always show the source credit next to a job. Remote OK: the name "Remote OK"
  as text, never its logo. Show only factual fields (title, company, salary,
  location label), the credit, and the link: never text from its description.
- Never republish jobs to public feeds, other boards, or structured data.
- Himalayas and Remote OK: read at most once a day. Jobicy: at most once an
  hour, never at minute 00.

## Code

- `collector/fetch_jobs.py`: fetches, normalizes, labels, filters, and saves
  jobs to `data/jobs-YYYY-MM-DD.json`. Standard library only.
- `collector/location_label.py`: rule-based location labels (ADR 0003): scope,
  allowed places, timezone requirement, evidence. No AI in the daily run.
- `collector/ai_training.py`: tags AI-training gigs by company and title
  words (ADR 0009). Data: add companies here, with a test. Himalayas jobs have
  no field for it; `ai_training=hide` is used only for `hide` profiles.
- `collector/places.py`: every ISO 3166-1 country and territory (plus
  Kosovo) with its UN sub-region and aliases, the regions and which
  countries each covers, and major cities. Names that are also words
  (`SOURCE_ONLY`, such as Georgia) are read only in lists of places.
  Sanctioned countries are in no region. Data: add places here, with a
  test, then regenerate `demo/public/countries.json`. The ranker imports it.
- `tests/test_fetch_jobs.py`: tests with sample postings shaped like the real
  API responses. Keep them runnable without internet access.
- `.github/workflows/collect.yml`: daily, started at 10:37 UTC by the
  daily trigger (GitHub's schedule at 15:37 UTC is a fallback). First a
  once-a-day guard, then: read testers from D1, collect once, rank and
  email each tester, remember. It doesn't keep
  the job file (ADR 0004). It keeps only keyed hashes of sent job IDs in D1
  (ADR 0012), saved only after each email is sent. The log and summary must
  show counts only: never job details, keys, email addresses, profiles, or
  testers' countries. Don't start a `daily` run by hand to test it, because
  each run reads Himalayas and emails every tester. Use the `test email`
  mode instead: it reads no job source and emails only the maintainer.
- `daily/once_a_day.py`: the workflow's first job (ADR 0015), and the
  collect job's first step, for re-runs. Stops the run before any source
  is read if any run today (UTC), or an earlier attempt of this one,
  already started the `Collect jobs` step, even if it failed later. It
  finds the step by name: rename both together. Fails, and stops the run,
  if GitHub's API can't be read. A `schedule` (fallback) run that starts
  before `FALLBACK_TIME`, 15:37 UTC, is left over from the day before and
  stops at once; `workflow_dispatch` runs never do. Change the time in
  both places together. Tests in
  `tests/test_once_a_day.py` fake GitHub.
- `trigger/`: the `wfheaven-trigger` Worker (ADR 0015), separate from the
  demo. A Cron Trigger at 10:37 UTC calls GitHub's dispatch API for
  `collect.yml` in `daily` mode with the `GITHUB_TOKEN` secret, a
  fine-grained token the maintainer creates and sets. No routes. Logs
  GitHub's status, never the token. Never start it by hand to test: each
  start is a real daily run. Tests in `trigger/test/` fake GitHub. Docs:
  `docs/developer/daily-trigger.md`.
- `daily/daily_run.py`: the per-tester daily run (`prepare`, `send`), with
  `daily/d1.py`, a standard-library client for D1's HTTP API.
  `daily/add_tester.py` adds `profiles/gergely.yaml` to D1 as the
  maintainer; it asks for the email address, never takes it as an argument.
  Unsubscribe links are signed with `UNSUBSCRIBE_KEY` in the same way as
  `demo/src/tokens.ts`; a shared test vector keeps them equal.
- `tests/test_daily_run.py`: daily-run tests with a fake D1 on SQLite and
  the real migrations, and a mocked Resend.
- `mailer/send_email.py`: builds and sends the daily email with Resend's HTTP
  API. Standard library only. `--preview` writes the email to files instead.
  The unsubscribe footer is added only by the daily run.
- `samples/jobs-sample.json`: fictional jobs for test emails. Keep them
  clearly fake, with `example.com` links.
- `ranker/rank_jobs.py`: rule-based ranker, no AI (ADR 0005). Reads a job file
  and a profile, removes jobs that break the rules, scores the rest, and shows
  the top 10 with reasons, plus up to 5 near misses. Reads the profile with
  PyYAML. Keep the profile as data and ranking as a separate function.
- `requirements.txt`: the code's packages (PyYAML only). Add a package only
  when the standard library can't do the job well, explain why in the pull
  request, and install it in every workflow that needs it.
- `profiles/gergely.yaml`: the maintainer's profile, loaded into D1 with
  `daily/add_tester.py`. The repository is public, so it holds non-sensitive
  preferences only.
- `ranker/seen_jobs.py`: a file memory of picked jobs, for running the
  ranker locally. Stores hashes and dates only, never job data, and drops
  hashes after 60 days. The daily run uses D1 instead.
- `tests/test_rank_jobs.py`: ranker tests, including experience parsing.
- `tests/test_seen_jobs.py`: memory tests, including that no job data is
  stored and `--quiet` prints no job details.
- `tests/test_location_label.py`: location tests with real-world phrasings.
  When a wrong label shows up in an email, add the posting's wording here.
- `tests/test_ai_training.py`: tagging, the three `ai_training` modes, and
  the email section.
- `tests/test_send_email.py`: email tests. Always mock the HTTP call; never
  call Resend from tests.
- `profiler/cv_to_profile.py`: local prototype, never in the daily workflow
  (ADR 0010). Sends one CV from `private/` to the Claude API and writes a
  draft profile, remarks, and questions to `private/`. Default model
  `claude-sonnet-5-5`. Needs `requirements-profiler.txt` (the `anthropic`
  SDK, imported lazily). `profiler/compare_profiles.py` compares two
  profiles without AI.
- `profiler/prompt.json`: the CV prompt, JSON schema, model, and token
  limit, shared by the prototype and the demo Worker. Change the prompt here.
  `profiler/chat_prompt.json` is the follow-up chat's prompt (ADR 0014),
  read only by the Worker.
- `demo/`: the invite-only demo site (ADR 0011, ADR 0012), a Cloudflare
  Worker in TypeScript with static pages in `demo/public/`. The screens and
  copy follow the maintainer's approved mockups in `private/design/`: never
  commit those, and change no wording without asking. `src/access.ts` is the
  only place that reads `INVITE_REQUIRED`. Never store or log a CV, invite
  code, IP address, email address, or token. Tests in `demo/test/` fake D1,
  Claude, Turnstile, and Resend; never call them from tests. Sign-up,
  confirm, and unsubscribe are in `src/signup.ts`; the follow-up chat is
  in `src/chat.ts`. Never store or log a chat message: the conversation
  lives only in the browser (ADR 0014), and the CV is never sent again. `demo/.dev.vars` holds local secrets and is
  git-ignored. Docs: `docs/developer/demo-site.md`.
- `tests/test_cv_to_profile.py`: profiler tests with a fake client and the
  fictional `samples/cv-sample.txt`. Never call the API from tests.
- `tests/test_private_files.py`: no `.env`, `private/`, or CV file is tracked.
- `data/` and `private/` are not committed. Never read, print, or commit
  `.env` (the API key). Never commit a CV; `.githooks/pre-commit` blocks it
  once `git config core.hooksPath .githooks` is set.

## Next steps

WFHeaven was frozen as a portfolio project on 2026-12-09 (v1.0). The
invite-only demo stays live until 2027-03-31. New features are listed in the
roadmap's "What I'd build next", not planned. Keep the demo running: the
keys that expire before then are in the roadmap's "Keep the demo
running". On 2027-03-31 the demo must be switched off and every tester's
data deleted, as the privacy notice promises (nothing deletes confirmed
testers automatically): `docs/developer/demo-site.md`, "Switch the demo off".

Milestone 1 is built: ranking (ADR 0005), memory (now in D1, ADR 0012),
email (ADR 0007), and location labels (ADR 0003). Milestone 2's invite-only
demo at `wfheaven.app` is built and live: Phase 1 (CV upload and draft),
Phase 2 (sign-up and the per-tester daily run), and Phase 3 (the follow-up
chat, ADR 0014), all deployed on 2026-12-05. The maintainer is the first
tester. Plan: `docs/architecture/demo-plan.md`.

1. More invite links, if wanted: `npm run invite -- --remote`.
2. Check the near-miss location fix (PR #32) in the next daily emails. Every
   wrong location label becomes a test in `tests/test_location_label.py`.
3. Check the daily trigger after the late-fallback fix: each day's run
   starts from `workflow_dispatch` shortly after 10:37 UTC, and a
   `schedule` run that GitHub starts after midnight UTC stops.
4. Check the run summary after the place-table fix (PR #50) and the
   25-page limit: the `Unclear because` counts and `Himalayas queries cut
   off at the page limit`, which should be `0`.
5. Collect tester feedback, and tune the profile rules, the prompts, and the
   limits from it.

Never store a CV; testers' data lives in D1, never in the repository;
sent-job memory uses keyed hashes. Never set or read a key for the
maintainer: they set secrets with `wrangler secret put` and `gh secret set`
themselves.
