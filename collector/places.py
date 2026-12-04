"""Country and region names, and which countries each region covers.

Used by the location labeller (location_label.py) to find places in job
postings, and by the ranker to check whether a job is open in every country
of a profile's can_work_from list (ADR 0003).

This is data, not a complete atlas. Add countries and aliases as real postings
need them. Names that are also common words or US states, such as Georgia or
Jordan, are left out on purpose.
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
    "United Kingdom": ["UK", "U.K.", "Great Britain", "Britain", "England", "Scotland", "Wales"],
    # Middle East and Africa
    "Egypt": [], "Israel": [], "Kenya": [], "Morocco": [], "Nigeria": [], "Saudi Arabia": [],
    "South Africa": [], "Turkey": ["Türkiye", "Turkiye"], "United Arab Emirates": ["UAE"],
    # Asia and the Pacific
    "Australia": [], "Bangladesh": [], "China": ["Mainland China"], "Hong Kong": [],
    "India": [], "Indonesia": [], "Japan": [], "Malaysia": [], "New Zealand": [],
    "Pakistan": [], "Philippines": ["the Philippines"], "Singapore": [],
    "South Korea": ["Korea", "Republic of Korea"], "Sri Lanka": [], "Taiwan": [],
    "Thailand": [], "Vietnam": ["Viet Nam"],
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
MIDDLE_EAST_AFRICA = {
    "Egypt", "Israel", "Kenya", "Morocco", "Nigeria", "Saudi Arabia", "South Africa",
    "Turkey", "United Arab Emirates",
}
ASIA = {
    "Bangladesh", "China", "Hong Kong", "India", "Indonesia", "Japan", "Malaysia", "Pakistan",
    "Philippines", "Singapore", "South Korea", "Sri Lanka", "Taiwan", "Thailand", "Vietnam",
}
APAC = ASIA | {"Australia", "New Zealand"}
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
    "Central and Eastern Europe": (["CEE", "Eastern Europe", "Central Europe"], CENTRAL_EASTERN_EUROPE),
    "DACH": ([], {"Germany", "Austria", "Switzerland"}),
    "Nordics": (["Nordic countries", "Scandinavia"], {"Denmark", "Finland", "Iceland", "Norway", "Sweden"}),
    "Asia": (["Asian"], ASIA),
    "APAC": (["Asia-Pacific", "Asia Pacific", "Asia/Pacific"], APAC),
    "North America": ([], NORTH_AMERICA),
    "Latin America": (["LATAM", "LatAm", "South America", "Central America"], LATIN_AMERICA),
    "Americas": (["the Americas"], NORTH_AMERICA | LATIN_AMERICA),
    "Middle East": (["MENA"], MIDDLE_EAST_AFRICA),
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


def find_places(text: str) -> list[str]:
    """Every known country or region named in text, as canonical names, in order."""
    found: list[tuple[int, str]] = []
    taken: list[range] = []
    for pattern, canonical in _INDEX:
        for match in pattern.finditer(text):
            span = range(match.start(), match.end())
            if any(span.start < t.stop and t.start < span.stop for t in taken):
                continue  # Part of a longer name already found.
            taken.append(span)
            found.append((match.start(), canonical))
    result: list[str] = []
    for _, name in sorted(found):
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
