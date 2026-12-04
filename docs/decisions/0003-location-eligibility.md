# 0003 Label where a job can be done

- **Status:** Proposed
- **Date:** 2026-12-03, revised 2026-12-04

## Context

The main promise of WFHeaven is that "anywhere" means anywhere. Job boards
make this hard:

- A posting tagged "Anywhere in the World" may say "must reside in Europe" in
  the description.
- Some postings name a timezone instead of a country, such as "must overlap
  with US Eastern hours."
- Contractor roles are often open in more countries than employee roles at the
  same company.

The board's own location tag isn't reliable enough on its own. The first
version of this ADR proposed an AI model to read every posting.

Since then, [ADR 0005](0005-rank-before-location-labelling.md) built ranking
with rules and kept AI out of the daily run. Rules turned out to be enough
for most location wording: on the 74 jobs of the first live run, they found
two postings tagged worldwide whose descriptions limit them to the US and to
Latin America.

## Options considered

| Option | For | Against |
| --- | --- | --- |
| AI model reads every posting | Understands any wording | A paid call per posting per day, harder to test, and a model's label is hard to explain |
| Rules first, AI later only for `unclear` jobs | Free, testable without internet, every label points to the sentence it's based on. AI stays possible for the few jobs rules can't decide. | Rules miss unusual wording and places the place table doesn't know |
| Source fields only | Nothing to build | Misses restrictions written in the description, which is the problem this ADR exists to solve |

## Decision

Label locations with rules. AI is only a possible later fallback for jobs the
rules label `unclear`, outside the daily run.

For every posting, the collector combines the source's location field with the
description and stores:

- `location_scope`: `worldwide`, `restricted`, or `unclear`
- `allowed_locations`: the countries and regions, when the scope is
  `restricted`
- `timezone_requirement`: the sentence that asks for working hours in some
  timezone, or empty
- `location_evidence`: the exact sentence or source field the label is based
  on

The rules:

1. A restriction written in the description wins over the source field, because
   the employer wrote it and it's more specific. Restrictions are phrases such
   as `must reside in`, `based in`, `eligible to work in`, `authorized to work
   in`, and `US only`, followed by a known country or region.
2. If the description names a place the place table doesn't know, the job is
   `unclear`.
3. If the source names countries but the description says `work from
   anywhere`, the job is `unclear`, with both as evidence.
4. If the source gives no location, a "work from anywhere" sentence makes the
   job `worldwide`. Otherwise it stays `unclear`.
5. A timezone requirement never decides the scope.

The ranker then checks each job against the profile's `can_work_from` list. A
job passes if it's worldwide, or if its allowed places cover every country in
the list, directly or through a region: Europe, EU, or EMEA cover Hungary, and
APAC or Asia cover Japan and Taiwan.

- Jobs restricted to places that don't cover every country are excluded.
- A timezone requirement never excludes a job. The email shows it as a
  "Watch out" line.
- `unclear` jobs are never picks. Up to three that would otherwise be picks
  appear in a "Worth checking" section of the email, with their evidence.

## Consequences

- No AI cost, and the daily run stays free and testable without internet.
- The `location_evidence` field lets the reader and the maintainer check every
  label against the posting.
- The place table (`collector/places.py`) is data. A place it doesn't know
  makes a job `unclear` or can't count toward `can_work_from`, until someone
  adds it.
- Rules miss restrictions worded in ways they don't know. The tests hold real
  phrasings. Each wrong label found in an email should become a new test.
- The collector now keeps restricted and unclear jobs in the daily run, so the
  ranker sees them. Himalayas is still asked only for worldwide jobs, so its
  country-limited jobs aren't collected.

## Open questions

- Is an AI fallback for `unclear` jobs worth its cost once real numbers are
  known? If so, which model, and where does it run outside the daily loop?
- Should the reader be able to report a wrong label from the email?
