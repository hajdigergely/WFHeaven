# How matching works

!!! note "Partly built"
    The location rule and the email sections on this page work today for one
    user, with a profile file. Uploading a CV and setting preferences come in
    Milestone 2.

Each morning WFHeaven picks 10 to 15 jobs for you. This page explains how
it chooses them, so you know why a job is on your list and how to change what
you get.

## What WFHeaven looks at

- **Your profile.** The roles, skills, tools, and languages from your CV, as
  corrected by you.
- **Your preferences.** Where you want to work from, the kinds of roles you
  want, and your minimum salary.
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
  `must live in the US` in another
- use wording WFHeaven can't read safely: `we cannot hire in`, `anywhere
  except`, or `Europe preferred`

WFHeaven never guesses that such a job is open to you. These jobs are never
picks. If they match your profile otherwise, up to three appear
in a **Worth checking** section of the email, with the sentence that made
the location unclear.

## Why a job is on your list

Every job in your email has a "Why it fits" list that names the parts of your
profile it matches, and a "Location" line that says where it's open. If a job
asks for certain working hours, a "Watch out" line says so.

## Getting better picks

- **Correct your profile.** If WFHeaven misread your CV, fix it in your
  profile. Your edits always win.
- **Narrow your role types.** Fewer role types give a more focused list.
- **Check your minimum salary.** Many postings don't show a salary. Those
  aren't excluded, but they rank lower.

## Fewer than 10 jobs

Some days there aren't 10 good matches. WFHeaven sends fewer jobs rather
than filling the list with jobs that break your location rule.
