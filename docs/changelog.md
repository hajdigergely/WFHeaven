# Changelog

All notable changes are listed here, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## 1.0.1 - 2026-12-17

### Fixed

- SEO: set `site_url` so the sitemap lists all pages; add Search Console
  verification.
- Moved Search Console verification to the owner's personal account.
- SEO: unique titles and meta descriptions for the case study, a KB article
  and the decisions index; KB template removed from the published site; logo
  link text fixed.
- SEO: a page title that already names WFHeaven no longer ends with the
  site name a second time.
- The demo at `wfheaven.app` sends `X-Robots-Tag: noindex, nofollow` with
  every response, so search engines don't index invite or email link pages.
- Accessibility: the search dialog has a name, the footer text has enough
  contrast, and links in page text are underlined. The case study's
  screenshots have a width and height and load only when scrolled to.
- SEO: Article structured data and a visible byline on the case study, with
  full ISO 8601 dates and times.
- The case study gets an SEO lesson in "What I learned" and a line on the
  v1.0.1 SEO patch under Results.

## 1.0.0 - 2026-12-09

The first release, and the last planned one: WFHeaven is frozen as a
portfolio project. It's a daily job email for remote jobs that checks where
each job can really be done from, with an invite-only demo at
`wfheaven.app` where testers upload a CV, tune a profile with Claude, and
sign up. Built from 2026-12-03 to 2026-12-09 in 55 reviewed pull requests,
with 457 tests and 15 decision records. The demo stays live until
2027-03-31.

### Changed

- WFHeaven is frozen as a portfolio project. The README, the home page,
  and the roadmap say so. The open items in the roadmap are now
  [What I'd build next](roadmap.md#what-id-build-next), and
  [Keep the demo running](roadmap.md#keep-the-demo-running) lists the keys
  that expire before 2027-03-31, and the switch-off on that day. The Demo
  site page says how to
  [switch the demo off](developer/demo-site.md#switch-the-demo-off).
- A fallback run, started by GitHub's 15:37 UTC schedule, that starts
  before 15:37 UTC is left over from the day before, so the guard stops it
  before it reads any job source. On 2026-12-08 and 2026-12-09, GitHub
  started the fallback after midnight UTC, and it took the new day's run
  from the trigger. ADR 0015 and the knowledge base article
  [The daily run didn't start](kb/daily-run-didnt-start.md) are updated.
- The daily trigger is deployed. Since 2026-12-08, it starts the daily
  run at 10:37 UTC.
- Himalayas queries read up to 25 pages, 500 postings, instead of 10. On
  2026-12-06 and 2026-12-07, four of six country queries stopped at the
  old limit while their jobs were still recent. A query that still reaches
  the limit is logged, the output file lists it in `cut_off`, and the run
  summary counts it. That's at most 275 Himalayas requests a day.
- In a list of places, such as Himalayas' `locationRestrictions`, a name
  WFHeaven doesn't know no longer makes the job `unclear`. The job is
  `restricted` to the known places, and it's open to a tester only if the
  list names each of their countries. For anyone else it stays `unclear`.
  The log and the run summary count these jobs. ADR 0003 is revised.
- New regions: Africa, North Africa, Sub-Saharan Africa, Oceania, the
  Caribbean, Central America, and South America. `South America` and
  `Central America` used to count as all of Latin America. Sanctioned
  countries, such as Russia and Iran, are in no region.
- The demo Worker's `wrangler.jsonc` sets `workers_dev` and
  `preview_urls` to `false`, so a deploy can't open a `workers.dev` address
  for it. The Daily trigger page and the knowledge base article
  [The daily run didn't start](kb/daily-run-didnt-start.md) add the
  `workers.dev` subdomain that a Cron Trigger needs, and error 10063.
- The workflows use the current major versions of their GitHub actions,
  which run on Node.js 24: `actions/checkout` v7, `actions/setup-python`
  v7, `actions/setup-node` v7, `actions/upload-pages-artifact` v5,
  `actions/deploy-pages` v5, and `markdownlint-cli2-action` v25. GitHub had
  warned that Node.js 20 actions are deprecated.
- ADR 0008 (the Himalayas country query) and ADR 0013 (email links and the
  per-tester run) are accepted, after the 2026-12-06 run reached 4 testers
  with no failed email and every country query returned postings. The
  roadmap adds reading more pages per country query.
- The roadmap has the trigger token's expiry date, 2027-12-06.
- The once-a-day guard is stricter: any run that started **Collect jobs**
  that day blocks every other daily run, even if it failed later, and
  re-runs are checked too. Before, only a run that succeeded counted.
- ADR 0015 is accepted and built. A new Worker, `wfheaven-trigger` in
  `trigger/`, starts the daily run at 10:37 UTC with a Cloudflare Cron
  Trigger and GitHub's dispatch API. GitHub's schedule moves to 15:37 UTC
  as a fallback. The workflow's new first job, a once-a-day guard
  (`daily/once_a_day.py`), stops a daily run before it reads any source if
  one already succeeded that day. Test-email runs are now named **Test
  email**. A new developer page,
  [Daily trigger](developer/daily-trigger.md), and a knowledge base
  article, [The daily run didn't start](kb/daily-run-didnt-start.md),
  replace the archived article on late runs.

- ADR 0011 (hosting the demo on Cloudflare) is accepted. The architecture
  overview and the Demo site page describe Phases 1 to 3 as live, and the
  roadmap adds editing a profile after sign-up.
- The front pages describe what works today: the home page, the README,
  and How matching works now cover the invite-only demo, the chat, sign-up,
  and per-tester picks. How WFHeaven was built gains Step 15, the demo site.
  A new knowledge base article covers uploads that fail with error 1102.
- The roadmap: Phase 2's deploy is ticked (live since 2026-12-05, with the
  maintainer as the first tester), and a duplicate CV-upload item is
  removed. CLAUDE.md's next steps now start from all three demo phases
  being live.
- ADR 0012 (the demo's personal data) and ADR 0014 (the follow-up chat) are
  accepted. ADR 0013 stays proposed until the first daily run for testers.
- Phase 3 of the demo is live since 2026-12-05. A chat message uses 2 to
  5 ms of CPU time, measured with `wrangler tail`.
- Phase 3 of the demo: a **Tune your profile** chat on the feedback screen.
  Claude asks its questions one at a time, with suggested answers; each
  answer updates the character sheet, with a **Sheet updated** note and
  Undo. Each draft allows 20 messages. The conversation stays in the
  browser; the Worker stores only a message count, and Claude Haiku 5.5
  answers, from `profiler/chat_prompt.json`
  ([ADR 0014](decisions/0014-follow-up-chat.md)).
- The character sheet tags a target role with a weight of 1 or 2 as
  `fallback`.
- Phase 2 of the demo: after the profile, testers choose their countries,
  AI-training gigs, and a minimum salary, and sign up for the daily email
  with double opt-in. The confirmation link opens a page with a button, and
  every email has a one-click link that unsubscribes and deletes the
  tester's data ([ADR 0013](decisions/0013-email-links-and-the-tester-run.md)).
- The daily run reads testers from D1, collects once, ranks per tester, and
  sends one email each from `picks@wfheaven.app`, with an unsubscribe footer
  and headers. The memory of sent jobs moved from the Actions cache to D1,
  as keyed hashes; ADR 0006 is superseded. `WFHEAVEN_TO_EMAIL` is retired:
  the maintainer is a tester, added with `daily/add_tester.py`.
- The collector takes `--himalayas-country` more than once, numbers the
  country queries in its output instead of naming them, and sends
  `HIMALAYAS_API_KEY` when it's set.
- Remote OK's general terms were reviewed. Its jobs now show factual fields
  only, with no text quoted from the description
  ([Job sources](sources.md#remote-ok)).
- The privacy notice quotes the sign-up box's approved wording, and says
  how confirmation works.
- The demo site's Phase 1 is live at `wfheaven.app` since 2026-12-05, with
  its database ID and Turnstile site key in `demo/wrangler.jsonc`. The deploy
  steps now cover creating the Anthropic key in the current Console and where
  to find the Turnstile secret key, and warn to paste a secret only at the
  `wrangler secret put` prompt.
- The roadmap: Phase 1 of the demo is ticked as built, with deploying it as
  the next step. Milestone 3 is now about going public, from the
  `INVITE_REQUIRED` switch to a public privacy notice. New sections list
  portfolio work and follow-ups, such as the late scheduled runs.
- The CV prompt, its JSON schema, and the model are now in
  `profiler/prompt.json`, which the prototype and the demo Worker share. The
  answer now also has a headline and a level, for the character sheet.
- The privacy page is now a notice for the demo's testers: what's stored,
  who processes it, the consent texts, and how to unsubscribe and delete
  your data.
- The architecture overview's planned design and stack now describe the
  Cloudflare demo, instead of FastAPI and Supabase.
- The README is now a short front page: a pitch, what runs today, a sample
  daily email built from fictional jobs, and an architecture diagram.
- Tests run on Python 3.12 and 3.14, and fail if a network response is left
  open.
- The daily run collects with `--include-restricted`, so the ranker sees jobs
  limited to some countries and decides with `can_work_from`.
- Today's picks are remembered only after the daily email is sent. The ranker
  now only reads the memory, and `ranker/seen_jobs.py` adds the picks.
- Daily collection now also ranks the jobs and remembers the picks, showing
  only counts in the run summary (ADR 0006). It installs `requirements.txt`.
- Daily collection now runs at 10:37 UTC instead of 06:17 UTC, because the
  first scheduled run started over two hours late.

### Added

- Screenshots of the demo, from the live site and the local preview with a
  fictional CV, in the README and in
  [How WFHeaven was built](how-it-was-built.md), which also gets a Results
  section. The README's introduction has the numbers as of December 9. [Contributing](contributing.md) says how to
  update them.
- The daily run shows why jobs are labelled `unclear`: the collector's log
  counts, for each source, which labeller rule made its postings unclear,
  and the run summary adds a table for the jobs kept. Rule names and
  numbers only. Each job in the job file keeps its rule in
  `unclear_reason`.
- [ADR 0015](decisions/0015-trigger-the-daily-run.md), Proposed: start the
  daily run from a Cloudflare Cron Trigger instead of GitHub's schedule, which
  was late or missing three days in a row.
- The daily run shows why jobs weren't picked: the summary counts how many
  jobs each rule removed, added up over all testers, and the collector's
  log shows how each source's postings were labelled. Numbers only.
- The demo site, Phase 1, in `demo/`: a Cloudflare Worker with the approved
  landing and feedback screens. Personal invite links, CV upload with a bot
  check, and Claude's draft profile, remarks, and questions on a character
  sheet. Limits of 3 CVs per code and 30 a day, one `INVITE_REQUIRED` switch
  for going public, tests, and a CI job. Not deployed yet
  ([Demo site](developer/demo-site.md)).
- A plan for the invite-only demo at `wfheaven.app`: hosting on Cloudflare
  (ADR 0011), personal data kept to a minimum (ADR 0012), limits on cost and
  abuse, the steps to verify the email domain, the daily run per tester, and
  three phases ([Demo site plan](architecture/demo-plan.md)).
- A public page, [How WFHeaven was built](how-it-was-built.md), tells the
  project's 14 build steps and the decisions behind them, linked from the
  README and the home page.

- A local prototype drafts a profile from a CV with the Claude API
  (`profiler/cv_to_profile.py`, ADR 0010): one call per CV, with remarks,
  3 to 5 clarifying questions, a check against the profile rules, and a
  comparison with a hand-made profile. CVs and results stay in the
  git-ignored `private/` folder.
- A pre-commit hook (`.githooks/pre-commit`) and a test block `.env` files,
  anything in `private/`, and `.pdf`, `.doc`, and `.docx` files from commits.

- AI-training gigs are tagged (`is_ai_training`) by company and title words,
  and the profile's new `ai_training` setting decides: `hide`, `separate`
  (own email section, up to three), or `mixed` (ranked with everything,
  tagged). micro1 and Alignerr moved out of `exclude_companies` (ADR 0009).

- The daily run also reads Himalayas jobs restricted to a list of countries
  that includes Taiwan, so jobs open in Hungary, Japan, and Taiwan can reach
  the ranker (ADR 0008). The collector has a new `--himalayas-country`
  option, and the run summary a new Himalayas row.

- Location labelling with rules (ADR 0003): every job gets a scope, allowed
  countries and regions, a timezone requirement, and the sentence used as
  evidence. Restrictions in the description win over the source's field.
  Every sentence is read. Negations, exceptions, preferences, and sentences
  that disagree make a job `unclear`, never a pass.
- Sub-regions such as Southeast Asia and Western Europe, which cover only
  their own countries, major cities, and Greater China.
- Source location fields follow the same rules as the description: unknown
  places make a job `unclear`, and `Remote` is never a place. A description
  may narrow the source's places but not widen them. `unclear` jobs never
  carry places.
- `can_work_from` in the profile, replacing `worldwide_only`. A job passes if
  it's worldwide or open in every listed country, directly or through a region.
- Email: a `Location` line and a `Watch out` line for timezone requirements
  on each pick, and a "Worth checking" section for up to three jobs with an
  unclear location.
- Remote OK as a third job source. Apply links go to the job's page on Remote
  OK, and the email credits `Remote OK` as the source.
- Daily email with Resend: picks and near misses, in HTML and plain text, sent
  every day even with no picks (ADR 0007).
- `test email` mode on the manual **Run workflow** button, using fictional
  sample jobs in `samples/jobs-sample.json`.
- Memory of picked jobs: SHA-256 hashes of picked job IDs, kept for 60 days in
  the GitHub Actions cache, so the daily list never repeats a job (ADR 0006).
- Ranker options `--seen`, `--quiet`, and `--today`.
- Rule-based ranker that scores collected jobs against a profile file and
  shows the top 10 with the reasons for each score (ADR 0005). It also lists
  near misses: jobs that matched skills but no target title.
- `requirements.txt` with PyYAML, which the ranker uses to read the profile.
- Profile file `profiles/gergely.yaml` with target titles, skills, languages,
  exclusions, and experience and salary limits.
- Knowledge base article: the daily collection didn't run on time.
- Roadmap: findings from the first live run.
- Daily collection: a scheduled workflow runs the collector every day and
  fails if a job source stops working. The jobs aren't kept yet (ADR 0004).
- Collector script that fetches worldwide jobs from Himalayas and Jobicy,
  with tests and a guide to running it.
- Tests run automatically on every pull request.
- Job sources page: Himalayas and Jobicy chosen, with their terms and the
  sources that were rejected.
- Documentation site with architecture overview, decision records, knowledge
  base, privacy draft, and contributing guide.
- Style, formatting, link, and build checks on every pull request.

### Fixed

- Most Himalayas country-query jobs were `unclear` because their list of
  countries named one the place table didn't know: 619 of 663 on the
  2026-12-07 run. `collector/places.py` now has every country and territory
  in ISO 3166-1, plus Kosovo, each with its United Nations sub-region and
  the other names postings use, such as `Korea, Republic of` and `Türkiye`.
  Accented names such as `Réunion` are no longer split into broken words.
  The sign-up page offers the same, longer country list.
- Benefit text no longer makes a job `unclear`. A sentence such as `In
  certain countries medical, dental and vision is fully covered` was read as
  a location rule that names no place. Now a benefit sentence counts only
  if it also says who may apply or where they live. Four Jobicy postings on
  2026-12-06 had this sentence.
- A second daily run on the same day no longer fails. On 2026-12-05, a
  daily run started by hand emailed the maintainer, and the late scheduled
  run then failed when Resend refused the same tester-and-date key with
  `409 invalid_idempotent_request`. That answer now means "already emailed
  today": the tester is skipped and counted, and the run doesn't fail.
- A job whose location is unclear can no longer appear among the near
  misses. Before, a job with no target title was excluded as `no target
  title` before the location rule ran.
- The location labeller reads the job title too. A title that names a place,
  such as `Project Manager - India (Gift City)`, makes a job the board lists
  as worldwide `unclear`.

- The collector and the mailer close error responses from the network. Python
  3.14 warned about them, which failed a test.
