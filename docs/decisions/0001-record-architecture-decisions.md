# 0001 Record architecture decisions

- **Status:** Accepted
- **Date:** 2026-12-03

## Context

Remote Radar is built in short daily sessions over several months. Without a
record, the reasons behind early choices get lost, and later work either
repeats old debates or breaks assumptions nobody wrote down.

## Decision

Record every significant decision as an architecture decision record (ADR) in
`docs/decisions/`, using the format of this file: Context, Decision,
Consequences. A decision is significant if it would be expensive to reverse or
if a new contributor would ask "why is it like this?"

## Consequences

- Each decision has one place that explains it, published with the rest of the
  docs.
- Writing an ADR adds a few minutes to each significant change.
- Old ADRs stay in the repository as history, even when replaced.
