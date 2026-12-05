# Privacy

!!! warning "Draft"
    This is a working draft. It is not legal advice and must be reviewed
    before WFHeaven accepts real users.

With CV upload, WFHeaven handles CVs, which contain personal data. Because it's run from
the EU, the General Data Protection Regulation (GDPR) applies.

## Today: the single-user version

Today WFHeaven serves one person and stores no CV in the repository or the
daily run.

| Data | Where | How long |
| --- | --- | --- |
| Profile: target titles, skills, languages, countries | `profiles/gergely.yaml`, in the public repository. Non-sensitive preferences only. | Until changed |
| Email address | A GitHub repository secret, `WFHEAVEN_TO_EMAIL`. Never printed in logs or summaries. | Until changed |
| The day's jobs | A file on the GitHub runner ([ADR 0004](decisions/0004-daily-collection-without-storage.md)) | Deleted when the run ends |
| Picked jobs, as SHA-256 hashes of their IDs, with the date | GitHub Actions cache ([ADR 0006](decisions/0006-remember-picks-in-actions-cache.md)) | 60 days |

The email address and the email's content go to
[Resend](https://resend.com), which delivers the email. The daily run uses
no AI provider.

The CV prototype ([Draft a profile from a CV](developer/cv-to-profile.md))
runs on the maintainer's computer only. It reads a CV from the git-ignored
`private/` folder and sends it once to Anthropic's Claude API. The CV's text
isn't written to disk, and the draft profile, remarks, and questions are
saved to `private/` only. Anthropic doesn't use API data for training by
default, and keeps it for up to 30 days
([ADR 0010](decisions/0010-cv-to-profile-with-claude-api.md#privacy)). The hashes aren't secret: anyone can hash a public job ID and check
whether it was picked for the public profile. Before other users join, the
hashes need a secret key or private storage.

## Planned: with user accounts

Everything below describes Milestone 2 and later.

### What's stored

| Data | Why | How long |
| --- | --- | --- |
| Email address | To send your daily picks | Until you delete your account |
| CV file | To build your profile | Deleted after your profile is created |
| Profile (roles, skills, languages) | To match jobs | Until you delete your account |
| Preferences | To filter jobs | Until you delete your account |
| Jobs sent to you, as SHA-256 hashes of their IDs | To avoid sending them twice | 60 days |

### What's shared

Your CV is sent once to an AI provider, Anthropic's Claude API, to draft your
profile ([ADR 0010](decisions/0010-cv-to-profile-with-claude-api.md)). Ranking
jobs uses rules, not AI. Your CV and profile aren't sold or shared with
employers.

Your email address and the content of each daily email go to
[Resend](https://resend.com), which delivers the email.

### Your choices

- **Unsubscribe** from every email with one click.
- **Delete your data** from your account page. Deletion removes everything in
  the preceding table.
- **Download your data** as a file.

## Open items

- [x] Name the AI provider and link its data terms: Anthropic
      ([ADR 0010](decisions/0010-cv-to-profile-with-claude-api.md#privacy))
- [ ] Link the email provider's data terms
- [x] Confirm the AI provider doesn't train on submitted data: not by
      default for the API, checked on 2026-12-05
      ([ADR 0010](decisions/0010-cv-to-profile-with-claude-api.md#privacy))
- [ ] Decide the legal basis for processing (likely consent)
- [ ] Add a contact address for privacy requests
