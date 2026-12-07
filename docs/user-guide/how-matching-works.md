# How matching works

!!! note "Invite-only demo"
    Matching works today for every tester of the invite-only demo at
    `wfheaven.app`. Each tester gets their own picks, ranked against their
    own profile.

Each day WFHeaven picks up to 10 jobs for you. This page explains how
it chooses them, so you know why a job is on your list and how to change what
you get.

## What WFHeaven looks at

- **Your profile.** The job titles you want, your skills, tools, languages,
  and years of experience. Claude drafts them from your CV, and you correct
  them in the chat on the same screen. Your CV is read once and never stored.
- **Your sign-up choices.** The countries you can work from, whether to see
  AI-training gigs, and your minimum salary. Words to avoid in job titles,
  shown on your profile as **Never show me**, come from the draft and the
  chat.
- **The posting.** Its title, description, salary, date, and where it says the
  job can be done from.

## The location rule comes first

!!! success "Built"
    You choose your countries, 1 to 10 of them, when you sign up.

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
- name a place WFHeaven doesn't know, such as a city. One exception: when
  the job board lists the countries a job is open to, and the list names
  your countries, an unknown name elsewhere in the list doesn't matter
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

You choose this when you sign up. See
[AI-training gigs](../developer/rank-jobs.md#ai-training-gigs) for how the
ranker applies it.

WFHeaven recognizes them by company and by clear title words. A gig from an
unknown company with an ordinary title can slip through untagged.

## How strongly each part counts

Each target role and skill on your profile has a strength. A job whose
title matches a role with a high strength ranks above one that matches a
weaker role. A role with a strength of 1 or 2 is tagged `fallback`: jobs
with that title still count, but rank below your main roles. Ask in the chat
to change a strength, for example `make communications a fallback`.

## Why a job is on your list

Every job in your email has a "Why it fits" list that names the parts of your
profile it matches, and a "Location" line that says where it's open. If a job
asks for certain working hours, a "Watch out" line says so.

## Getting better picks

Tune your profile in the chat right after Claude drafts it. Each answer
updates the profile on the screen, with a **Sheet updated** note and
**Undo**. The demo allows 20 messages per profile. Your profile is saved
when you sign up, and can't be changed after that in this demo. To change
it, unsubscribe, which deletes your profile, and start again with your CV
and your invite link.

- **Add titles from your near misses.** The email lists up to five jobs that
  matched your skills but no target title. If one is a job you want, add its
  title to your target roles the next time you tune your profile.
- **Narrow your target titles.** Fewer titles give a more focused list.
- **Check your minimum salary.** Many postings don't show a salary. Those
  aren't excluded, but they rank lower.
- **Correct your profile.** If Claude misread your CV, say so in the chat,
  for example `I have 6 years of experience` or `remove sales`.

## Fewer than 10 jobs

Some days there aren't 10 good matches. WFHeaven sends fewer jobs, or none,
rather than filling the list with jobs that break your rules. You still get
the email, with any jobs worth checking and near misses.
