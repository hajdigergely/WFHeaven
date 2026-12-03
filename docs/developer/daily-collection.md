# Daily collection

A GitHub Actions workflow runs the [collector](run-the-collector.md) once a
day. For now, it checks that every job source still works. It doesn't keep the
jobs it collects ([ADR 0004](../decisions/0004-daily-collection-without-storage.md)).

The workflow is defined in `.github/workflows/collect.yml`.

## When it runs

Every day at 06:17 UTC. The time follows the [source rules](../sources.md):

- Himalayas may be read at most once a day.
- Jobicy must not be read at minute 00.

GitHub may start a scheduled run a few minutes late when its servers are busy.

## Check a run

1. On GitHub, open the repository and click **Actions**.
2. In the list of workflows, click **Daily collection**.
3. Click a run. The summary shows how many postings each source returned and
   how many jobs were kept after filtering.

The summary shows counts only. Logs and summaries of a public repository are
public, so they never contain job details.

## When a run fails

A run fails when a source fails or returns no postings. GitHub then emails the
person who last changed the schedule in `collect.yml`.

To find the cause, follow
[A job source returns no jobs](../kb/source-returns-no-jobs.md).

## Run it by hand

1. Click **Actions**, and then click **Daily collection**.
2. Click **Run workflow**, and then click the green **Run workflow** button.

A manual run reads Himalayas again, so use it only when that day's scheduled
run failed. Running the collector on your computer reads Himalayas too. While
you work on the collector, run the tests instead: they don't use the internet.

## If the schedule stops

GitHub turns off scheduled workflows in a public repository after 60 days with
no activity in the repository. To turn it back on, open **Actions**, click
**Daily collection**, and click **Enable workflow**.
