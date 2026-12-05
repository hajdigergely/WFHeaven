# Daily email

Every day, the [daily collection](daily-collection.md) workflow emails the
day's picks with [Resend](https://resend.com).
[ADR 0007](../decisions/0007-send-email-with-resend.md) explains the choice.

## What's in the email

The subject is `WFHeaven picks: <date> (<N> jobs)`, for example
`WFHeaven picks: 2026-12-05 (3 jobs)`.

For each pick, the email shows:

- the job title and company
- the salary as the posting gives it, or `Not listed`
- why it fits: the matched title, skills, languages, and level words, and the
  experience the posting asks for, such as `asks 2-4 years`
- **Location:** where the job is open, such as `worldwide` or
  `open to EMEA, APAC`
- **Watch out:** the posting's timezone requirement, if it has one, such as
  `At least 4 hours overlap with CET`
- the **Apply** link that the source's terms require: the Himalayas
  `applicationLink`, the job's page on Jobicy, or the job's page on Remote OK
  (its `url`, as a normal link)
- the source credit, as text with a link to the job board

A pick that's an AI-training gig, with `ai_training: mixed`, has
`[AI-training gig]` after its title.

After the picks come up to three more sections:

- **Worth checking:** up to three jobs that would be picks, but whose location
  is unclear. Each shows the sentence that made it unclear. See
  [How matching works](../user-guide/how-matching-works.md#jobs-with-an-unclear-location).
- **AI-training gigs (optional):** with `ai_training: separate`, up to three
  AI-training gigs that would be picks, each tagged, with salary, location,
  and the apply link. See [AI-training gigs](rank-jobs.md#ai-training-gigs).
- **Near misses:** jobs that matched skills or languages but no target title.
  See [Near misses](rank-jobs.md#near-misses).

The email has an HTML version and a plain-text version. Your email app shows
the one it supports.

On a day with no picks, you still get a short email that says so, with the
jobs worth checking, the AI-training gigs, and the near misses. If no email arrives, something went wrong.

## How sending works

1. The ranker writes the picks to a file in the runner's temporary folder.
2. `mailer/send_email.py` builds the email and sends it with Resend's HTTP API.
3. Only if sending succeeded, `ranker/seen_jobs.py` adds today's picks to the
   [memory of picked jobs](remember-picks.md), and the workflow saves it.

If sending fails, the run fails and GitHub emails you. Today's picks aren't
remembered, so the next run can pick them again.

Each daily email carries an idempotency key built from its content. If the
same email is sent twice within 24 hours, for example when you restart a
failed run, Resend delivers it only once.

## Secrets

The workflow reads two repository secrets:

| Secret | What it holds |
| --- | --- |
| `RESEND_API_KEY` | A Resend API key with permission to send emails |
| `WFHEAVEN_TO_EMAIL` | The address that gets the email |

To change one, open the repository on GitHub, click **Settings**, and then
click **Secrets and variables** > **Actions**.

For now, the email comes from Resend's test sender, `onboarding@resend.dev`.
It can only send to the address of your Resend account, so
`WFHEAVEN_TO_EMAIL` must be that address. To send from your own domain later,
verify the domain in Resend and add a `WFHEAVEN_FROM_EMAIL` setting, such as
`WFHeaven <picks@example.com>`.

The logs and the run summary are public, so they never show the key, the
address, or job details. The mailer prints only how many picks, jobs worth
checking, AI-training gigs, and near misses it sent. If Resend returns an error, the mailer removes the key and
any email address from the message before printing it.

## Send a test email

You can check the email without collecting jobs, so Himalayas isn't read
again:

1. On GitHub, open the repository and click **Actions**.
2. Click **Daily collection**, and then click **Run workflow**.
3. Under **mode**, choose `test email`.
4. Click the green **Run workflow** button.

The run ranks the fictional jobs in `samples/jobs-sample.json` against your
profile and sends an email whose subject starts with `[Test]`. It doesn't
read any job source and doesn't change the memory of picked jobs. The sample
jobs link to `example.com`.

## Preview the email on your computer

To see the email without sending it, rank the sample jobs and use
`--preview`:

```bash
python3 ranker/rank_jobs.py samples/jobs-sample.json --out data/picks.json
python3 mailer/send_email.py data/picks.json --test --preview data/email
```

Open `data/email/email.html` in a browser, or read `data/email/email.txt`.
Nothing is sent, and you don't need the secrets.

## When sending fails

The **Send email** step shows Resend's answer. The key and the address are
removed from it.

| Answer | What to do |
| --- | --- |
| `401` or `403` with `missing_api_key` or `restricted_api_key` | Check `RESEND_API_KEY`. Create a new key in Resend if needed. |
| `403 validation_error` | With the test sender, `WFHEAVEN_TO_EMAIL` must be your Resend account's address. |
| `429` | A sending limit was reached. The mailer retries once. Try again the next day. |
| `500` or `503` | Resend had a problem. The mailer retries once. Restart the run later. |
| `Couldn't reach Resend` | A network problem. Restart the run later. |

To restart a run, open it and click **Re-run jobs**. A rerun reads Himalayas
again, so follow the rule in
[The daily collection didn't run on time](../kb/daily-collection-late.md).

## Known limits

- Emails from `onboarding@resend.dev` may land in your spam folder until a
  domain is verified.
- There's no unsubscribe link yet. It's needed before anyone else gets the
  email.
- The salary is shown as the posting gives it, without converting currencies.
