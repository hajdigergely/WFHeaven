# Daily collection

A GitHub Actions workflow runs the [collector](run-the-collector.md) and the
[ranker](rank-jobs.md) once a day and sends the [daily email](daily-email.md).
It checks that every job source still works, and it
[remembers which jobs were picked](remember-picks.md) so no pick repeats. It doesn't keep the jobs it collects
([ADR 0004](../decisions/0004-daily-collection-without-storage.md)). It keeps
only hashes of picked job IDs
([ADR 0006](../decisions/0006-remember-picks-in-actions-cache.md)).

The workflow is defined in `.github/workflows/collect.yml`. Its steps:

1. Install PyYAML from `requirements.txt`.
2. Restore the memory of picked jobs from the Actions cache.
3. Collect today's jobs with `--include-restricted`, so jobs limited to some
   countries reach the ranker, which checks them against `can_work_from`, and
   with `--himalayas-country Taiwan`, so Himalayas jobs restricted to a list of
   countries are read too
   ([ADR 0008](../decisions/0008-himalayas-country-query.md)). If the
   profile's `ai_training` is `hide`, it adds `--himalayas-hide-ai-training`
   ([ADR 0009](../decisions/0009-tag-ai-training-gigs.md)).
4. Rank them with `--quiet`, so the log shows counts only.
5. Send the email with Resend.
6. Add today's picks to the memory and save it, only if the email was sent.
7. Write the summary and fail the run if a source failed.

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
    - how many postings each source returned. Himalayas has two rows: the
      worldwide query, and `Himalayas (restricted, incl. Taiwan)`.
    - how many jobs were kept after filtering, and how many of them are
      labelled `worldwide`, `restricted`, and `unclear`, and how many are
      tagged as AI-training gigs
    - how many picks, jobs worth checking, AI-training gigs, and near misses
      the ranker found
    - how many jobs were skipped because they were already picked
    - how many picked jobs the memory holds
    - whether the email was sent

The summary shows counts only. Logs and summaries of a public repository are
public, so they never contain job details, the API key, or the email address.

## When a run fails

A run fails when a source fails or returns no postings (the Himalayas country
query only when it fails, because a day without such jobs is normal), when ranking fails,
for example because the profile file has a mistake, or when the email can't be
sent. GitHub then emails the
person who last changed the schedule in `collect.yml`.

If ranking or sending fails, today's picks aren't remembered, so the next run
can pick them again.

To find the cause:

- For a source problem, follow
  [A job source returns no jobs](../kb/source-returns-no-jobs.md).
- For an email problem, see [When sending fails](daily-email.md#when-sending-fails).

## Run it by hand

1. Click **Actions**, and then click **Daily collection**.
2. Click **Run workflow**.
3. Under **mode**, choose one:
    - `daily`: the full run. Collects, ranks, emails, and remembers the picks.
    - `test email`: sends a test email built from fictional sample jobs. It
      reads no job source and doesn't change the memory. See
      [Send a test email](daily-email.md#send-a-test-email).
4. Click the green **Run workflow** button.

A `daily` run reads Himalayas again and adds its picks to the memory. Use it
only if no scheduled run has appeared by 16:00 UTC, or to rerun after that
day's scheduled run failed and you fixed the cause. Running the collector on
your computer reads Himalayas too. While you work on the code, run the tests
or a `test email` run instead: neither reads a job source.

## If the schedule stops

GitHub turns off scheduled workflows in a public repository after 60 days with
no activity in the repository. To turn it back on, open **Actions**, click
**Daily collection**, and click **Enable workflow**.
