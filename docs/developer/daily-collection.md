# Daily collection

A GitHub Actions workflow collects jobs once a day, ranks them for each
tester of the [demo](demo-site.md), and sends each one a
[daily email](daily-email.md). It checks that every job source still works,
and it [remembers which jobs each tester got](remember-picks.md) so no pick
repeats. It doesn't keep the jobs it collects
([ADR 0004](../decisions/0004-daily-collection-without-storage.md)). It keeps
only keyed hashes of picked job IDs, in D1
([ADR 0012](../decisions/0012-demo-privacy.md)). The maintainer is a tester
too, with the `maintainer` role
([ADR 0013](../decisions/0013-email-links-and-the-tester-run.md#the-daily-run)).

The workflow is defined in `.github/workflows/collect.yml`, and the per-tester
steps in `daily/daily_run.py`. Its steps:

1. Install PyYAML from `requirements.txt`.
2. **Read testers** (`daily_run.py prepare`): delete unconfirmed sign-ups
   older than 7 days and sent-job hashes older than 60 days, read the active
   testers from D1, and check each profile with the ranking rules. It writes
   three files to the runner's temporary folder:
    - `testers.json`: each tester's ID, email address, role, and profile
    - `countries.txt`: the Himalayas country queries. At least one country
      of every tester, picked so the fewest queries cover everyone, then
      their other countries, most shared first, up to 10
    - `hide_ai_training.txt`: `true` only if every tester's `ai_training`
      is `hide`
3. **Collect jobs** once, with `--include-restricted`, so jobs limited to
   some countries reach the ranker, one `--himalayas-country` per line of
   `countries.txt` ([ADR 0008](../decisions/0008-himalayas-country-query.md)),
   and `--himalayas-hide-ai-training` if the file says `true`
   ([ADR 0009](../decisions/0009-tag-ai-training-gigs.md)).
4. **Rank and email each tester** (`daily_run.py send`). For each tester:
   read their sent-job hashes, rank the jobs against their profile, send
   the email with their unsubscribe link, and only if it was sent, save
   keyed hashes of the picks. A failed email doesn't stop the others. The
   step fails at the end if any email failed.
5. Write the summary and fail the run if a source failed.

## When it runs

Every day at 10:37 UTC. The time follows the [source rules](../sources.md):

- Himalayas and Remote OK may be read at most once a day.
- Jobicy must not be read at minute 00.

GitHub can start a scheduled run late, or drop it, when its servers are busy.
The busiest times are the top of each hour and, in practice, the early
morning in UTC: the first run, scheduled for 06:17 UTC, started over two hours
late. The time is outside 00:00 to 08:00 UTC and away from the top of the hour
to make delays less likely. If a run is late, see
[The daily collection didn't run on time](../kb/daily-collection-late.md).

## Check a run

1. On GitHub, open the repository and click **Actions**.
2. In the list of workflows, click **Daily collection**.
3. Click a run. The summary shows:
    - how many postings each source returned. Himalayas has a row for the
      worldwide query and one for each country query, numbered:
      `Himalayas (country query 1)`. The country isn't named, because it
      comes from testers' profiles.
    - how many jobs were kept after filtering, and how many of them are
      labelled `worldwide`, `restricted`, and `unclear`, and how many are
      tagged as AI-training gigs
    - how many testers there were, how many emails were sent, skipped
      because an earlier run already emailed that tester the same day, and
      failed, how many picks were sent in all, and how many emails were
      sent but their picks couldn't be saved
    - why jobs weren't picked: how many jobs each rule removed, such as
      `location not open to you` or `senior title`, added up over all
      testers

The **Collect jobs** step's log also shows how each source's postings were
labelled, for example
`[himalayas] fetched 120 postings (worldwide 40, restricted 50, unclear 30)`.

The summary shows counts only. Logs and summaries of a public repository are
public, so they never contain job details, keys, email addresses, profiles,
or testers' countries.

## When a run fails

A run fails when a source fails or returns no postings (a Himalayas country
query only when it fails, because a day without such jobs is normal), when
D1 can't be read, or when any tester's email can't be sent. A tester whose
stored profile breaks the ranking rules gets no email; the **Read testers**
step counts them as `Profiles skipped`. GitHub then emails the
person who last changed the schedule in `collect.yml`.

If an email isn't sent, that tester's picks aren't remembered, so the next
run can pick them again. If an email is sent but saving its picks fails,
the summary counts it as **Sent but not remembered**, and those jobs may
come again.

To find the cause:

- For a source problem, follow
  [A job source returns no jobs](../kb/source-returns-no-jobs.md).
- For an email problem, see [When sending fails](daily-email.md#when-sending-fails).

## Run it by hand

1. Click **Actions**, and then click **Daily collection**.
2. Click **Run workflow**.
3. Under **mode**, choose one:
    - `daily`: the full run. Collects, ranks, emails every tester, and
      remembers the picks.
    - `test email`: sends a test email built from fictional sample jobs, to
      the maintainer only. It reads no job source and doesn't change the
      memory. See [Send a test email](daily-email.md#send-a-test-email).
4. Click the green **Run workflow** button.

A `daily` run reads Himalayas again, emails every tester, and adds the
picks to the memory. Use it
only if no scheduled run has appeared by 16:00 UTC, or to rerun after that
day's scheduled run failed and you fixed the cause. Running the collector on
your computer reads Himalayas too. While you work on the code, run the tests
or a `test email` run instead: neither reads a job source.

## If the schedule stops

GitHub turns off scheduled workflows in a public repository after 60 days with
no activity in the repository. To turn it back on, open **Actions**, click
**Daily collection**, and click **Enable workflow**.
