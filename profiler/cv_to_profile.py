"""Draft a WFHeaven profile from a CV with the Claude API (ADR 0010).

A local prototype for Milestone 2. It isn't part of the daily run.

    python profiler/cv_to_profile.py private/cv.pdf --compare profiles/gergely.yaml

It reads one CV (.pdf, .docx, or .txt) from private/, sends it to Claude once,
and writes three files to private/:

- profile-draft.yaml: a draft profile in the profiles/*.yaml format, checked
  against the ranker's profile rules before it's saved
- cv-review.md: remarks on the CV and 3 to 5 clarifying questions
- comparison.md: with --compare, how the draft differs from a reference
  profile

The API key comes from ANTHROPIC_API_KEY, or from the .env file in the
repository root. The key is never printed. The CV's text is held in memory
only and never written to disk.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import zipfile
from datetime import date
from pathlib import Path
from xml.etree import ElementTree

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ranker"))
sys.path.insert(0, str(ROOT / "profiler"))

import rank_jobs  # noqa: E402
from compare_profiles import compare  # noqa: E402

PRIVATE = ROOT / "private"
ENV_FILE = ROOT / ".env"
# The prompt, the JSON schema, the model, and the token limit live in one file
# that the demo Worker reads too, so both always ask Claude the same thing.
PROMPT_FILE = ROOT / "profiler" / "prompt.json"
PROMPT = json.loads(PROMPT_FILE.read_text(encoding="utf-8"))
DEFAULT_MODEL = PROMPT["model"]
MAX_TOKENS = PROMPT["max_tokens"]
MAX_PDF_BYTES = 32 * 1024 * 1024  # The API's request limit.

# USD per million tokens, input and output, from
# https://platform.claude.com/docs/en/about-claude/pricing (read 2026-12-05).
PRICES = {
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5": (2.00, 10.00),
}
# Models that accept server-side fallbacks: if the model declines a request,
# the API retries it on another model in the same call.
FALLBACK_MODELS = {"claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2", "claude-fable-5-1"}
FALLBACK_BETA = PROMPT["fallback_beta"]

# The weight ranges the profile uses (docs/developer/rank-jobs.md).
WEIGHT_RANGES = {"target_titles": (1, 10), "skills": (1, 5), "languages": (1, 5)}

SCHEMA = PROMPT["schema"]
SYSTEM_PROMPT = PROMPT["system"]
INSTRUCTION = PROMPT["instruction"]


class ProfilerError(Exception):
    """A problem the person can fix. The message says how."""


# ---------------------------------------------------------------------------
# Reading the CV and the key
# ---------------------------------------------------------------------------


def private_path(path: Path) -> Path:
    """The CV must be inside private/, so it can't end up in git."""
    resolved = path.resolve()
    if not resolved.is_relative_to(PRIVATE.resolve()):
        raise ProfilerError(f"Put the CV in private/ first. That folder is git-ignored.")
    if not resolved.is_file():
        raise ProfilerError(f"No such file: {path}")
    return resolved


def docx_text(path: Path) -> str:
    """The text of a .docx file: one line per paragraph. Standard library only."""
    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(path) as archive:
            root = ElementTree.fromstring(archive.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as error:
        raise ProfilerError(f"Can't read {path.name} as a Word file ({error}). Save it as .docx or PDF.") from error
    paragraphs = ["".join(node.text or "" for node in p.iter(f"{namespace}t")) for p in root.iter(f"{namespace}p")]
    return "\n".join(p for p in paragraphs if p.strip())


def cv_content(path: Path) -> dict:
    """The CV as a content block for the Messages API. A PDF is sent as a
    document, so Claude reads its layout too; Word and text files as text."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        data = path.read_bytes()
        if len(data) > MAX_PDF_BYTES:
            raise ProfilerError("The PDF is larger than 32 MB, the API's limit.")
        return {"type": "document",
                "source": {"type": "base64", "media_type": "application/pdf",
                           "data": base64.standard_b64encode(data).decode("ascii")}}
    if suffix == ".docx":
        text = docx_text(path)
    elif suffix == ".txt":
        text = path.read_text(encoding="utf-8")
    else:
        raise ProfilerError(f"Can't read {suffix or 'files without an extension'}: use .pdf, .docx, or .txt.")
    if not text.strip():
        raise ProfilerError(f"{path.name} has no text.")
    return {"type": "text", "text": f"<cv>\n{text}\n</cv>"}


def load_api_key(env_file: Path = ENV_FILE) -> None:
    """Set ANTHROPIC_API_KEY from .env if it isn't set already. Never prints it."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "ANTHROPIC_API_KEY":
                value = value.strip().strip("'\"")
                if value:
                    os.environ["ANTHROPIC_API_KEY"] = value
                    return
    raise ProfilerError("ANTHROPIC_API_KEY is empty. Open .env in the repository root and paste your key "
                        "after the = sign.")


def make_client():
    """The Anthropic client. Imported here, so the tests don't need the SDK."""
    import anthropic

    return anthropic.Anthropic()


# ---------------------------------------------------------------------------
# Asking Claude
# ---------------------------------------------------------------------------


def ask_claude(client, content: dict, model: str = DEFAULT_MODEL):
    """Send the CV once. Returns the parsed answer and the response."""
    request = {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "system": SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": [content, {"type": "text", "text": INSTRUCTION}]}],
        "output_config": {"effort": PROMPT["effort"], "format": {"type": "json_schema", "schema": SCHEMA}},
    }
    if model in FALLBACK_MODELS:
        response = client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **request)
    else:
        response = client.messages.create(**request)
    if response.stop_reason == "refusal":
        raise ProfilerError("Claude declined to read this CV. Try a .txt copy with only the job history.")
    if response.stop_reason == "max_tokens":
        raise ProfilerError("The answer was cut off at the token limit. Try again, or shorten the CV.")
    text = next((block.text for block in response.content if block.type == "text"), None)
    if text is None:
        raise ProfilerError("Claude's answer had no text. Try again.")
    return json.loads(text), response


def cost_usd(response) -> float | None:
    """What the call cost, from the token counts, or None for an unknown model."""
    prices = PRICES.get(response.model)
    if prices is None:
        return None
    usage = response.usage
    return (usage.input_tokens * prices[0] + usage.output_tokens * prices[1]) / 1_000_000


# ---------------------------------------------------------------------------
# The draft profile
# ---------------------------------------------------------------------------


def profile_dict(answer_profile: dict) -> dict:
    """The answer as a profile dictionary, in the shape of profiles/*.yaml.
    The fields a CV can't answer are left for the person."""
    def weighted(items):
        result = {}
        for item in items:
            phrase = " ".join(item["phrase"].lower().split())
            if phrase and phrase not in result:
                result[phrase] = item["weight"]
        return result

    def words(items):
        return list(dict.fromkeys(" ".join(w.lower().split()) for w in items if w.strip()))

    p = answer_profile
    return {
        "target_titles": weighted(p["target_titles"]),
        "skills": weighted(p["skills"]),
        "languages": weighted(p["languages"]),
        "exclude_titles": words(p["exclude_titles"]),
        "exclude_seniority": words(p["exclude_seniority"]),
        "boost_levels": words(p["boost_levels"]),
        "exclude_companies": words(p["exclude_companies"]),
        "ai_training": "separate",
        "experience_years": p["experience_years"],
        "experience_leeway": p["experience_leeway"],
        "min_salary_usd_per_year": 0,
        "can_work_from": [],
    }


def _word_in(word: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", phrase) is not None


def check_profile(profile: dict) -> list[str]:
    """Every problem with the draft: the ranker's own profile rules, then the
    weight ranges and conflicts that would make a phrase useless."""
    problems = []
    try:
        rank_jobs.profile_from_dict(profile)
    except rank_jobs.ProfileError as error:
        problems.append(str(error))
    for name, (low, high) in WEIGHT_RANGES.items():
        for phrase, weight in profile.get(name, {}).items():
            if not low <= weight <= high:
                problems.append(f"{name}: {phrase} has weight {weight}; use {low} to {high}")
    for title in profile.get("target_titles", {}):
        for name in ("exclude_titles", "exclude_seniority"):
            for word in profile.get(name, []):
                if _word_in(word, title):
                    problems.append(f"target_titles: {title} contains {word} from {name}, so it can never match")
    if not 0 <= profile.get("experience_years", 0) <= 60:
        problems.append("experience_years: must be 0 to 60")
    if not 0 <= profile.get("experience_leeway", 0) <= 5:
        problems.append("experience_leeway: must be 0 to 5")
    return problems


_YAML_WORDS = {"yes", "no", "on", "off", "true", "false", "null", "y", "n", "~"}


def _scalar(text: str) -> str:
    """A phrase as YAML: bare when that's safe, otherwise quoted."""
    if re.fullmatch(r"[a-z][a-z0-9 .+/-]*", text) and text not in _YAML_WORDS and not text.endswith(" "):
        return text
    return json.dumps(text, ensure_ascii=False)  # A JSON string is valid YAML.


def _block(name: str, comment: str, weights: dict) -> list[str]:
    if not weights:
        return [f"{name}: {{}}{' ' * max(1, 22 - len(name))}# {comment}"]
    lines = [f"{name}:{' ' * max(1, 25 - len(name))}# {comment}"]
    lines += [f"  {_scalar(phrase)}: {weight}" for phrase, weight in weights.items()]
    return lines


def _list(values: list[str]) -> str:
    return "[" + ", ".join(_scalar(v) for v in values) + "]"


def render_yaml(profile: dict, model: str, today: str) -> str:
    """The profile in the layout of profiles/gergely.yaml, with comments."""
    lines = [
        f"# Draft profile, built from a CV by profiler/cv_to_profile.py on {today}",
        f"# with {model} (ADR 0010). Review every line, answer the questions in",
        "# cv-review.md, and fill in the fields marked `Your choice`.",
        "# How to edit it: docs/developer/rank-jobs.md",
        "",
        *_block("target_titles", "matched against job titles, strongest signal", profile["target_titles"]),
        "",
        *_block("skills", "matched against job descriptions", profile["skills"]),
        "",
        *_block("languages", "bonus if the job asks for them", profile["languages"]),
        "",
        f"exclude_titles: {_list(profile['exclude_titles'])}",
        f"exclude_seniority: {_list(profile['exclude_seniority'])}",
        f"boost_levels: {_list(profile['boost_levels'])}   # +2 each",
        f"exclude_companies: {_list(profile['exclude_companies'])}",
        "",
        "# Your choice: hide, separate, or mixed (ADR 0009).",
        f"ai_training: {profile['ai_training']}",
        "",
        f"experience_years: {profile['experience_years']}",
        f"experience_leeway: {profile['experience_leeway']}",
        "",
        "# Your choice: a CV doesn't say what salary you need.",
        f"min_salary_usd_per_year: {profile['min_salary_usd_per_year']}",
        "# Your choice: the countries you can legally work from (ADR 0003).",
        f"can_work_from: {_list(profile['can_work_from'])}",
    ]
    return "\n".join(lines) + "\n"


def render_review(answer: dict, model: str, today: str, cost: float | None, usage) -> str:
    cost_text = f"about USD {cost:.3f}" if cost is not None else "unknown for this model"
    lines = [f"# CV review, {today}", "",
             f"Built with {model}: {usage.input_tokens} input and {usage.output_tokens} output tokens, "
             f"{cost_text}.", "", "## Remarks", ""]
    lines += [f"- {remark}" for remark in answer["remarks"]] or ["- None."]
    lines += ["", "## Questions", "", "Your answers would change the profile:", ""]
    lines += [f"{number}. {question}" for number, question in enumerate(answer["questions"], start=1)]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def run(cv: Path, model: str, out: Path, reference: Path | None, client=None, today: str | None = None) -> int:
    today = today or date.today().isoformat()
    cv = private_path(cv)
    if not out.resolve().is_relative_to(PRIVATE.resolve()):
        raise ProfilerError(f"Write the output to private/, which is git-ignored.")
    content = cv_content(cv)
    if client is None:
        load_api_key()
        client = make_client()
    answer, response = ask_claude(client, content, model)
    content = None  # The CV's text is dropped here and never written anywhere.

    profile = profile_dict(answer["profile"])
    problems = check_profile(profile)
    text = render_yaml(profile, response.model, today)
    if not problems:
        problems = check_profile(yaml.safe_load(text))  # The saved file must load the same way.
    if problems:
        print("The draft breaks the profile rules, so it wasn't saved:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        print("Run it again; the answer varies from run to run.", file=sys.stderr)
        return 1

    out.mkdir(parents=True, exist_ok=True)
    (out / "profile-draft.yaml").write_text(text, encoding="utf-8")
    cost = cost_usd(response)
    (out / "cv-review.md").write_text(render_review(answer, response.model, today, cost, response.usage),
                                      encoding="utf-8")
    written = ["profile-draft.yaml", "cv-review.md"]
    if reference is not None:
        report = compare(yaml.safe_load(text), yaml.safe_load(reference.read_text(encoding="utf-8")),
                         reference.name)
        (out / "comparison.md").write_text(report, encoding="utf-8")
        written.append("comparison.md")

    count = len(answer["questions"])
    if not 3 <= count <= 5:
        print(f"Note: Claude asked {count} questions instead of 3 to 5.")
    print(f"Wrote {', '.join(written)} to {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}/.")
    print(f"Model: {response.model}. Tokens: {response.usage.input_tokens} in, {response.usage.output_tokens} out."
          + (f" Cost: about USD {cost:.3f}." if cost is not None else ""))
    print("The CV's text wasn't saved. Delete the CV from private/ when you no longer need it.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Draft a WFHeaven profile from a CV with the Claude API.")
    parser.add_argument("cv", type=Path, help="the CV in private/: .pdf, .docx, or .txt")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"Claude model (default: {DEFAULT_MODEL})")
    parser.add_argument("--out", type=Path, default=PRIVATE, help="folder for the results (default: private/)")
    parser.add_argument("--compare", type=Path, metavar="PROFILE",
                        help="a hand-made profile to compare the draft with, such as profiles/gergely.yaml")
    args = parser.parse_args(argv)
    try:
        return run(args.cv, args.model, args.out, args.compare)
    except ProfilerError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    except Exception as error:  # noqa: BLE001 - name the API error without its details.
        if type(error).__module__.startswith("anthropic"):
            status = getattr(error, "status_code", None)
            hint = {401: "the key was rejected; check .env", 429: "rate limited; try again later"}.get(status, "")
            print(f"Error: the Claude API call failed ({type(error).__name__}"
                  + (f", HTTP {status}" if status else "") + (f": {hint}" if hint else "") + ").", file=sys.stderr)
            return 2
        raise


if __name__ == "__main__":
    sys.exit(main())
