# The daily run didn't start

- **State:** Not validated
- **Last updated:** 2026-12-09

## Issue

Testers didn't get the daily email. On GitHub, **Actions** > **Daily
collection** shows no run for today that started around 10:37 UTC.

## Environment

- The [daily trigger](../developer/daily-trigger.md), the
  `wfheaven-trigger` Worker on Cloudflare, with its Cron Trigger at
  10:37 UTC
- The [daily collection](../developer/daily-collection.md) workflow,
  `.github/workflows/collect.yml`, with its fallback schedule at 15:37 UTC
  and its once-a-day guard

## Resolution

1. On GitHub, click **Actions**, and then click **Daily collection**.
   Check today's runs:
    - If a run named **Daily collection** is queued or in progress, wait
      for it to finish.
    - A run started by `schedule` before 15:37 UTC, whose summary says
      `This fallback run started late`, is yesterday's fallback, which
      GitHub started after midnight UTC. It stopped before reading any job
      source, as it should. It isn't today's run, so go on.
    - If one succeeded today, the run did start. For a missing email, see
      [When sending fails](../developer/daily-email.md#when-sending-fails).
    - If one failed, open it. If its **Collect jobs** step ran, the job
      sources were read, and the guard stops any other daily run today. Fix
      the cause; tomorrow's run sends the jobs this run didn't. If it
      failed before **Collect jobs**, fix the cause and go on to step 4.
2. In the Cloudflare dashboard, open **Workers & Pages** >
   `wfheaven-trigger` > **Logs**, and find today's 10:37 UTC invocation.
3. Match its log line:
    - `GitHub answered HTTP 401, "Bad credentials"`: the token has
      expired or was deleted. Follow
      [Renew the token](../developer/daily-trigger.md#renew-the-token).
    - `GitHub answered HTTP 403` or `HTTP 404`: the token can't start the
      workflow. Check that it covers `hajdigergely/WFHeaven` and has
      **Actions: Read and write**, as in
      [Create the GitHub token](../developer/daily-trigger.md#create-the-github-token).
    - `the GITHUB_TOKEN secret isn't set`: in `trigger/`, run
      `npx wrangler secret put GITHUB_TOKEN`.
    - `GitHub answered HTTP 5xx` twice, or `the request failed`: GitHub
      had a problem. Nothing to fix.
    - `Daily run started: GitHub answered HTTP 204.`: GitHub accepted the
      run. Check [GitHub's status page](https://www.githubstatus.com/) for
      problems with Actions.
    - No invocation at 10:37 UTC: run `npx wrangler deploy` in `trigger/`,
      and check that it prints the schedule `37 10 * * *`. If it says
      `You need a workers.dev subdomain` (error 10063), Cloudflare uploaded
      the Worker without its schedule. Create the subdomain, as in
      [Deploy the Worker](../developer/daily-trigger.md#deploy-the-worker),
      and deploy again.
4. Start today's run. Either wait for the fallback schedule at 15:37 UTC,
   which GitHub may start hours late, or click **Run workflow**, keep
   **mode** set to `daily`, and click the green **Run workflow** button.
   Starting it by hand is safe: once a run reaches **Collect jobs**, the
   guard stops every other daily run that day before it reads a job source.

## Cause

GitHub starts scheduled runs when it has capacity: on 2026-12-04 and
2026-12-05 the schedule ran 4 and 8 hours late, and on 2026-12-06 it hadn't
started by 14:38 UTC. Since
[ADR 0015](../decisions/0015-trigger-the-daily-run.md), a Cloudflare Cron
Trigger starts the run instead, through GitHub's API, so a missing run now
usually means the Worker's call failed, most often because of the token.

On 2026-12-07, the first day of the trigger, no run started: the Worker
had been deployed without its schedule, because the Cloudflare account had
no `workers.dev` subdomain (error 10063).

On 2026-12-08 and 2026-12-09, the opposite happened: GitHub started the
previous day's 15:37 UTC fallback after midnight UTC, at 04:36 and 01:27.
The guard counts runs by UTC day, so each late run collected and emailed
as the new day's run, and the guard then stopped the trigger's on-time run
at 10:37 UTC. Testers got their email early in the morning. Since
2026-12-09, a fallback run that starts before 15:37 UTC stops before it
reads any job source, so the trigger's run is today's run again. If GitHub
starts the fallback after midnight on a day the trigger failed, that day
has no run: click **Run workflow**, as in step 4.
