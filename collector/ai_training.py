"""Tag AI-training gigs (ADR 0009).

AI-training gigs pay people to write, rate, or label material that trains AI
models. They're legitimate income for some people and irregular gig work that
others don't want, so WFHeaven tags them and the profile decides what to do.

Himalayas can hide them in a query (`ai_training=hide`), but its jobs carry no
field that says which ones they are. So every source is tagged the same way,
from the company and the title. This is data: add companies and title words
as real postings show them, with a test.
"""

from __future__ import annotations

import re

# Companies whose postings are AI-training gigs. micro1 and Alignerr filled
# about half of the first live run. Mercor, Turing, and Alignerr were the
# companies Himalayas hid with `ai_training=hide` on 2026-12-05.
AI_TRAINING_COMPANIES = ["micro1", "alignerr", "mercor", "turing"]

# Title words that say it plainly.
AI_TRAINING_TITLE_WORDS = ["ai trainer", "ai training", "annotation", "annotator"]


def _contains(phrases: list[str], text: str) -> bool:
    return any(re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", text) for p in phrases)


def is_ai_training(company: str | None, title: str | None) -> bool:
    """True if the company is a known AI-training company or the title says so."""
    return _contains(AI_TRAINING_COMPANIES, (company or "").lower()) or _contains(
        AI_TRAINING_TITLE_WORDS, (title or "").lower())
