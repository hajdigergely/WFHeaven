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
from dataclasses import dataclass, field

from places import contained_in, find_places, narrowest, place_spans

WORLDWIDE = "worldwide"
RESTRICTED = "restricted"
UNCLEAR = "unclear"

MAX_EVIDENCE = 300  # Characters kept from a sentence.

# Why a job is `unclear`: short names for the log, which shows how many jobs
# each rule made unclear. Numbers only, never the sentence.
TITLE_NAMES_PLACE = "title names a place"
SOURCE_UNREADABLE = "source field unreadable"
SOURCE_UNKNOWN_PLACE = "unknown place in source field"
NEGATION_RULE = "negation"
EXCEPTION_RULE = "exception"
PREFERENCE_RULE = "preference"
VAGUE_RULE = "rule names no place"
UNKNOWN_PLACE = "unknown place in description"
DISAGREES = "description disagrees with itself"
DIFFERENT_PLACES = "description names different places"
WIDER_THAN_SOURCE = "description wider than source"
SOURCE_VS_WORLDWIDE = "source restricted, description worldwide"
NOT_STATED = "location not stated"
UNCLEAR_REASONS = (
    TITLE_NAMES_PLACE, SOURCE_UNREADABLE, SOURCE_UNKNOWN_PLACE, NEGATION_RULE, EXCEPTION_RULE,
    PREFERENCE_RULE, VAGUE_RULE, UNKNOWN_PLACE, DISAGREES, DIFFERENT_PLACES, WIDER_THAN_SOURCE,
    SOURCE_VS_WORLDWIDE, NOT_STATED,
)


@dataclass
class Label:
    scope: str
    allowed: list[str]
    timezone: str | None
    evidence: str
    reason: str | None = None  # One of UNCLEAR_REASONS, only when the scope is `unclear`.
    # Names in the source's list of places that WFHeaven doesn't know. Only
    # on a `restricted` label taken from that list: see label_location().
    unknown_source_places: int = 0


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
# Places that aren't about where you live
# ---------------------------------------------------------------------------

# A place right after one of these words is about customers, offices, skills,
# or the team, not about where you must live: "our customers in the US",
# "experience in US healthcare".
_ABOUT_SOMETHING_ELSE_BEFORE = re.compile(
    r"(?i)\b(?:customers?|clients?|users?|partners?|offices?|headquarter\w*|HQ|teams?|team\s+members|"
    r"colleagues|markets?|experience|knowledge|familiarity|expertise|background|exposure)\b"
    r"(?:(?!\b(?:and|but|you|your|candidates?|applicants?|must)\b)[^.;:]){0,30}?"
    r"\b(?:in|across|throughout|from|with|of|for|on|around)\s+(?:the\s+)?$"
)
# A place right before one of these words is a qualifier, not a place to live:
# "US time zones", "EU-only data regulations", "UK GAAP", "US-based company".
_ABOUT_SOMETHING_ELSE_AFTER = re.compile(
    r"(?i)^[\s-]*(?:only[\s-]+)?(?:"
    r"time[\s-]?zones?|timezones?|time\b|hours|business\s+hours|working\s+hours|eastern|pacific|central|mountain|"
    r"standard\s+time|holidays?|data|regulations?|regulatory|compliance|law|laws|legal|tax|taxes|healthcare|GAAP|payroll|"
    r"accounting|market|markets|customers?|clients?|users?|office|offices|HQ|headquarters|entity|entities|"
    r"subsidiar\w*|team|teams|English|Spanish|French|German|Portuguese|Japanese|Mandarin|Chinese|"
    r"(?:based\s+)?(?:company|companies|startup|business|organi[sz]ation|firm|agency))\b"
)
LANGUAGES = {
    "english", "spanish", "french", "german", "portuguese", "italian", "dutch", "polish", "japanese",
    "mandarin", "chinese", "korean", "arabic", "hindi", "russian", "hungarian", "turkish",
}
# Capitalized words that can follow a location phrase without naming a place.
NOT_A_PLACE = LANGUAGES | {
    "eastern", "central", "pacific", "mountain", "atlantic", "your", "the", "a", "an", "any", "one",
    "this", "that", "our", "their", "which", "where", "all", "either", "both", "one", "remote",
    "timezones", "timezone", "time", "hours", "countries", "country", "region", "regions",
}


def mask_other_places(sentence: str) -> str:
    """Hide places that are about customers, skills, or timezones, so the rules
    below only see places that say where you can live."""
    chars = list(sentence)
    for start, end, _ in place_spans(sentence):
        before, after = sentence[max(0, start - 80):start], sentence[end:end + 40]
        if _ABOUT_SOMETHING_ELSE_BEFORE.search(before) or _ABOUT_SOMETHING_ELSE_AFTER.match(after):
            chars[start:end] = "·" * (end - start)
    return "".join(chars)


# ---------------------------------------------------------------------------
# Sentences the rules can't read with confidence
# ---------------------------------------------------------------------------

# "We cannot hire in", "unable to hire", "not open to candidates in".
NEGATION = re.compile(
    r"(?i)(?:\bnot|n['’]t|\bcannot|\bunable\s+to|\bno\s+longer)\s+(?:\w+\s+){0,3}?"
    r"(?:hire|hiring|employ\w*|recruit\w*|accept\w*|consider\w*|open|available|eligible|support\w*|work\s+with)\b"
)
# "Anywhere except the US", "worldwide, excluding India", "outside of the EU".
EXCEPTION = re.compile(
    r"(?i)\b(?:except(?:\s+(?:for|in))?|excluding|exclud\w+|other\s+than|outside(?:\s+of)?|apart\s+from|"
    r"with\s+the\s+exception\s+of|but\s+not(?:\s+in)?|not\s+in(?:cluding)?)\b"
)
# "Candidates in Europe preferred", "preferably based in the EU".
PREFERENCE = re.compile(
    r"(?i)\b(?:prefer\w*|ideally|nice\s+to\s+have|(?:is\s+)?a\s+plus|bonus|priority|prioriti[sz]\w*)\b"
)
# A location rule that names no place: "countries where we have an entity".
VAGUE = re.compile(
    r"(?i)\b(?:countries|locations|states|regions)\s+(?:where|in\s+which)\s+(?:we|the\s+company|\w+)\s+"
    r"(?:has|have|is|are|can|operate)\b"
    r"|\bwhere\s+we\s+(?:have|has)\s+(?:an?\s+)?(?:legal\s+)?(?:entit|presence|payroll|employer)"
    r"|\b(?:supported|approved|eligible|select(?:ed)?|certain|specific|listed|permitted)\s+"
    r"(?:countries|locations|states|regions)\b"
)
_LOCATION_WORDS = re.compile(
    r"(?i)\b(?:hire|hiring|employ\w*|recruit\w*|candidates?|applicants?|based|located|locations?|reside\w*|"
    r"live|living|residents?|citizens?|countries|country|remote|work\s+from|anywhere|worldwide|globally)\b"
)
_PLACE_AFTER = re.compile(r"\b(?:in|from|of|within|across)\s+(?:the\s+)?[A-Z][A-Za-z'’-]+")
# A sentence about benefits: "In certain countries medical, dental, and vision
# insurance is provided." Its vague place words say where a perk applies.
BENEFIT = re.compile(
    r"(?i)\b(?:benefits?|insurance|medical|dental|vision|health\s*(?:care|plan|coverage)|healthcare|pension|"
    r"retirement|401\s?\(?k\)?|perks?|stipends?|allowances?|coverage|paid\s+(?:time\s+off|leave)|PTO|"
    r"parental\s+leave|wellness|life\s+insurance|equity)\b"
)
# Words that make a sentence about who may apply or where they live, even if
# it also names a benefit: "Candidates in certain countries get insurance."
# "employees" isn't one: "employees in certain countries get dental" is a perk.
_WHO_MAY_APPLY = re.compile(
    r"(?i)\b(?:hire|hires|hiring|hired|employ|employing|employment|recruit\w*|candidates?|applicants?|"
    r"based|located|reside\w*|live|living|residents?|citizens?|work\s+from|eligible\s+to\s+work|"
    r"apply|applications?|anywhere|worldwide|globally)\b"
)


def is_uncertain(masked: str) -> str | None:
    """Why the sentence talks about where you can work in a way the rules
    can't read safely: a negation, an exception, a preference, or a rule that
    names no place. None if it doesn't. The safety principle: never guess
    that a job passes."""
    names_place = bool(place_spans(masked)) or bool(_PLACE_AFTER.search(masked))
    if NEGATION.search(masked) and names_place and not re.search(r"(?i)\b(?:sponsor\w*|visas?)\b", masked):
        return NEGATION_RULE
    if EXCEPTION.search(masked) and (names_place or WORLDWIDE_CLAIM.search(masked)) \
            and _LOCATION_WORDS.search(masked):
        exception = EXCEPTION.search(masked)
        after = masked[exception.end():]
        if place_spans(after) or re.match(r"\s*(?:the\s+)?[A-Z][A-Za-z'’-]+", after):
            return EXCEPTION_RULE
    if PREFERENCE.search(masked):
        for start, end, _ in place_spans(masked):
            before, after = masked[max(0, start - 30):start], masked[end:end + 12]
            if re.search(r"(?i)\b(?:in|within|from|based|located|living|residing)\s+(?:the\s+)?$", before) \
                    or re.match(r"[\s-]+based\b", after):
                return PREFERENCE_RULE
    if VAGUE.search(masked) and not place_spans(masked) and _LOCATION_WORDS.search(masked):
        if BENEFIT.search(masked) and not _WHO_MAY_APPLY.search(masked):
            return None  # Where a perk applies, not where you can work.
        return VAGUE_RULE
    return None


# ---------------------------------------------------------------------------
# Restrictions written in the description
# ---------------------------------------------------------------------------

_SUBJECT = r"(?:you|candidates?|applicants?|team\s+members?|employees?|contractors?|talent|people|individuals)"
RESTRICTION_TRIGGERS = re.compile(
    r"(?i)\b(?:"
    r"must\s+(?:currently\s+)?(?:reside|live|be\s+(?:currently\s+)?(?:located|based|residing|living|"
    r"an?\s+(?:legal\s+|permanent\s+)?(?:resident|citizen|national)s?(?:\s+of)?))\s*(?:in|within|of)?"
    rf"|{_SUBJECT}\s+(?:must|should|need\s+to|will\s+need\s+to)\s+be\s+(?:currently\s+)?(?:based|located|residing|living)\s+(?:in|within)"
    rf"|{_SUBJECT}(?:\s+are|'re|’re)\s+(?:currently\s+)?(?:based|located|residing|living)\s+(?:in|within)"
    rf"|{_SUBJECT}\s+(?:currently\s+)?(?:based|located|residing|living)\s+(?:in|within)"
    r"|(?:eligible|authori[sz]ed|legally\s+(?:authori[sz]ed|allowed|able)|permitted)\s+to\s+work\s+(?:in|for|within)"
    r"|right\s+to\s+work\s+(?:in|within)"
    r"|(?:residents?|citizens?|nationals?)\s+of"
    r"|only\s+(?:open|available)\s+to\s+(?:candidates|applicants|residents|people|those|talent)?\s*"
    r"(?:who\s+(?:are|live)\s+)?(?:based\s+|located\s+|living\s+)?(?:in|from|of)"
    r"|(?:hiring|hire|recruiting|employ(?:ing)?)\s+(?:only\s+)?(?:\w+\s+)?(?:in|from)"
    r"|remote\s+(?:only\s+)?(?:within|in|across)"
    r"|anywhere\s+(?:in|within|across)(?!\s+the\s+world)"
    r")"
)
# What may come between a trigger and its first place: "either", "one of the
# following countries:".
_LIST_OPENER = re.compile(
    r"(?i)^\s*(?:either\s+|one\s+of\s+(?:the\s+following\s+)?(?:countries|regions|locations)?\s*:?\s*|"
    r"(?:any\s+of\s+)?the\s+following\s+(?:countries|regions|locations)\s*:?\s*)?(?:the\s+)?$"
)
# What may come between two places of one list.
_LIST_SEPARATOR = re.compile(r"(?i)^\s*(?:,\s*(?:and|or|&)?|and|or|&|/|\+|\|)\s*(?:(?:in|from)\s+)?(?:the\s+)?$")
# "US only", "EU-only", "(USA Only)", "US citizens only".
ONLY_WORD = re.compile(r"(?i)[\s-]only\b")
_BEFORE_ONLY = re.compile(
    r"(?i)^[\s-]*(?:(?:based|citizens?|residents?|nationals?|candidates?|applicants?|talent|hires?)[\s-]*)*$"
)


@dataclass
class Restriction:
    places: list[str]  # Empty if the posting names a place this module doesn't know.
    sentence: str


def places_after(masked: str, position: int) -> list[str] | None:
    """The list of places that starts right after position, or None."""
    spans = [s for s in place_spans(masked) if s[0] >= position]
    if not spans or not _LIST_OPENER.match(masked[position:spans[0][0]]):
        return None
    result, last_end = [spans[0][2]], spans[0][1]
    for start, end, name in spans[1:]:
        if not _LIST_SEPARATOR.match(masked[last_end:start]):
            break
        if name not in result:
            result.append(name)
        last_end = end
    return result


def places_before(masked: str, position: int) -> list[str] | None:
    """The list of places that ends right before position ("Hungary, Japan only")."""
    spans = [s for s in place_spans(masked) if s[1] <= position]
    if not spans or not _BEFORE_ONLY.match(masked[spans[-1][1]:position]):
        return None
    result, first_start = [spans[-1][2]], spans[-1][0]
    for start, end, name in reversed(spans[:-1]):
        if not _LIST_SEPARATOR.match(masked[end:first_start]):
            break
        if name not in result:
            result.insert(0, name)
        first_start = start
    return result


def _names_unknown_place(rest: str) -> bool:
    following = re.match(r"\s*(?:the\s+)?([A-Z][A-Za-z'’-]+)\b", rest)
    if not following:
        return False
    word = following.group(1)
    return word.lower() not in NOT_A_PLACE and not TZ_ABBREVIATION.fullmatch(word)


def restriction_in(sentence: str, masked: str) -> Restriction | None:
    """A restriction in one sentence, if it has one."""
    for match in RESTRICTION_TRIGGERS.finditer(masked):
        places = places_after(masked, match.end())
        if places:
            return Restriction(places, sentence)
        if _names_unknown_place(masked[match.end():]):
            return Restriction([], sentence)  # A place, but not one this module knows.
    for match in ONLY_WORD.finditer(masked):
        places = places_before(masked, match.start())
        if places:
            return Restriction(places, sentence)
    # "Must be a US citizen", "US-based candidates", "EU residents".
    for start, end, name in place_spans(masked):
        if re.match(r"(?i)[\s-]+(?:based\s+)?(?:citizens?|residents?|nationals?|permanent\s+residents?|"
                    r"work\s+authori[sz]ation|work\s+permit)\b|[\s-]+based\s+(?:candidates?|applicants?|talent|"
                    r"contractors?|individuals|professionals?|people)\b", masked[end:]):
            return Restriction(places_before(masked, end) or [name], sentence)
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


# ---------------------------------------------------------------------------
# Reading the whole description
# ---------------------------------------------------------------------------


@dataclass
class Reading:
    """What every sentence of a description says about location."""
    uncertain: list[str]
    restrictions: list[Restriction]
    worldwide: list[str]
    uncertain_why: list[str] = field(default_factory=list)  # The rule for each uncertain sentence.


def read_description(description: str) -> Reading:
    reading = Reading([], [], [])
    for sentence in sentences(description):
        masked = mask_other_places(sentence)
        why = is_uncertain(masked)
        if why:
            reading.uncertain.append(sentence)
            reading.uncertain_why.append(why)
            continue
        restriction = restriction_in(sentence, masked)
        if restriction:
            reading.restrictions.append(restriction)
        elif WORLDWIDE_CLAIM.search(masked):
            reading.worldwide.append(sentence)
    return reading


def find_restriction(description: str) -> Restriction | None:
    """The first sentence that says where the person must live or work from."""
    reading = read_description(description)
    return reading.restrictions[0] if reading.restrictions else None


def find_worldwide_claim(description: str) -> str | None:
    reading = read_description(description)
    return reading.worldwide[0] if reading.worldwide else None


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


def _is_timezone_note(text: str) -> bool:
    """True for a timezone note in a source's location field: "UTC", "EST",
    "CET +/- 3", "US timezones", "UTC-5 to UTC+1"."""
    if _is_timezone_text(text):
        return True
    rest = text
    for start, end, _ in reversed(place_spans(text)):
        rest = rest[:start] + rest[end:]
    return bool(TZ_ABBREVIATION.search(rest)) and bool(
        re.fullmatch(rf"(?:\s|[+\-−–/±:0-9]|to|hours?|{TZ_ABBREVIATION.pattern})+", rest.strip()))


def find_timezone(description: str) -> str | None:
    """The first sentence that asks for working hours in some timezone."""
    for sentence in sentences(description):
        if TZ_OFFSET.search(sentence):
            return sentence
        if TZ_WORDS.search(sentence) and TZ_REQUIREMENT.search(sentence):
            return sentence
        if re.search(r"(?i)\boverlap", sentence) and (TZ_ABBREVIATION.search(sentence) or TZ_WORDS.search(sentence)):
            return sentence
        if TZ_ABBREVIATION.search(sentence) and (HOURS.search(sentence) or TZ_REQUIREMENT.search(sentence)):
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
        if _is_timezone_note(match.group(1)):
            notes.append(match.group(1).strip())
            return ""
        return match.group(0)

    rest = re.sub(r"[(\[]([^)\]]*)[)\]]", take, text)
    parts = [part for part in re.split(r"[,;|]", rest)]
    kept = []
    for part in parts:
        if part.strip() and _is_timezone_note(part):
            notes.append(part.strip())
        else:
            kept.append(part)
    rest = ",".join(kept).strip(" ,;|-")
    return rest, ("; ".join(notes) or None)


# ---------------------------------------------------------------------------
# Putting it together
# ---------------------------------------------------------------------------


# Words in a source's location field that aren't places: "Remote, Japan",
# "US Only", "Anywhere in the world".
FILLER_WORDS = {
    "remote", "worldwide", "anywhere", "global", "globally", "fully", "only", "hybrid", "in", "the",
    "world", "work", "from", "and", "or", "of", "based", "position", "location", "locations",
}
WORLDWIDE_WORDS = {"worldwide", "anywhere", "global", "globally"}


@dataclass
class SourcePlaces:
    known: list[str]    # Canonical names of known places.
    unknown: list[str]  # Parts that name a place WFHeaven doesn't know, as written.
    worldwide: bool     # A part says nothing but "Worldwide" or "Anywhere".
    # Parts that name a known place and something else, such as "Germany
    # (contractors)". Never read as a list of places.
    mixed: list[str] = field(default_factory=list)


# Words that make a list entry a rule instead of a place's name:
# "US citizens only", "EU work permit required".
_NOT_A_NAME = re.compile(
    r"(?i)\b(?:only|except\w*|exclud\w*|outside|citizens?\w*|residents?|resid\w*|authori[sz]\w*|"
    r"visa|permit|required|eligible|must|preferred|timezones?|hours)\b")


def _looks_like_a_name(entry: str) -> bool:
    """True if a list entry could be a place's name, such as "Narnia" or
    "Saint Helena, Ascension and Tristan da Cunha": short, capitalized, no
    digits, and no word that makes it a rule."""
    return (len(entry) <= 60 and entry[:1].isupper() and len(entry.split()) <= 8
            and not re.search(r"[\d:;!?/]", entry) and not _NOT_A_NAME.search(entry))


def read_source_places(raw_places: list[str]) -> SourcePlaces:
    """Read a source's list of places with the same rules as the description:
    known names become canonical ("USA" -> "United States"), filler such as
    "Remote" is dropped, and anything else is an unknown place."""
    result = SourcePlaces([], [], False)
    for raw in raw_places:
        rest = raw
        spans = place_spans(raw, in_list=True)
        for start, end, _ in reversed(spans):
            rest = rest[:start] + " " + rest[end:]
        names = [name for _, _, name in spans]
        for name in names:
            if name not in result.known:
                result.known.append(name)
        # Any letter, accented ones too: "Réunion" is one word, not "R" and "union".
        words = [w for w in re.findall(r"[^\W\d_][\w'’.-]*", rest)]
        leftover = [w for w in words if w.lower().strip(".") not in FILLER_WORDS]
        if leftover:
            result.unknown.append(raw.strip())
            if names:
                result.mixed.append(raw.strip())
        elif not names and {w.lower() for w in words} & WORLDWIDE_WORDS:
            result.worldwide = True
    return result


def normalize_places(raw_places: list[str]) -> list[str]:
    """Known places in a source's list, as canonical names."""
    return read_source_places(raw_places).known


def _quote(sentence: str) -> str:
    return f'"{shorten(sentence)}"'


def label_location(source_scope: str, source_places: list[str], source_evidence: str,
                   description: str, source_timezone: str | None = None, title: str = "",
                   source_is_list: bool = False) -> Label:
    """Combine the source's location label with every sentence of the description.

    The safety principle: when the rules can't read a location sentence with
    confidence (a negation, an exception, a preference, an unknown place, or
    two parts of the posting that disagree), the job is `unclear`, with that
    text as evidence. The rules never guess that a job is open to you.

    Only `restricted` labels carry places. An `unclear` label never does, so
    no later code can treat unconfirmed places as true.

    source_is_list says the source field is a structured list of places,
    one place per entry, as Himalayas' locationRestrictions is. In such a
    list, an entry WFHeaven doesn't know can only add a place where the job
    is open, never take one away. So the job is `restricted` to the known
    places, and the label counts the unknown names in
    unknown_source_places. The ranker then treats the job as open only to
    a profile whose every country the list names, and as unclear to
    anyone else (ADR 0003).
    """
    timezone = find_timezone(description)
    timezone = shorten(timezone) if timezone else source_timezone
    label = _decide(source_scope, source_places, source_evidence, read_description(description),
                    source_is_list)
    scope, allowed, evidence, reason = _check_title(title, label)
    unknown = 0
    if scope == RESTRICTED and evidence == source_evidence:
        # The places came from the source's list, not from the description.
        unknown = len(read_source_places(source_places).unknown)
        if unknown:
            evidence = f"{source_evidence} (WFHeaven doesn't know {unknown} of these places)"
    return Label(scope, allowed if scope == RESTRICTED else [], timezone, evidence,
                 reason if scope == UNCLEAR else None, unknown)


def _only_extra_names(source: SourcePlaces) -> bool:
    """True if the list's unknown entries are extra place names next to
    known ones, never a known place with a qualifier or a sentence."""
    return bool(source.known) and not source.mixed and all(
        _looks_like_a_name(entry) for entry in source.unknown)


# A decision: scope, allowed places, evidence, and the reason if it's unclear.
Decision = tuple[str, list[str], str, "str | None"]


def _check_title(title: str, label: Decision) -> Decision:
    """A title such as "Project Manager - India" names where the job is. If the
    label says worldwide, or names places that don't include the title's, the
    posting disagrees with itself, so the job is unclear."""
    scope, allowed, _, _ = label
    if scope == UNCLEAR:
        return label
    places = find_places(mask_other_places(title))
    if not places:
        return label
    if scope == WORLDWIDE or not all(contained_in(place, allowed) for place in places):
        return UNCLEAR, [], f"The title names a place: {_quote(title)}", TITLE_NAMES_PLACE
    return label


def _decide(source_scope: str, source_places: list[str], source_evidence: str,
            reading: Reading, source_is_list: bool = False) -> Decision:
    source_text = " ".join(source_places)
    if is_uncertain(mask_other_places(source_text)) or EXCEPTION.search(source_text):
        return UNCLEAR, [], f"{source_evidence}: the rules can't read this safely", SOURCE_UNREADABLE

    source = read_source_places(source_places) if source_scope == RESTRICTED else SourcePlaces([], [], False)
    if source.unknown and not (source_is_list and _only_extra_names(source)):
        return (UNCLEAR, [], f"{source_evidence}: WFHeaven doesn't know the place {_quote(source.unknown[0])}",
                SOURCE_UNKNOWN_PLACE)
    if source_scope == RESTRICTED and not source.known:
        # Nothing but filler, such as "Remote" or "Anywhere".
        source_scope = WORLDWIDE if source.worldwide else UNCLEAR

    if reading.uncertain:
        return UNCLEAR, [], f"The description says: {_quote(reading.uncertain[0])}", reading.uncertain_why[0]

    restrictions = reading.restrictions
    if any(not r.places for r in restrictions):
        unknown = next(r for r in restrictions if not r.places)
        return (UNCLEAR, [], f"The description names a place WFHeaven doesn't know: {_quote(unknown.sentence)}",
                UNKNOWN_PLACE)
    if restrictions and reading.worldwide:
        return (UNCLEAR, [], f"The description disagrees with itself: {_quote(restrictions[0].sentence)} "
                             f"and {_quote(reading.worldwide[0])}", DISAGREES)
    if restrictions:
        first = restrictions[0]
        different = next((r for r in restrictions if sorted(r.places) != sorted(first.places)), None)
        if different:
            return (UNCLEAR, [], f"The description names different places: {_quote(first.sentence)} "
                                 f"and {_quote(different.sentence)}", DIFFERENT_PLACES)
        # The description may narrow the source's list, never widen it:
        # source "Germany" with "candidates based in Europe" is a conflict.
        if source_scope == RESTRICTED and not all(contained_in(p, source.known) for p in first.places):
            return (UNCLEAR, [], f"{source_evidence}, but the description says: {_quote(first.sentence)}",
                    WIDER_THAN_SOURCE)
        return RESTRICTED, narrowest(first.places), f"The description says: {_quote(first.sentence)}", None

    if source_scope == RESTRICTED:
        if reading.worldwide:
            return (UNCLEAR, [], f"{source_evidence}, but the description says: {_quote(reading.worldwide[0])}",
                    SOURCE_VS_WORLDWIDE)
        return RESTRICTED, narrowest(source.known), source_evidence, None
    if source_scope == WORLDWIDE:
        return WORLDWIDE, [], source_evidence, None
    if reading.worldwide:
        return WORLDWIDE, [], f"The description says: {_quote(reading.worldwide[0])}", None
    return UNCLEAR, [], f"{source_evidence}, and the description doesn't say where you can work from", NOT_STATED
