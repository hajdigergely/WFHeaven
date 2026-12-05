# 0009 Tag AI-training gigs and let the profile decide

- **Status:** Proposed
- **Date:** 2026-12-05

## Context

AI-training gigs pay people to write, rate, or label material that trains AI
models. On the first live run, about half of the 74 worldwide jobs were such
gigs, from micro1 and Alignerr. On 2026-12-05, Himalayas' own filter hid 57%
of the jobs restricted to countries that include Taiwan: 1,552 jobs without
the filter, 665 with it.

Until now the profile removed them with `exclude_companies: [micro1,
alignerr]`. That has two problems:

- **It's one person's choice, built in.** For some people these gigs are
  legitimate, flexible income, often for their language or subject knowledge.
  For others they're gig contracts with irregular hours and income, and they
  crowd out the jobs they want. Milestone 2 serves both.
- **It hides what's there.** Removing them silently means the reader never
  learns how many there are, or that one matched their skills well.

How the sources mark them, checked on 2026-12-05:

- Himalayas has an `ai_training=hide` query filter, but **its jobs have no
  field that says which ones are AI-training gigs.** The same job fields came
  back with and without the filter. Comparing the two answers showed the
  hidden jobs came from Mercor, Turing, and Alignerr.
- Jobicy and Remote OK have no filter and no field.

## Options considered

| Option | For | Against |
| --- | --- | --- |
| Keep excluding them by company | Nothing to build | One person's choice for everyone; the reader never sees them |
| Hide them on Himalayas with `ai_training=hide` for everyone | Fewer jobs to read; Himalayas maintains the list | Same choice for everyone; doesn't work for Jobicy or Remote OK |
| Tag them, and let each profile choose: hide, separate, or mixed | Each person decides; the email shows the choice openly | A tag list to maintain, because Himalayas gives no field |

## Decision

Tag AI-training gigs, and let the profile decide what to do with them.

**Tagging.** The collector stores `is_ai_training` on every job. Because no
source has a field for it, every source is tagged the same way, in
`collector/ai_training.py`:

- a list of known AI-training companies: micro1, Alignerr, Mercor, and Turing
- clear title words: `AI trainer`, `AI training`, `annotation`, and
  `annotator`

**The profile setting** `ai_training` has three values:

- `hide`: never shown. The daily run also asks Himalayas to leave them out
  (`ai_training=hide`), which saves requests, and the tag removes any that
  come from the other sources.
- `separate` (the default, and the maintainer's choice): never among the
  picks. Up to three that would otherwise be picks appear in their own email
  section, **AI-training gigs (optional)**, ranked by the same profile score
  and tagged. They don't appear in Worth checking or Near misses.
- `mixed`: ranked with every other job and tagged `AI-training gig` wherever
  they appear.

With `separate` or `mixed`, Himalayas is asked for every job, so its
AI-training gigs are collected and tagged.

micro1 and Alignerr move out of `exclude_companies`, which stays for
companies a person never wants to see.

## Consequences

- The reader sees AI-training gigs as a choice they made, not as missing
  jobs or as surprises among the picks.
- The tag can miss gigs from companies not on the list whose titles look
  ordinary, such as `Geopolitical Risk Advisor` at micro1. With `separate`,
  a missed gig can become a pick. Each one found should be added to the list,
  with a test.
- A company on the list may also post ordinary jobs, which are then tagged
  too. Turing hires software developers as well as AI trainers.
- AI-training gigs shown with `separate` aren't remembered as picks, so they
  can appear again the next day, like Worth checking.
- With `hide`, the daily run's Himalayas queries return fewer jobs, so they
  need fewer pages.

## Open questions

- Should the tag also read descriptions, for phrases such as `train AI
  models`? That catches gigs with ordinary titles, but needs care with jobs
  that only use AI tools.
- In Milestone 2, the collector serves many profiles. It can ask Himalayas to
  hide these gigs only if every profile is set to `hide`.
