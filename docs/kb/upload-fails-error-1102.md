# An upload fails with error 1102

- **State:** Not validated
- **Last updated:** 2026-12-05

## Issue

A tester uploads a CV on `wfheaven.app` and sees "Something went wrong. Try
again in a minute." In the Cloudflare dashboard, the Worker's log shows the
request ended with error 1102, `Worker exceeded resource limits`.

## Environment

- The demo site's upload, `POST /api/draft`
  ([Demo site](../developer/demo-site.md))
- The Cloudflare Workers Free plan, which allows 10 ms of CPU time per
  request

## Resolution

1. Ask the tester to upload the CV again. The next upload usually works.
2. If the tester's invite link says it has no CVs left, create a new invite
   link for them, as in
   [Create invite links](../developer/demo-site.md#create-invite-links).
3. In the Cloudflare dashboard, open the `wfheaven-demo` Worker and check
   how many requests ended in errors.
4. If uploads fail with error 1102 more than once a week, move the account to
   the Workers Paid plan, USD 5 a month, which allows much more CPU time.

## Cause

An upload uses about 7 ms of CPU time, but the first upload after a
deploy, a cold start, used 16 to 18 ms on the live site. Cloudflare doesn't
stop every request that goes over 10 ms, but it can. Time spent
waiting for Claude doesn't count. A chat message uses 2 to 5 ms, so it's
unlikely to hit the limit
([Deploy Phase 3](../developer/demo-site.md#deploy-phase-3)).

The upload is counted before Claude is called. When Cloudflare stops the
Worker, the count isn't given back, so the failed upload uses one of the
invite link's CVs.
