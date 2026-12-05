# Demo site

The invite-only demo at `wfheaven.app` is a Cloudflare Worker with static
pages, in the `demo/` folder
([ADR 0011](../decisions/0011-host-the-demo-on-cloudflare.md)). Phase 1 is
live since 2026-12-05: a tester opens a personal invite link, uploads a CV, and gets Claude's
draft profile, remarks, and questions. Email sign-up comes in Phase 2
([Demo site plan](../architecture/demo-plan.md#phases)).

## What's in the folder

| Path | What it does |
| --- | --- |
| `public/` | The two screens, in one page: landing and upload, then feedback with the character sheet. Plain HTML, CSS, and JavaScript, with self-hosted fonts and security headers in `_headers`. |
| `src/index.ts` | The Worker: answers `/api/*`, and serves `public/` for everything else |
| `src/access.ts` | Who may upload, and how many. The only place that reads `INVITE_REQUIRED`. |
| `src/claude.ts` | The call to Claude, with the prompt in `profiler/prompt.json` |
| `src/cv.ts`, `src/docx.ts` | Turn the upload into a content block: a PDF as a document, a `.docx` or `.txt` file as text |
| `src/turnstile.ts` | Checks the bot-check token with Cloudflare |
| `migrations/` | The D1 tables: invite codes and upload counters |
| `scripts/create-invites.ts` | Creates invite codes and prints the links |
| `test/` | Tests, with fakes for D1, Claude, and Turnstile |

The prompt, the JSON schema, the model, and the token limit are in
`profiler/prompt.json`, which the
[CV prototype](cv-to-profile.md) reads too. Both always ask Claude the same
thing.

## How a CV is handled

The Worker answers two requests:

- `POST /api/access` with `{"invite": "CODE"}`: whether the page shows the
  upload card. It's a POST, so the code stays out of the request address,
  which Cloudflare's logs record.
- `POST /api/draft`: the CV, the consent box, the invite code, and the
  Turnstile token, as a form.

For each upload, `/api/draft` checks, in this order, and stops at the first
problem:

1. The demo is open (`DEMO_OPEN`), and every secret is set.
2. The consent box is ticked.
3. Turnstile's token is valid.
4. The file is a PDF, `.docx`, or `.txt` file of at most 5 MB, and has text.
5. The limits: 30 CVs a day in total, and 3 per invite code. Each counter
    goes up in one database statement that fails at its limit, so two
    uploads at once can't pass it.

Only then does it call Claude. If the call fails before Claude answers, the
upload is given back. A refusal keeps it counted.

The CV is read into the request's memory, sent to Claude, and dropped when
the request ends. Nothing writes it to D1, a file, or a log. The log has one
line per upload, with counts and an error code only:

```json
{"event":"draft","ok":true,"mode":"invite","ms":1661}
```

## Settings

In `wrangler.jsonc`, under `vars`:

| Setting | Default | What it does |
| --- | --- | --- |
| `INVITE_REQUIRED` | `true` | `true`: an invite code is needed. Anything but exactly `false` keeps the check on. See [Going public](#going-public). |
| `DEMO_OPEN` | `true` | `false` closes uploads, without a deploy |
| `CVS_PER_CODE` | `3` | CVs per invite code |
| `CVS_PER_DAY` | `30` | CVs a day, across all codes |
| `CVS_PER_IP` | `3` | CVs a day per visitor, only when `INVITE_REQUIRED` is `false` |
| `MAX_UPLOAD_BYTES` | `5242880` | 5 MB |
| `MOCK_CLAUDE` | `false` | `true` returns a fictional draft instead of calling Claude |
| `TURNSTILE_SITE_KEY` | empty | Turnstile's public site key. Empty keeps the demo closed. |

Secrets, set with `npx wrangler secret put NAME`, never in a file in git:

| Secret | What it is |
| --- | --- |
| `ANTHROPIC_API_KEY` | A key from the `wfheaven-demo` workspace, which has a USD 5 monthly spend limit |
| `TURNSTILE_SECRET_KEY` | The Turnstile widget's secret key |
| `IP_HASH_KEY` | Only when `INVITE_REQUIRED` is `false`: a random string for the per-visitor counter |

If a secret is missing, the demo stays closed instead of running without it.

## Preview the site locally

You need Node.js. No Cloudflare account, API key, or internet connection to
Claude is needed: the preview uses a fictional draft and Turnstile's test
keys.

1. Install the packages and copy the local settings:

    ```bash
    cd demo
    npm install
    cp .dev.vars.example .dev.vars
    ```

2. Create the local database and an invite link:

    ```bash
    npm run db:local
    npm run invite -- --local
    ```

3. Start the preview, and open the link the script printed:

    ```bash
    npm run dev
    ```

The Turnstile box shows a "For testing only" label: that's the test key, and
it always passes.

To try real Claude locally, set `MOCK_CLAUDE=false` in `.dev.vars`, and
paste the demo workspace's key after `ANTHROPIC_API_KEY=` yourself. Git
ignores `.dev.vars`, and the pre-commit hook blocks it. Each upload then
costs about USD 0.03.

## Create invite links

```bash
npm run invite -- --remote --count 5
```

The script makes random 12-character codes, stores only their SHA-256
hashes in D1, and prints one link per code, such as
`https://wfheaven.app/?invite=K7QM-2XRP-9TWD`. Copy the links then: they
can't be shown again. Options: `--days` (30), `--max` (3 CVs), and `--note`,
a label for you, never a tester's name.

A link that's unknown, expired, or used up shows the same note as no link:
"WFHeaven is in a private demo. Ask Gergely for an invite link."

## Deploy

Do these steps yourself, once:

1. Sign in: `npx wrangler login`. It opens a browser.
2. Create the database in the EU. The jurisdiction can't be changed later:

    ```bash
    npx wrangler d1 create wfheaven-demo --jurisdiction eu
    ```

    Put the `database_id` it prints into `wrangler.jsonc`. It isn't a
    secret.

3. Create the tables: `npx wrangler d1 migrations apply DB --remote`.
4. In the Cloudflare dashboard, add a Turnstile widget for `wfheaven.app`.
    Put its site key into `TURNSTILE_SITE_KEY` in `wrangler.jsonc`. The site
    key is public. The widget's secret key is a separate value, shown on the
    widget's settings page; you need it in step 6.
5. Create the Anthropic API key. In the Claude Console, at
    `platform.claude.com`, go to **Settings** > **API keys** > **Create key**,
    and choose:
    - **Workspace:** `wfheaven-demo`, the workspace with the spend limit
    - **Expiry:** a custom date about 90 days ahead
    - **Linked account:** yourself. When you rotate the key, a service
      account is an option instead.
6. Set the secrets. Each command asks for the value, so it never appears in
    the shell history:

    ```bash
    npx wrangler secret put ANTHROPIC_API_KEY
    npx wrangler secret put TURNSTILE_SECRET_KEY
    ```

    !!! warning "Paste a secret only at the prompt"
        Paste a secret only at the `wrangler secret put` prompt: never in a
        chat, a file, or a commit. If a secret lands anywhere else, revoke it
        and create a new one.

7. Deploy: `npx wrangler deploy`. It attaches `wfheaven.app` as a custom
    domain and creates its DNS record. The domain must have no other `A`,
    `AAAA`, or `CNAME` record at its root.
8. Create invite links with `--remote`, and test with a fictional CV on a
    computer and a phone.
9. In the dashboard, check the Worker's CPU time for an upload. The free plan
    allows 10 ms; waiting for Claude doesn't count.

Measured on the live site on 2026-12-05, with `npx wrangler tail`: an upload
used 7 ms of CPU time, but the first upload after the deploy used 18 ms. The
whole upload took about 8 seconds, almost all of it waiting for Claude.
Cloudflare doesn't stop every request that goes over 10 ms, but at that level
an upload can fail with error 1102. If testers report that something went
wrong, check the Worker's errors in the dashboard first. The fix is the Workers Paid
plan, USD 5 a month, or less work in the Worker.

## Going public

The demo can become a public site by changing one setting,
`INVITE_REQUIRED`, to `false`, and setting the `IP_HASH_KEY` secret. Then:

- No invite code is needed, and the page shows the upload card to everyone.
- Each visitor gets `CVS_PER_IP` CVs a day instead of `CVS_PER_CODE` per
  code. The IP address is stored only as an HMAC with `IP_HASH_KEY`, and
  rows from earlier days are deleted.
- The `CVS_PER_DAY` cap and the Anthropic spend limit stay.
- A per-email limit joins when sign-up exists, in Phase 2.

Before switching, follow Milestone 3 in the [roadmap](../roadmap.md): the
privacy notice and every source's terms need a review for a public service.

## Run the tests

```bash
cd demo
npm run typecheck
npm test
```

The tests use Node's built-in SQLite with the real migrations for D1, a fake
Claude client, and a fake Turnstile. They never call Claude or Cloudflare.
They check, among others, that:

- the limits hold: 3 CVs per code, 30 a day, and per visitor in public mode
- every refusal stops before Claude is called
- the database holds no CV text, and the log holds no CV, invite code, or IP
  address
- the request to Claude uses the shared prompt file
- the invite script stores only hashes, and its links work with the Worker

CI runs them on every pull request, in the `demo` job of `tests.yml`.
