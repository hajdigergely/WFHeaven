# The daily collection didn't run on time

- **State:** Archived
- **Last updated:** 2026-12-06

Since [ADR 0015](../decisions/0015-trigger-the-daily-run.md), a Cloudflare
Cron Trigger starts the daily run, and GitHub's schedule is only a fallback.
A once-a-day guard now stops a second daily run, so you no longer need to
wait until 16:00 UTC or cancel a late run. If the run is missing, see
[The daily run didn't start](daily-run-didnt-start.md). The rest of this
article describes how it worked before.

## Issue

The [daily collection](../developer/daily-collection.md) run doesn't appear in
the run history at its scheduled time, 10:37 UTC. It may appear hours later,
or not at all that day.

## Environment

- Daily collection workflow, `.github/workflows/collect.yml`
- GitHub Actions scheduled runs

## Resolution

1. On GitHub, open the repository and click **Actions**, and then click
   **Daily collection**.
2. Check today's runs. Under each run name, GitHub shows how it started:
    - **Scheduled:** started by the schedule.
    - **Manually run by** followed by a username: started with the
      **Run workflow** button.
3. If a scheduled run for today is listed, wait for it to finish. A run that
   is queued or in progress still reads the job sources.
4. If no scheduled run has appeared, wait. Don't click **Run workflow** yet.
   GitHub can start a scheduled run hours late, and if it does after a manual
   run, Himalayas and Remote OK are read twice that day.
5. If no scheduled run has appeared by 16:00 UTC, click **Run workflow**.
   Keep **mode** set to `daily`, and then click the green **Run workflow**
   button.
6. If a scheduled run appears after your manual run, cancel it if it hasn't
   started yet: open the run and click **Cancel workflow**.
7. If runs are late most days, move the schedule to another time in
   `collect.yml`. Keep it outside 00:00 to 08:00 UTC, away from minute 00,
   and update every page that mentions the time.

## Cause

GitHub doesn't promise to start a scheduled run on time. When its servers are
busy, it [delays scheduled runs, and can drop some of them](https://docs.github.com/en/actions/writing-workflows/choosing-when-your-workflow-runs/events-that-trigger-workflows#schedule).
Delays are most likely at the start of each hour.

On 2026-12-04, the run scheduled for 06:17 UTC started over two hours late.
A manual run had already started before the scheduled run appeared, so
Himalayas was read twice that day. Himalayas allows one read a day
([job sources](../sources.md)). The schedule then moved to 10:37 UTC.
