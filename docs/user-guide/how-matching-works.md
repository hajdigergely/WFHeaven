# How matching works

!!! note "Partly built"
    Matching works today for one user, with a profile file. Uploading a CV and
    setting preferences in the service come in Milestone 2. Sections that
    describe planned behavior say so.

Each day WFHeaven picks up to 10 jobs for you. This page explains how
it chooses them, so you know why a job is on your list and how to change what
you get.

## What WFHeaven looks at

- **Your profile.** The job titles you want, your skills, tools, languages,
  and years of experience. Today they're in a profile file. Later they'll be
  drafted from your CV and corrected by you.
- **Your preferences.** The countries you can work from, titles and companies
  to avoid, and your minimum salary.
- **The posting.** Its title, description, salary, date, and where it says the
  job can be done from.

## The location rule comes first

!!! success "Built"
    The location rule works for the single-user version. Your countries are
    set in the profile file as `can_work_from`.

A job is only sent to you if you're allowed to do it from every country where
you want to work. You list those countries, for example Hungary, Japan, and
Taiwan. A job passes if:

- it's open worldwide, or
- the places it's open to cover every country on your list. A region counts
  for the countries in it: Europe, the EU, or EMEA cover Hungary, and APAC or
  Asia cover Japan and Taiwan.

A job open to "Europe" only doesn't pass for that list, because it doesn't
cover Japan or Taiwan.

WFHeaven reads the whole posting, not just the label at the top, because
many "work from anywhere" jobs say "must live in Europe" further down. When
the description says where you must live, it wins over the job board's label.

### Timezones

Some jobs ask you to work certain hours, such as `4 hours overlap with CET`.
A timezone requirement never removes a job from your list, because you may be
able to work those hours from where you are. The email shows it as a
**Watch out** line, so you can decide.

### Jobs with an unclear location

Sometimes WFHeaven can't tell where a job can be done from. The posting may:

- give no location
- name a place WFHeaven doesn't know, such as a city
- contradict itself, for example `work from anywhere` in one sentence and
  `must live in the US` in another, or a title such as
  `Project Manager - India` on a job the board lists as worldwide
- use wording WFHeaven can't read safely: `we cannot hire in`, `anywhere
  except`, or `Europe preferred`

WFHeaven never guesses that such a job is open to you. These jobs are never
picks or near misses. If they match your profile otherwise, up to three appear
in a **Worth checking** section of the email, with the sentence that made
the location unclear.

## AI-training gigs

Some jobs pay you to write, rate, or label material that trains AI models.
For some people they're useful, flexible income. For others they're gig
contracts with irregular hours and income. WFHeaven tags them, and you choose:

- **Hide:** you never see them.
- **Separate:** they're never among your picks. Up to three that match your
  profile appear in their own section, **AI-training gigs (optional)**.
- **Mixed:** they're ranked with every other job and tagged
  **AI-training gig**.

Today you set this in the profile file as `ai_training`. See
[AI-training gigs](../developer/rank-jobs.md#ai-training-gigs).

WFHeaven recognizes them by company and by clear title words. A gig from an
unknown company with an ordinary title can slip through untagged.

## Why a job is on your list

Every job in your email has a "Why it fits" list that names the parts of your
profile it matches, and a "Location" line that says where it's open. If a job
asks for certain working hours, a "Watch out" line says so.

## Getting better picks

Today you change these in the profile file. See
[Edit the profile](../developer/rank-jobs.md#edit-the-profile).

- **Add titles from your near misses.** The email lists up to five jobs that
  matched your skills but no target title. If one is a job you want, add its
  title to your target titles.
- **Narrow your target titles.** Fewer titles give a more focused list.
- **Check your minimum salary.** Many postings don't show a salary. Those
  aren't excluded, but they rank lower.
- **Correct your profile.** Planned: when WFHeaven drafts a profile from your
  CV, fix anything it misread. Your edits always win.

## Fewer than 10 jobs

Some days there aren't 10 good matches. WFHeaven sends fewer jobs, or none,
rather than filling the list with jobs that break your rules. You still get
the email, with any jobs worth checking and near misses.
