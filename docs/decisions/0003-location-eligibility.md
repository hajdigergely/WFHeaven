# 0003 Label where a job can be done

- **Status:** Proposed
- **Date:** 2026-12-03

## Context

The main promise of Remote Radar is that "anywhere" means anywhere. Job boards
make this hard:

- A posting tagged "Anywhere in the World" may say "must reside in Europe" in
  the description.
- Some postings name a timezone instead of a country, such as "must overlap
  with US Eastern hours."
- Contractor roles are often open in more countries than employee roles at the
  same company.

The board's own location tag is not reliable enough on its own.

## Decision

For every posting, an AI model reads the full description and returns a
structured label:

- `scope`: `worldwide`, `regions`, `countries`, or `unclear`
- `allowed`: the list of regions or countries, when `scope` isn't `worldwide`
- `timezone_requirement`: free text, or empty
- `evidence`: the sentence from the posting that the label is based on

Postings labelled `unclear` are never sent as normal picks. They may appear in a
separate "worth checking" section.

## Consequences

- One extra AI call per posting per day. Postings are labelled once and the
  label is stored, so the cost doesn't grow with the number of users.
- The `evidence` field lets users and maintainers check a label against the
  posting.
- Labels can be wrong. A test set of real postings with known correct labels is
  needed to measure accuracy before launch.

## Open questions

- Which model gives good accuracy at the lowest cost?
- Should users be able to report a wrong label from the email?
