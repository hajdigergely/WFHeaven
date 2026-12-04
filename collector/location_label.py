"""Label where a job can be done from, using rules only (ADR 0003).

Combines the source's location field with the job description:

- A restriction written in the description, such as "You must reside in the
  US", wins over the source field, because the employer wrote it and it's
  more specific.
- A source that names countries, while the description says "work from
  anywhere", is a contradiction: the job is labelled `unclear`.
- Timezone requirements, such as "4 hours overlap with CET", are stored
  separately. They never decide the scope.

Every label keeps the exact text it was based on as evidence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from places import find_places

WORLDWIDE = "worldwide"
RESTRICTED = "restricted"
UNCLEAR = "unclear"

MAX_EVIDENCE = 300  # Characters kept from a sentence.


@dataclass
class Label:
    scope: str
    allowed: list[str]
    timezone: str | None
    evidence: str


# ---------------------------------------------------------------------------
# Sentences
# ---------------------------------------------------------------------------


def sentences(text: str) -> list[str]:
    """Split a description into sentences and list items."""
    parts = re.split(r"(?<=[.!?;])\s+(?=[A-Z(\"'])|\n+|\s+[•·]\s+", text or "")
    return [re.sub(r"\s+", " ", part).strip(" -*•·") for part in parts if part.strip(" -*•·")]


def shorten(sentence: str) -> str:
    return sentence if len(sentence) <= MAX_EVIDENCE else sentence[: MAX_EVIDENCE - 1].rstrip() + "…"


# ---------------------------------------------------------------------------
# Restrictions written in the description
# ---------------------------------------------------------------------------

_SUBJECT = r"(?:you|candidates?|applicants?|team members?|employees?|contractors?)"
RESTRICTION_TRIGGERS = re.compile(
    r"(?i)\b(?:"
    r"must\s+(?:currently\s+)?(?:reside|live|be\s+(?:located|based|residing|living|a\s+resident))\s+(?:in|within)"
    rf"|{_SUBJECT}\s+(?:must|should|need\s+to|will\s+need\s+to)\s+be\s+(?:currently\s+)?(?:based|located|residing|living)\s+(?:in|within)"
    rf"|{_SUBJECT}(?:\s+are|'re|’re)\s+(?:currently\s+)?(?:based|located|residing|living)\s+(?:in|within)"
    rf"|{_SUBJECT}\s+(?:based|located|residing|living)\s+(?:in|within)"
    r"|(?:eligible|authori[sz]ed|legally\s+(?:authori[sz]ed|allowed|able)|permitted|able)\s+to\s+work\s+(?:in|for|within)"
    r"|right\s+to\s+work\s+(?:in|within)"
    r"|(?:residents?|citizens?)\s+of"
    r"|only\s+(?:open|available)\s+to\s+(?:candidates|applicants|residents|people|those)?\s*(?:based\s+|located\s+|living\s+)?(?:in|from|of)"
    r"|(?:hiring|hire|recruiting)\s+(?:only\s+)?(?:in|from)"
    r"|anywhere\s+(?:in|within)(?!\s+the\s+world)"
    r")"
)
# "US only", "EU-only", "(USA Only)".
ONLY_PATTERN = re.compile(r"([A-Za-z.&/,\s-]{2,40}?)[\s-]+only\b", re.IGNORECASE)
# Words that can follow a trigger without naming a place.
NOT_A_PLACE = {"your", "the", "a", "an", "any", "one", "this", "that", "our", "their", "which", "where", "all"}


@dataclass
class Restriction:
    places: list[str]  # Empty if the posting names a place this module doesn't know.
    sentence: str


def find_restriction(description: str) -> Restriction | None:
    """The first sentence that says where the person must live or work from."""
    for sentence in sentences(description):
        for match in RESTRICTION_TRIGGERS.finditer(sentence):
            rest = sentence[match.end():]
            places = find_places(rest)
            if places:
                return Restriction(places, sentence)
            following = re.match(r"\s*(?:the\s+)?([A-Za-z][\w'-]*)", rest)
            if following and following.group(1)[0].isupper() and following.group(1).lower() not in NOT_A_PLACE:
                return Restriction([], sentence)  # A place, but not one this module knows.
        for match in ONLY_PATTERN.finditer(sentence):
            places = find_places(match.group(1).split(",")[-1])
            if places and not _is_timezone_text(sentence[match.start():match.end() + 15]):
                return Restriction(places, sentence)
    return None


# ---------------------------------------------------------------------------
# "Work from anywhere" written in the description
# ---------------------------------------------------------------------------

WORLDWIDE_CLAIM = re.compile(
    r"(?i)\b(?:"
    r"work(?:ing)?\s+(?:remotely\s+)?from\s+anywhere"
    r"|anywhere\s+in\s+the\s+world"
    r"|(?:hire|hiring|candidates|applicants|people|talent|team\s+members)\s+(?:from\s+)?(?:anywhere|worldwide|globally|all\s+over\s+the\s+world)"
    r"|open\s+to\s+(?:candidates|applicants|everyone|people)?\s*(?:from\s+|located\s+|based\s+)?(?:anywhere|worldwide|globally)"
    r"|(?:remote|location)\s*[:(-]\s*(?:worldwide|anywhere|global)"
    r"|fully\s+remote,?\s+(?:worldwide|globally|anywhere)"
    r"|worldwide\s+remote"
    r")\b(?!\s+(?:in|within)\s+(?!the\s+world))"
)


def find_worldwide_claim(description: str) -> str | None:
    for sentence in sentences(description):
        if WORLDWIDE_CLAIM.search(sentence):
            return sentence
    return None


# ---------------------------------------------------------------------------
# Timezones
# ---------------------------------------------------------------------------

TZ_ABBREVIATION = re.compile(
    r"\b(?:E[SD]T|ET|P[SD]T|PT|C[SD]T|M[SD]T|CET|CEST|EET|EEST|WET|GMT|UTC|BST|IST|JST|KST|SGT|AEST|AEDT|HKT)\b"
)
TZ_OFFSET = re.compile(r"\b(?:UTC|GMT)\s?[+\-−–]\s?\d")
TZ_WORDS = re.compile(r"(?i)time[\s-]?zones?|timezones?")
TZ_REQUIREMENT = re.compile(
    r"(?i)\b(?:within|overlap\w*|must|required|requires?|align\w*|compatible|during|hours|work(?:ing)?\s+in|based\s+in|support)\b"
)
HOURS = re.compile(r"(?i)\b(?:hours|overlap\w*|\d{1,2}(?::\d\d)?\s?(?:am|pm)|business\s+day|shift)\b")


def _is_timezone_text(text: str) -> bool:
    if TZ_OFFSET.search(text):
        return True
    if TZ_WORDS.search(text):
        return True
    return bool(TZ_ABBREVIATION.search(text) and HOURS.search(text))


def find_timezone(description: str) -> str | None:
    """The first sentence that asks for working hours in some timezone."""
    for sentence in sentences(description):
        if TZ_OFFSET.search(sentence):
            return sentence
        if TZ_WORDS.search(sentence) and TZ_REQUIREMENT.search(sentence):
            return sentence
        if re.search(r"(?i)\boverlap", sentence) and (TZ_ABBREVIATION.search(sentence) or TZ_WORDS.search(sentence)):
            return sentence
        if TZ_ABBREVIATION.search(sentence) and HOURS.search(sentence):
            return sentence
    return None


def split_source_timezone(text: str | None) -> tuple[str, str | None]:
    """Take a timezone note out of a source's free-text location.

    "Worldwide (US timezones)" becomes ("Worldwide", "US timezones").
    """
    if not text:
        return "", None
    notes = []

    def take(match: re.Match) -> str:
        if _is_timezone_text(match.group(1)):
            notes.append(match.group(1).strip())
            return ""
        return match.group(0)

    rest = re.sub(r"\(([^)]*)\)", take, text)
    parts = [part for part in re.split(r"[,;|]", rest)]
    kept = []
    for part in parts:
        if part.strip() and _is_timezone_text(part):
            notes.append(part.strip())
        else:
            kept.append(part)
    rest = ",".join(kept).strip(" ,;|-")
    return rest, ("; ".join(notes) or None)


# ---------------------------------------------------------------------------
# Putting it together
# ---------------------------------------------------------------------------


def normalize_places(raw_places: list[str]) -> list[str]:
    """Known names become canonical ("USA" -> "United States"). Unknown ones are kept as written."""
    result: list[str] = []
    for raw in raw_places:
        for place in find_places(raw) or [raw.strip()]:
            if place and place not in result:
                result.append(place)
    return result


def label_location(source_scope: str, source_places: list[str], source_evidence: str,
                   description: str, source_timezone: str | None = None) -> Label:
    """Combine the source's location label with what the description says."""
    restriction = find_restriction(description)
    worldwide_claim = find_worldwide_claim(description)
    timezone = find_timezone(description)
    timezone = shorten(timezone) if timezone else source_timezone

    if restriction and restriction.places:
        return Label(RESTRICTED, restriction.places, timezone, shorten(restriction.sentence))
    if restriction:
        return Label(UNCLEAR, [], timezone, shorten(restriction.sentence))
    if source_scope == RESTRICTED:
        if worldwide_claim:
            evidence = f"{source_evidence}, but the description says: {shorten(worldwide_claim)}"
            return Label(UNCLEAR, normalize_places(source_places), timezone, evidence)
        return Label(RESTRICTED, normalize_places(source_places), timezone, source_evidence)
    if source_scope == WORLDWIDE:
        return Label(WORLDWIDE, [], timezone, source_evidence)
    if worldwide_claim:
        return Label(WORLDWIDE, [], timezone, shorten(worldwide_claim))
    return Label(UNCLEAR, [], timezone, f"{source_evidence}, and the description doesn't say where you can work from")
