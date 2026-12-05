"""Compare a draft profile with a hand-made reference profile (ADR 0010).

    python profiler/compare_profiles.py private/profile-draft.yaml profiles/gergely.yaml

Prints a Markdown report: what matches, what's missing, and what's possibly
wrong. Phrases match when they're equal, and partly match when one contains
the other, such as `technical writer` and `technical writer i`. No AI is used.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

WEIGHTED = ("target_titles", "skills", "languages")
LISTS = ("exclude_titles", "exclude_seniority", "boost_levels", "exclude_companies")
NUMBERS = ("experience_years", "experience_leeway")
LEFT_FOR_THE_PERSON = ("ai_training", "min_salary_usd_per_year", "can_work_from")


def _contains(a: str, b: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(b)}(?![a-z0-9])", a) is not None


def match(draft: list[str], reference: list[str]) -> dict:
    """Sort phrases into exact matches, partial matches, missing, and extra."""
    draft, reference = [d.lower() for d in draft], [r.lower() for r in reference]
    exact = [r for r in reference if r in draft]
    partial, used = [], set(exact)
    for r in reference:
        if r in exact:
            continue
        near = next((d for d in draft if d not in used and (_contains(d, r) or _contains(r, d))), None)
        if near:
            partial.append((r, near))
            used.add(near)
    missing = [r for r in reference if r not in exact and r not in {p[0] for p in partial}]
    extra = [d for d in draft if d not in used]
    return {"exact": exact, "partial": partial, "missing": missing, "extra": extra}


def possibly_wrong(draft: dict, reference: dict) -> list[str]:
    """Draft entries that work against what the reference wants."""
    problems = []
    ref_excludes = reference.get("exclude_titles", []) + reference.get("exclude_seniority", [])
    for title in draft.get("target_titles", {}):
        for word in ref_excludes:
            if _contains(title, word):
                problems.append(f"Target title `{title}` contains `{word}`, which the reference excludes.")
    for name in ("exclude_titles", "exclude_seniority"):
        for word in draft.get(name, []):
            for title in reference.get("target_titles", {}):
                if _contains(title, word):
                    problems.append(f"`{word}` in {name} would remove the reference's target title `{title}`.")
    years, ref_years = draft.get("experience_years"), reference.get("experience_years")
    if isinstance(years, int) and isinstance(ref_years, int):
        leeway = reference.get("experience_leeway", 0)
        if abs(years - ref_years) > leeway:
            problems.append(f"experience_years is {years}; the reference says {ref_years}, "
                            f"more than its leeway of {leeway} apart.")
    return problems


def compare(draft: dict, reference: dict, reference_name: str = "the reference") -> str:
    """The comparison as Markdown."""
    lines = [f"# Draft profile compared with {reference_name}", ""]
    titles = match(list(draft.get("target_titles", {})), list(reference.get("target_titles", {})))
    total = len(reference.get("target_titles", {}))
    found = len(titles["exact"]) + len(titles["partial"])
    lines += [f"The draft found {found} of the reference's {total} target titles "
              f"({len(titles['exact'])} exactly, {len(titles['partial'])} partly).", ""]

    for name in WEIGHTED + LISTS:
        draft_value, ref_value = draft.get(name) or {}, reference.get(name) or {}
        if not draft_value and not ref_value:
            continue
        result = match(list(draft_value), list(ref_value))
        lines += [f"## {name}", ""]
        if result["exact"]:
            if name in WEIGHTED:
                lines.append("- **Matches:** " + ", ".join(
                    f"`{p}` ({draft_value[p]} vs {ref_value[p]})" if draft_value[p] != ref_value[p] else f"`{p}`"
                    for p in result["exact"]))
            else:
                lines.append("- **Matches:** " + ", ".join(f"`{p}`" for p in result["exact"]))
        if result["partial"]:
            lines.append("- **Partly matches:** " + ", ".join(f"`{d}` for `{r}`" for r, d in result["partial"]))
        if result["missing"]:
            lines.append("- **Missing:** " + ", ".join(f"`{p}`" for p in result["missing"]))
        if result["extra"]:
            lines.append("- **Only in the draft:** " + ", ".join(f"`{p}`" for p in result["extra"]))
        lines.append("")

    lines += ["## Numbers", ""]
    for name in NUMBERS:
        a, b = draft.get(name), reference.get(name)
        lines.append(f"- {name}: {a}" + (" (same)" if a == b else f" (reference: {b})"))
    lines += ["", "## Possibly wrong", ""]
    lines += [f"- {problem}" for problem in possibly_wrong(draft, reference)] or ["- Nothing found."]
    lines += ["", "## Left for you", "",
              "A CV can't answer these, so the draft leaves them for you: "
              + ", ".join(f"`{name}`" for name in LEFT_FOR_THE_PERSON) + "."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare a draft profile with a reference profile.")
    parser.add_argument("draft", type=Path)
    parser.add_argument("reference", type=Path)
    args = parser.parse_args(argv)
    draft = yaml.safe_load(args.draft.read_text(encoding="utf-8"))
    reference = yaml.safe_load(args.reference.read_text(encoding="utf-8"))
    print(compare(draft, reference, args.reference.name), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
