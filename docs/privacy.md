# Privacy

This notice is for testers of the invite-only WFHeaven demo at
`wfheaven.app`. It says what happens to your CV, your email address, and your
profile, and how to delete them. The demo is in
[Phase 2](architecture/demo-plan.md#phases): you can upload a CV and sign
up for the daily email.

Last updated: December 5, 2026. The decision behind this notice is
[ADR 0012](decisions/0012-demo-privacy.md).

## Who runs WFHeaven

WFHeaven is a personal, non-commercial project run by Gergely Hajdi from the
EU, so the General Data Protection Regulation (GDPR) applies. For any
question or request about your data, write to `privacy@wfheaven.app`.

## Your CV

When you upload a CV, WFHeaven sends it once to Anthropic's Claude API, which
drafts your profile and writes remarks and questions about the CV. You see
them on the page.

- WFHeaven doesn't store your CV. It's held in memory for that one request,
  and never written to a database, a disk, or a log.
- Anthropic doesn't use it to train models, and deletes it within 30 days
  ([ADR 0010](decisions/0010-cv-to-profile-with-claude-api.md#privacy)).
- Before you upload, remove your photo, date of birth, and home address.
  WFHeaven doesn't need them.

## The chat

On the feedback page, you can answer Claude's questions and tell it what to
change. Each message goes to Anthropic's Claude API with your draft profile,
Claude's questions, and the conversation so far. Your CV is never sent
again.

- WFHeaven doesn't store the conversation. It stays in your browser and is
  gone when you leave or reload the page. WFHeaven counts the messages for
  each profile, up to 20, without storing what they say.
- Anthropic handles your messages as it handles your CV: it doesn't use them
  to train models, and deletes them within 30 days.
- Only the updated profile is kept, and only if you sign up.
- A line under the chat says so: "Your messages go to Anthropic, like your
  CV. Don't share anything you wouldn't put in a CV."

The decision behind this is
[ADR 0014](decisions/0014-follow-up-chat.md).

## The site

The site sets no cookies of its own and has no analytics. Its fonts come
from `wfheaven.app` itself. The bot check is Cloudflare's Turnstile, which
runs a check in your browser.

## What's stored

Only if you sign up for the daily email, and only after you confirm your
address:

| Data | Why | How long |
| --- | --- | --- |
| Email address | To send your daily picks | Until you unsubscribe, or the demo ends |
| Profile: target titles, skills, languages, levels, years of experience, where you can work from, minimum salary | To rank jobs for you | Same |
| When you agreed, and to which text | To show what you agreed to | Same |
| Jobs sent to you, as keyed hashes that can't be traced back to a job | To avoid sending a job twice | 60 days |

The data is stored in a Cloudflare D1 database in the EU, encrypted at rest.
An unconfirmed sign-up is deleted after 7 days. Everything is deleted when
the demo ends, at the latest 6 months after it opens.

Your CV, your profile, and your email address are never published, sold, or
shared with employers. Ranking uses rules, not AI.

## Who processes your data

| Service | What it gets | Where | Its terms |
| --- | --- | --- | --- |
| Cloudflare | Hosts the site and the database. Turnstile checks that you're not a bot. | Database in the EU; request data also in the US | [Data Processing Addendum](https://www.cloudflare.com/cloudflare-customer-dpa/) |
| Anthropic | Your CV, once, and each chat message with your draft profile | US | [Data Processing Addendum](https://www.anthropic.com/legal/data-processing-addendum) |
| Resend | Your email address and each email | US; logs kept 30 days | [Data Processing Addendum](https://resend.com/legal/dpa) |
| GitHub | The daily run reads your address and profile to build your email. Its logs show counts only. | US and other countries | [Data Protection Agreement](https://github.com/customer-terms), under customer terms |

**Your data leaves the EU.** Your CV and your chat messages go to Anthropic
in the US. Your
email address and each daily email go to Resend in the US, and GitHub's
daily run, which may run in the US, reads your address and profile. Each is covered
by the European Commission's Standard Contractual Clauses in the terms linked
in the table. Resend, Cloudflare, and GitHub are also certified under the
EU-U.S. Data Privacy Framework. Details are in
[ADR 0012](decisions/0012-demo-privacy.md#international-transfers).

## Your consent

WFHeaven uses your data because you agree to it, twice, with boxes that start
cleared:

- **At upload:** "I agree that my CV is sent to Anthropic, a US company, to
  draft my profile, and is deleted right after." WFHeaven deletes its copy
  at once; Anthropic's copy is deleted within 30 days, as
  [Your CV](#your-cv) says.
- **At sign-up:** "Send me up to 10 job picks each morning. I can
  unsubscribe and delete all my data with one click in any email." The box
  links to this notice.

Then you get one email with a confirmation link. It opens a page with a
**Confirm my email** button. Nothing else is sent until you click it. If you
don't, your sign-up is deleted after 7 days.

## Your choices

- **Unsubscribe and delete your data** with the link in every email, or with
  your mail app's unsubscribe button. Your address, profile, and sent-job
  hashes are deleted straight away. You can also reply to any email; replies
  go to `privacy@wfheaven.app`.
- **Get a copy or a correction** of your data: write to
  `privacy@wfheaven.app`. You get an answer within a month.
- **Complain** to the data protection authority in your country.

## The maintainer

The maintainer gets the daily email as a tester too, with the same storage
as yours. Their profile is also public, in `profiles/gergely.yaml`, and was
added without the sign-up form. The day's jobs are a file on the GitHub
runner, deleted when the run ends
([ADR 0004](decisions/0004-daily-collection-without-storage.md)). The CV
prototype runs on the maintainer's computer only
([Draft a profile from a CV](developer/cv-to-profile.md)).
