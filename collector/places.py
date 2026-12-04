"""Country and region names, and which countries each region covers.

Used by the location labeller (location_label.py) to find places in job
postings, and by the ranker to check whether a job is open in every country
of a profile's can_work_from list (ADR 0003).

This is data, not a complete atlas. Add countries and aliases as real postings
need them. Names that are also common words or US states, such as Georgia or
Jordan, are left out on purpose.

Sub-regions (Southeast Asia, Western Europe, and so on) follow the United
Nations geoscheme, so "Southeast Asia" never counts as the whole of Asia.
"""

from __future__ import annotations

import re

# Canonical country name -> other ways postings write it.
COUNTRIES: dict[str, list[str]] = {
    # Europe
    "Albania": [], "Austria": [], "Belgium": [], "Bosnia and Herzegovina": ["Bosnia"],
    "Bulgaria": [], "Croatia": [], "Cyprus": [], "Czechia": ["Czech Republic"],
    "Denmark": [], "Estonia": [], "Finland": [], "France": [], "Germany": [],
    "Greece": [], "Hungary": [], "Iceland": [], "Ireland": [], "Italy": [],
    "Kosovo": [], "Latvia": [], "Liechtenstein": [], "Lithuania": [], "Luxembourg": [],
    "Malta": [], "Moldova": [], "Montenegro": [], "Netherlands": ["the Netherlands", "Holland"],
    "North Macedonia": ["Macedonia"], "Norway": [], "Poland": [], "Portugal": [],
    "Romania": [], "Serbia": [], "Slovakia": [], "Slovenia": [], "Spain": [],
    "Sweden": [], "Switzerland": [], "Ukraine": [],
    "United Kingdom": ["UK", "U.K.", "Great Britain", "Britain", "England", "Scotland", "Wales",
                       "Northern Ireland"],
    # Middle East and Africa
    "Egypt": [], "Israel": [], "Kenya": [], "Morocco": [], "Nigeria": [], "Saudi Arabia": [],
    "South Africa": [], "Turkey": ["Türkiye", "Turkiye"], "United Arab Emirates": ["UAE"],
    # Asia and the Pacific
    "Australia": [], "Bangladesh": [],
    "China": ["Mainland China", "People's Republic of China", "People’s Republic of China", "PRC"],
    "Hong Kong": [],
    "India": [], "Indonesia": [], "Japan": [], "Malaysia": [], "New Zealand": [],
    "Pakistan": [], "Philippines": ["the Philippines"], "Singapore": [],
    "South Korea": ["Korea", "Republic of Korea"], "Sri Lanka": [],
    # "Republic of China" is Taiwan's official name. Without this alias, the
    # word "China" inside it would be read as the People's Republic.
    "Taiwan": ["Republic of China", "Taiwan, ROC", "Chinese Taipei"],
    "Thailand": [], "Vietnam": ["Viet Nam"],
    "Kazakhstan": [], "Kyrgyzstan": [], "Tajikistan": [], "Turkmenistan": [], "Uzbekistan": [],
    # Americas
    "Argentina": [], "Brazil": [], "Canada": [], "Chile": [], "Colombia": [],
    "Costa Rica": [], "Ecuador": [], "Guatemala": [], "Mexico": [], "Peru": [], "Uruguay": [],
    "United States": ["US", "U.S.", "USA", "U.S.A.", "United States of America", "America"],
}

EU = {
    "Austria", "Belgium", "Bulgaria", "Croatia", "Cyprus", "Czechia", "Denmark", "Estonia",
    "Finland", "France", "Germany", "Greece", "Hungary", "Ireland", "Italy", "Latvia",
    "Lithuania", "Luxembourg", "Malta", "Netherlands", "Poland", "Portugal", "Romania",
    "Slovakia", "Slovenia", "Spain", "Sweden",
}
EUROPE = EU | {
    "Albania", "Bosnia and Herzegovina", "Iceland", "Kosovo", "Liechtenstein", "Moldova",
    "Montenegro", "North Macedonia", "Norway", "Serbia", "Switzerland", "Ukraine", "United Kingdom",
}
CENTRAL_EASTERN_EUROPE = {
    "Albania", "Bosnia and Herzegovina", "Bulgaria", "Croatia", "Czechia", "Estonia", "Hungary",
    "Kosovo", "Latvia", "Lithuania", "Moldova", "Montenegro", "North Macedonia", "Poland",
    "Romania", "Serbia", "Slovakia", "Slovenia", "Ukraine",
}
# United Nations geoscheme sub-regions of Europe.
WESTERN_EUROPE = {
    "Austria", "Belgium", "France", "Germany", "Liechtenstein", "Luxembourg", "Netherlands",
    "Switzerland",
}
EASTERN_EUROPE = {"Bulgaria", "Czechia", "Hungary", "Moldova", "Poland", "Romania", "Slovakia", "Ukraine"}
NORTHERN_EUROPE = {
    "Denmark", "Estonia", "Finland", "Iceland", "Ireland", "Latvia", "Lithuania", "Norway",
    "Sweden", "United Kingdom",
}
SOUTHERN_EUROPE = {
    "Albania", "Bosnia and Herzegovina", "Croatia", "Greece", "Italy", "Kosovo", "Malta",
    "Montenegro", "North Macedonia", "Portugal", "Serbia", "Slovenia", "Spain",
}
CENTRAL_EUROPE = {
    "Austria", "Czechia", "Germany", "Hungary", "Liechtenstein", "Poland", "Slovakia",
    "Slovenia", "Switzerland",
}
MIDDLE_EAST = {"Egypt", "Israel", "Saudi Arabia", "Turkey", "United Arab Emirates"}
MIDDLE_EAST_AFRICA = MIDDLE_EAST | {"Kenya", "Morocco", "Nigeria", "South Africa"}
# United Nations geoscheme sub-regions of Asia.
EAST_ASIA = {"China", "Hong Kong", "Japan", "South Korea", "Taiwan"}
SOUTHEAST_ASIA = {"Indonesia", "Malaysia", "Philippines", "Singapore", "Thailand", "Vietnam"}
SOUTH_ASIA = {"Bangladesh", "India", "Pakistan", "Sri Lanka"}
CENTRAL_ASIA = {"Kazakhstan", "Kyrgyzstan", "Tajikistan", "Turkmenistan", "Uzbekistan"}
ASIA = EAST_ASIA | SOUTHEAST_ASIA | SOUTH_ASIA | CENTRAL_ASIA
APAC = EAST_ASIA | SOUTHEAST_ASIA | SOUTH_ASIA | {"Australia", "New Zealand"}
NORTH_AMERICA = {"United States", "Canada", "Mexico"}
LATIN_AMERICA = {
    "Argentina", "Brazil", "Chile", "Colombia", "Costa Rica", "Ecuador", "Guatemala",
    "Mexico", "Peru", "Uruguay",
}

# Region name -> (other ways postings write it, the countries it covers).
REGIONS: dict[str, tuple[list[str], set[str]]] = {
    "Europe": (["European"], EUROPE),
    "EU": (["European Union"], EU),
    "EEA": (["European Economic Area"], EU | {"Iceland", "Liechtenstein", "Norway"}),
    "EMEA": ([], EUROPE | MIDDLE_EAST_AFRICA),
    "Central and Eastern Europe": (["CEE", "Central & Eastern Europe"], CENTRAL_EASTERN_EUROPE),
    "Western Europe": (["Western European"], WESTERN_EUROPE),
    "Eastern Europe": (["Eastern European"], EASTERN_EUROPE),
    "Northern Europe": (["Northern European"], NORTHERN_EUROPE),
    "Southern Europe": (["Southern European"], SOUTHERN_EUROPE),
    "Central Europe": (["Central European"], CENTRAL_EUROPE),
    "DACH": ([], {"Germany", "Austria", "Switzerland"}),
    "Nordics": (["Nordic countries", "Scandinavia"], {"Denmark", "Finland", "Iceland", "Norway", "Sweden"}),
    "Asia": (["Asian"], ASIA),
    "East Asia": (["East Asian"], EAST_ASIA),
    "Southeast Asia": (["South-East Asia", "South East Asia", "Southeast Asian", "South-East Asian", "SEA"],
                       SOUTHEAST_ASIA),
    "South Asia": (["South Asian"], SOUTH_ASIA),
    "Central Asia": (["Central Asian"], CENTRAL_ASIA),
    "APAC": (["Asia-Pacific", "Asia Pacific", "Asia/Pacific"], APAC),
    "North America": ([], NORTH_AMERICA),
    "Latin America": (["LATAM", "LatAm", "South America", "Central America"], LATIN_AMERICA),
    "Americas": (["the Americas"], NORTH_AMERICA | LATIN_AMERICA),
    "Middle East": ([], MIDDLE_EAST),
    "MENA": (["Middle East and North Africa"], MIDDLE_EAST | {"Morocco"}),
}


def _alias_pattern(alias: str) -> str:
    """Short all-capital aliases (US, UK, EU, NA) must match exactly, so the
    word "us" in "join us" isn't read as the United States."""
    escaped = re.escape(alias).replace(r"\ ", r"[\s-]+")
    if alias.replace(".", "").isupper() and len(alias.replace(".", "")) <= 4:
        return rf"(?<![A-Za-z]){escaped}(?![A-Za-z])"
    return rf"(?i:(?<![A-Za-z]){escaped}(?![A-Za-z]))"


def _build_index() -> list[tuple[re.Pattern, str]]:
    names: list[tuple[str, str]] = []
    for canonical, aliases in COUNTRIES.items():
        names += [(canonical, canonical)] + [(alias, canonical) for alias in aliases]
    for canonical, (aliases, _) in REGIONS.items():
        names += [(canonical, canonical)] + [(alias, canonical) for alias in aliases]
    # Longest first, so "United States of America" wins over "America".
    names.sort(key=lambda pair: len(pair[0]), reverse=True)
    return [(re.compile(_alias_pattern(alias)), canonical) for alias, canonical in names]


_INDEX = _build_index()

# A compass word in front of a known name makes a different place: "North
# Korea" isn't South Korea, and "Northeast Asia" isn't all of Asia. Unless the
# whole name is in the table, such a match is dropped, so the labeller treats
# it as a place it doesn't know.
_DIRECTION_BEFORE = re.compile(
    r"(?i)(?:north|south|east|west|central|northern|southern|eastern|western|"
    r"north-?east(?:ern)?|north-?west(?:ern)?|south-?east(?:ern)?|south-?west(?:ern)?|sub-saharan)[\s-]+$"
)


def place_spans(text: str) -> list[tuple[int, int, str]]:
    """(start, end, canonical name) for every known place in text, in order."""
    found: list[tuple[int, int, str]] = []
    for pattern, canonical in _INDEX:
        for match in pattern.finditer(text):
            if any(match.start() < end and start < match.end() for start, end, _ in found):
                continue  # Part of a longer name already found.
            if _DIRECTION_BEFORE.search(text[max(0, match.start() - 16):match.start()]):
                continue
            found.append((match.start(), match.end(), canonical))
    return sorted(found)


def find_places(text: str) -> list[str]:
    """Every known country or region named in text, as canonical names, in order."""
    result: list[str] = []
    for _, _, name in place_spans(text):
        if name not in result:
            result.append(name)
    return result


def canonical_country(name: str) -> str | None:
    """The canonical country name for a profile entry, or None if unknown."""
    places = [p for p in find_places(name) if p in COUNTRIES]
    return places[0] if len(places) == 1 else None


def covers(allowed: list[str], country: str) -> bool:
    """True if a job open in `allowed` places is open to someone in `country`."""
    for place in allowed:
        if place == country:
            return True
        if place in REGIONS and country in REGIONS[place][1]:
            return True
    return False
