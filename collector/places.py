"""Country and region names, and which countries each region covers.

Used by the location labeller (location_label.py) to find places in job
postings, and by the ranker to check whether a job is open in every country
of a profile's can_work_from list (ADR 0003).

COUNTRIES has every country and territory in ISO 3166-1, plus Kosovo,
under the short name job boards use, with the other ways postings write it: "Korea,
Republic of", "Türkiye", "Côte d'Ivoire". SUBREGION gives each one its
United Nations geoscheme sub-region, so "Southeast Asia" never counts as
the whole of Asia.

A few names are also common words, first names, or US states: Georgia,
Jordan, Chad, Jersey, and "Reunion" without its accent. In a description,
"based in Georgia" may mean the US state, so these are read only where a
field lists places (a source's location field, a profile), never in free
text. See SOURCE_ONLY.

The broad regions (Europe, EMEA, APAC, and the others) cover only
countries a posting that names the region clearly means. Countries under
broad international sanctions (SANCTIONED) are in no region: a job open to
someone in Russia or Iran names that country.
"""

from __future__ import annotations

import re

# United Nations geoscheme sub-regions (M49).
N_AFRICA, E_AFRICA, M_AFRICA, S_AFRICA, W_AFRICA = (
    "Northern Africa", "Eastern Africa", "Middle Africa", "Southern Africa", "Western Africa")
CARIBBEAN, C_AMERICA, S_AMERICA, N_AMERICA = "Caribbean", "Central America", "South America", "Northern America"
C_ASIA, E_ASIA, SE_ASIA, S_ASIA, W_ASIA = (
    "Central Asia", "Eastern Asia", "South-eastern Asia", "Southern Asia", "Western Asia")
E_EUROPE, N_EUROPE, S_EUROPE, W_EUROPE = "Eastern Europe", "Northern Europe", "Southern Europe", "Western Europe"
AUS_NZ, MELANESIA, MICRONESIA, POLYNESIA = "Australia and New Zealand", "Melanesia", "Micronesia", "Polynesia"
ANTARCTICA = "Antarctica"

# (canonical name, UN sub-region, other ways postings write it), for every
# entry in ISO 3166-1. The canonical names are what profiles and the sign-up
# page use, so keep them stable.
_TABLE: list[tuple[str, str, list[str]]] = [
    # Africa
    ("Algeria", N_AFRICA, []), ("Egypt", N_AFRICA, []), ("Libya", N_AFRICA, []),
    ("Morocco", N_AFRICA, []), ("Sudan", N_AFRICA, []), ("Tunisia", N_AFRICA, []),
    ("Western Sahara", N_AFRICA, []),
    ("Burundi", E_AFRICA, []), ("Comoros", E_AFRICA, []), ("Djibouti", E_AFRICA, []),
    ("Eritrea", E_AFRICA, []), ("Ethiopia", E_AFRICA, []), ("Kenya", E_AFRICA, []),
    ("Madagascar", E_AFRICA, []), ("Malawi", E_AFRICA, []), ("Mauritius", E_AFRICA, []),
    ("Mayotte", E_AFRICA, []), ("Mozambique", E_AFRICA, []), ("Réunion", E_AFRICA, ["Reunion"]),
    ("Rwanda", E_AFRICA, []), ("Seychelles", E_AFRICA, []), ("Somalia", E_AFRICA, []),
    ("South Sudan", E_AFRICA, []), ("Tanzania", E_AFRICA, ["Tanzania, United Republic of"]),
    ("Uganda", E_AFRICA, []), ("Zambia", E_AFRICA, []), ("Zimbabwe", E_AFRICA, []),
    ("British Indian Ocean Territory", E_AFRICA, []),
    ("French Southern Territories", E_AFRICA, ["French Southern and Antarctic Lands"]),
    ("Angola", M_AFRICA, []), ("Cameroon", M_AFRICA, []), ("Central African Republic", M_AFRICA, []),
    ("Chad", M_AFRICA, []),
    ("Republic of the Congo", M_AFRICA, ["Congo", "Congo-Brazzaville", "Congo, Republic of the"]),
    ("Democratic Republic of the Congo", M_AFRICA, [
        "DR Congo", "DRC", "Congo-Kinshasa", "Congo, The Democratic Republic of the",
        "Congo, Democratic Republic of the", "Congo (DRC)"]),
    ("Equatorial Guinea", M_AFRICA, []), ("Gabon", M_AFRICA, []),
    ("São Tomé and Príncipe", M_AFRICA, ["Sao Tome and Principe"]),
    ("Botswana", S_AFRICA, []), ("Eswatini", S_AFRICA, ["Swaziland"]), ("Lesotho", S_AFRICA, []),
    ("Namibia", S_AFRICA, []), ("South Africa", S_AFRICA, []),
    ("Benin", W_AFRICA, []), ("Burkina Faso", W_AFRICA, []), ("Cabo Verde", W_AFRICA, ["Cape Verde"]),
    ("Côte d'Ivoire", W_AFRICA, ["Côte d’Ivoire", "Cote d'Ivoire", "Cote d’Ivoire", "Ivory Coast"]),
    ("Gambia", W_AFRICA, ["The Gambia"]), ("Ghana", W_AFRICA, []), ("Guinea", W_AFRICA, []),
    ("Guinea-Bissau", W_AFRICA, []), ("Liberia", W_AFRICA, []), ("Mali", W_AFRICA, []),
    ("Mauritania", W_AFRICA, []), ("Niger", W_AFRICA, []), ("Nigeria", W_AFRICA, []),
    ("Saint Helena", W_AFRICA, ["Saint Helena, Ascension and Tristan da Cunha"]),
    ("Senegal", W_AFRICA, []), ("Sierra Leone", W_AFRICA, []), ("Togo", W_AFRICA, []),
    # The Americas
    ("Anguilla", CARIBBEAN, []), ("Antigua and Barbuda", CARIBBEAN, []), ("Aruba", CARIBBEAN, []),
    ("Bahamas", CARIBBEAN, ["The Bahamas"]), ("Barbados", CARIBBEAN, []),
    ("Bonaire, Sint Eustatius and Saba", CARIBBEAN, ["Caribbean Netherlands", "Bonaire"]),
    ("British Virgin Islands", CARIBBEAN, ["Virgin Islands, British"]),
    ("Cayman Islands", CARIBBEAN, []), ("Cuba", CARIBBEAN, []),
    ("Curaçao", CARIBBEAN, ["Curacao"]), ("Dominica", CARIBBEAN, []),
    ("Dominican Republic", CARIBBEAN, []), ("Grenada", CARIBBEAN, []),
    ("Guadeloupe", CARIBBEAN, []), ("Haiti", CARIBBEAN, []), ("Jamaica", CARIBBEAN, []),
    ("Martinique", CARIBBEAN, []), ("Montserrat", CARIBBEAN, []), ("Puerto Rico", CARIBBEAN, []),
    ("Saint Barthélemy", CARIBBEAN, ["Saint Barthelemy", "St. Barthélemy", "St Barthélemy"]),
    ("Saint Kitts and Nevis", CARIBBEAN, ["St. Kitts and Nevis", "St Kitts and Nevis"]),
    ("Saint Lucia", CARIBBEAN, ["St. Lucia", "St Lucia"]),
    ("Saint Martin", CARIBBEAN, ["Saint Martin (French part)", "St. Martin", "St Martin"]),
    ("Saint Vincent and the Grenadines", CARIBBEAN, [
        "St. Vincent and the Grenadines", "St Vincent and the Grenadines"]),
    ("Sint Maarten", CARIBBEAN, ["Sint Maarten (Dutch part)"]),
    ("Trinidad and Tobago", CARIBBEAN, []), ("Turks and Caicos Islands", CARIBBEAN, []),
    ("U.S. Virgin Islands", CARIBBEAN, ["US Virgin Islands", "Virgin Islands, U.S."]),
    ("Belize", C_AMERICA, []), ("Costa Rica", C_AMERICA, []), ("El Salvador", C_AMERICA, []),
    ("Guatemala", C_AMERICA, []), ("Honduras", C_AMERICA, []), ("Mexico", C_AMERICA, []),
    ("Nicaragua", C_AMERICA, []), ("Panama", C_AMERICA, []),
    ("Argentina", S_AMERICA, []),
    ("Bolivia", S_AMERICA, ["Bolivia, Plurinational State of", "Plurinational State of Bolivia"]),
    ("Bouvet Island", S_AMERICA, []), ("Brazil", S_AMERICA, []), ("Chile", S_AMERICA, []),
    ("Colombia", S_AMERICA, []), ("Ecuador", S_AMERICA, []),
    ("Falkland Islands", S_AMERICA, ["Falkland Islands (Malvinas)"]),
    ("French Guiana", S_AMERICA, []), ("Guyana", S_AMERICA, []), ("Paraguay", S_AMERICA, []),
    ("Peru", S_AMERICA, []),
    ("South Georgia and the South Sandwich Islands", S_AMERICA, []),
    ("Suriname", S_AMERICA, []), ("Uruguay", S_AMERICA, []),
    ("Venezuela", S_AMERICA, ["Venezuela, Bolivarian Republic of", "Bolivarian Republic of Venezuela"]),
    ("Bermuda", N_AMERICA, []), ("Canada", N_AMERICA, []), ("Greenland", N_AMERICA, []),
    ("Saint Pierre and Miquelon", N_AMERICA, ["St. Pierre and Miquelon"]),
    # Not "America" on its own: postings use it for the United States, for the
    # Americas, and in company names, so it can't be read safely.
    ("United States", N_AMERICA, ["US", "U.S.", "USA", "U.S.A.", "United States of America"]),
    # Asia
    ("Kazakhstan", C_ASIA, []), ("Kyrgyzstan", C_ASIA, []), ("Tajikistan", C_ASIA, []),
    ("Turkmenistan", C_ASIA, []), ("Uzbekistan", C_ASIA, []),
    ("China", E_ASIA, ["Mainland China", "People's Republic of China", "People’s Republic of China", "PRC"]),
    ("Hong Kong", E_ASIA, ["Hong Kong SAR", "Hong Kong SAR, China"]),
    ("Japan", E_ASIA, []), ("Macao", E_ASIA, ["Macau", "Macao SAR"]), ("Mongolia", E_ASIA, []),
    ("North Korea", E_ASIA, ["Korea, Democratic People's Republic of", "Democratic People's Republic of Korea",
                             "DPRK"]),
    ("South Korea", E_ASIA, ["Korea", "Republic of Korea", "Korea, Republic of"]),
    # "Republic of China" is Taiwan's official name. Without this alias, the
    # word "China" inside it would be read as the People's Republic.
    ("Taiwan", E_ASIA, ["Republic of China", "Taiwan, ROC", "Chinese Taipei", "Taiwan, Province of China"]),
    ("Brunei", SE_ASIA, ["Brunei Darussalam"]), ("Cambodia", SE_ASIA, []),
    ("Indonesia", SE_ASIA, []), ("Laos", SE_ASIA, ["Lao People's Democratic Republic", "Lao PDR"]),
    ("Malaysia", SE_ASIA, []), ("Myanmar", SE_ASIA, ["Burma"]),
    ("Philippines", SE_ASIA, ["the Philippines"]), ("Singapore", SE_ASIA, []),
    ("Thailand", SE_ASIA, []), ("Timor-Leste", SE_ASIA, ["East Timor"]),
    ("Vietnam", SE_ASIA, ["Viet Nam"]),
    ("Afghanistan", S_ASIA, []), ("Bangladesh", S_ASIA, []), ("Bhutan", S_ASIA, []),
    ("India", S_ASIA, []), ("Iran", S_ASIA, ["Iran, Islamic Republic of", "Islamic Republic of Iran"]),
    ("Maldives", S_ASIA, []), ("Nepal", S_ASIA, []), ("Pakistan", S_ASIA, []), ("Sri Lanka", S_ASIA, []),
    ("Armenia", W_ASIA, []), ("Azerbaijan", W_ASIA, []), ("Bahrain", W_ASIA, []),
    ("Cyprus", W_ASIA, []), ("Georgia", W_ASIA, []), ("Iraq", W_ASIA, []), ("Israel", W_ASIA, []),
    ("Jordan", W_ASIA, []), ("Kuwait", W_ASIA, []), ("Lebanon", W_ASIA, []), ("Oman", W_ASIA, []),
    ("Palestine", W_ASIA, ["Palestine, State of", "State of Palestine"]), ("Qatar", W_ASIA, []),
    ("Saudi Arabia", W_ASIA, []), ("Syria", W_ASIA, ["Syrian Arab Republic"]),
    ("Turkey", W_ASIA, ["Türkiye", "Turkiye"]), ("United Arab Emirates", W_ASIA, ["UAE"]),
    ("Yemen", W_ASIA, []),
    # Europe
    ("Belarus", E_EUROPE, []), ("Bulgaria", E_EUROPE, []), ("Czechia", E_EUROPE, ["Czech Republic"]),
    ("Hungary", E_EUROPE, []), ("Moldova", E_EUROPE, ["Moldova, Republic of", "Republic of Moldova"]),
    ("Poland", E_EUROPE, []), ("Romania", E_EUROPE, []), ("Russia", E_EUROPE, ["Russian Federation"]),
    ("Slovakia", E_EUROPE, []), ("Ukraine", E_EUROPE, []),
    ("Åland Islands", N_EUROPE, ["Aland Islands"]), ("Denmark", N_EUROPE, []), ("Estonia", N_EUROPE, []),
    ("Faroe Islands", N_EUROPE, []), ("Finland", N_EUROPE, []), ("Guernsey", N_EUROPE, []),
    ("Iceland", N_EUROPE, []), ("Ireland", N_EUROPE, []), ("Isle of Man", N_EUROPE, []),
    ("Jersey", N_EUROPE, []), ("Latvia", N_EUROPE, []), ("Lithuania", N_EUROPE, []),
    ("Norway", N_EUROPE, []), ("Svalbard and Jan Mayen", N_EUROPE, []), ("Sweden", N_EUROPE, []),
    ("United Kingdom", N_EUROPE, ["UK", "U.K.", "Great Britain", "Britain", "England", "Scotland", "Wales",
                                  "Northern Ireland",
                                  "United Kingdom of Great Britain and Northern Ireland"]),
    ("Albania", S_EUROPE, []), ("Andorra", S_EUROPE, []),
    ("Bosnia and Herzegovina", S_EUROPE, ["Bosnia", "Bosnia & Herzegovina"]), ("Croatia", S_EUROPE, []),
    ("Gibraltar", S_EUROPE, []), ("Greece", S_EUROPE, []), ("Italy", S_EUROPE, []),
    ("Kosovo", S_EUROPE, []), ("Malta", S_EUROPE, []), ("Montenegro", S_EUROPE, []),
    ("North Macedonia", S_EUROPE, ["Macedonia"]), ("Portugal", S_EUROPE, []),
    ("San Marino", S_EUROPE, []), ("Serbia", S_EUROPE, []), ("Slovenia", S_EUROPE, []),
    ("Spain", S_EUROPE, []), ("Vatican City", S_EUROPE, ["Holy See", "Holy See (Vatican City State)"]),
    ("Austria", W_EUROPE, []), ("Belgium", W_EUROPE, []), ("France", W_EUROPE, []),
    ("Germany", W_EUROPE, []), ("Liechtenstein", W_EUROPE, []), ("Luxembourg", W_EUROPE, []),
    ("Monaco", W_EUROPE, []), ("Netherlands", W_EUROPE, ["the Netherlands", "Holland"]),
    ("Switzerland", W_EUROPE, []),
    # Oceania
    ("Australia", AUS_NZ, []), ("Christmas Island", AUS_NZ, []),
    ("Cocos (Keeling) Islands", AUS_NZ, ["Cocos Islands"]),
    ("Heard Island and McDonald Islands", AUS_NZ, []), ("New Zealand", AUS_NZ, []),
    ("Norfolk Island", AUS_NZ, []),
    ("Fiji", MELANESIA, []), ("New Caledonia", MELANESIA, []), ("Papua New Guinea", MELANESIA, []),
    ("Solomon Islands", MELANESIA, []), ("Vanuatu", MELANESIA, []),
    ("Guam", MICRONESIA, []), ("Kiribati", MICRONESIA, []), ("Marshall Islands", MICRONESIA, []),
    ("Micronesia", MICRONESIA, ["Micronesia, Federated States of", "Federated States of Micronesia"]),
    ("Nauru", MICRONESIA, []), ("Northern Mariana Islands", MICRONESIA, []), ("Palau", MICRONESIA, []),
    ("United States Minor Outlying Islands", MICRONESIA, []),
    ("American Samoa", POLYNESIA, []), ("Cook Islands", POLYNESIA, []),
    ("French Polynesia", POLYNESIA, []), ("Niue", POLYNESIA, []),
    ("Pitcairn Islands", POLYNESIA, ["Pitcairn"]), ("Samoa", POLYNESIA, []), ("Tokelau", POLYNESIA, []),
    ("Tonga", POLYNESIA, []), ("Tuvalu", POLYNESIA, []), ("Wallis and Futuna", POLYNESIA, []),
    ("Antarctica", ANTARCTICA, []),
]

# Canonical country name -> other ways postings write it.
COUNTRIES: dict[str, list[str]] = {name: aliases for name, _, aliases in _TABLE}
# Canonical country name -> its United Nations geoscheme sub-region.
SUBREGION: dict[str, str] = {name: region for name, region, _ in _TABLE}

# Names that are also common words, first names, or US states. They're read
# only in lists of places: a source's location field and a profile.
SOURCE_ONLY = {"Georgia", "Jordan", "Chad", "Jersey", "Reunion"}

# In no region: a posting that says "Europe" or "EMEA" rarely means these.
SANCTIONED = {"Belarus", "Cuba", "Iran", "North Korea", "Russia", "Syria"}


def _in(*subregions: str) -> set[str]:
    return {name for name, region in SUBREGION.items() if region in subregions} - SANCTIONED


# Major cities -> the country they're in. A city is its own place: a job open
# only in Budapest isn't open everywhere in Hungary, so it doesn't count for
# a can_work_from entry of Hungary. Cities are here so that "must reside in
# Tokyo" is read as a known, narrow place instead of an unknown one.
CITIES: dict[str, tuple[list[str], str]] = {
    "Budapest": ([], "Hungary"), "Debrecen": ([], "Hungary"), "Szeged": ([], "Hungary"),
    "Tokyo": ([], "Japan"), "Osaka": ([], "Japan"), "Yokohama": ([], "Japan"), "Kyoto": ([], "Japan"),
    "Nagoya": ([], "Japan"), "Fukuoka": ([], "Japan"), "Sapporo": ([], "Japan"),
    "Taipei": (["Taipei City"], "Taiwan"), "New Taipei": (["New Taipei City"], "Taiwan"),
    "Taichung": ([], "Taiwan"), "Kaohsiung": ([], "Taiwan"), "Hsinchu": ([], "Taiwan"),
    "London": ([], "United Kingdom"), "Berlin": ([], "Germany"), "Munich": ([], "Germany"),
    "Paris": ([], "France"), "Amsterdam": ([], "Netherlands"), "Madrid": ([], "Spain"),
    "Barcelona": ([], "Spain"), "Lisbon": ([], "Portugal"), "Warsaw": ([], "Poland"),
    "Prague": ([], "Czechia"), "Vienna": ([], "Austria"), "Dublin": ([], "Ireland"),
    "Bucharest": ([], "Romania"), "Seoul": ([], "South Korea"), "Bangalore": (["Bengaluru"], "India"),
    "Manila": ([], "Philippines"), "Sydney": ([], "Australia"), "Melbourne": ([], "Australia"),
    "Toronto": ([], "Canada"), "Vancouver": ([], "Canada"), "Mexico City": ([], "Mexico"),
    "New York": (["New York City", "NYC"], "United States"), "San Francisco": (["SF Bay Area"], "United States"),
}

EU = {
    "Austria", "Belgium", "Bulgaria", "Croatia", "Cyprus", "Czechia", "Denmark", "Estonia",
    "Finland", "France", "Germany", "Greece", "Hungary", "Ireland", "Italy", "Latvia",
    "Lithuania", "Luxembourg", "Malta", "Netherlands", "Poland", "Portugal", "Romania",
    "Slovakia", "Slovenia", "Spain", "Sweden",
}
# Europe: the UN's four European sub-regions, plus Cyprus (in the EU), minus
# the sanctioned countries.
WESTERN_EUROPE = _in(W_EUROPE)
EASTERN_EUROPE = _in(E_EUROPE)
NORTHERN_EUROPE = _in(N_EUROPE)
SOUTHERN_EUROPE = _in(S_EUROPE)
EUROPE = WESTERN_EUROPE | EASTERN_EUROPE | NORTHERN_EUROPE | SOUTHERN_EUROPE | {"Cyprus"}
CENTRAL_EASTERN_EUROPE = {
    "Albania", "Bosnia and Herzegovina", "Bulgaria", "Croatia", "Czechia", "Estonia", "Hungary",
    "Kosovo", "Latvia", "Lithuania", "Moldova", "Montenegro", "North Macedonia", "Poland",
    "Romania", "Serbia", "Slovakia", "Slovenia", "Ukraine",
}
CENTRAL_EUROPE = {
    "Austria", "Czechia", "Germany", "Hungary", "Liechtenstein", "Poland", "Slovakia",
    "Slovenia", "Switzerland",
}
MIDDLE_EAST = {
    "Bahrain", "Egypt", "Iraq", "Israel", "Jordan", "Kuwait", "Lebanon", "Oman", "Palestine",
    "Qatar", "Saudi Arabia", "Turkey", "United Arab Emirates", "Yemen",
} - SANCTIONED
NORTH_AFRICA = _in(N_AFRICA)
AFRICA = _in(N_AFRICA, E_AFRICA, M_AFRICA, S_AFRICA, W_AFRICA)
MIDDLE_EAST_AFRICA = MIDDLE_EAST | AFRICA
# United Nations geoscheme sub-regions of Asia.
EAST_ASIA = _in(E_ASIA)
SOUTHEAST_ASIA = _in(SE_ASIA)
SOUTH_ASIA = _in(S_ASIA)
CENTRAL_ASIA = _in(C_ASIA)
ASIA = EAST_ASIA | SOUTHEAST_ASIA | SOUTH_ASIA | CENTRAL_ASIA
OCEANIA = _in(AUS_NZ, MELANESIA, MICRONESIA, POLYNESIA)
APAC = EAST_ASIA | SOUTHEAST_ASIA | SOUTH_ASIA | OCEANIA
# What postings mean by North America: not Greenland or Bermuda.
NORTH_AMERICA = {"United States", "Canada", "Mexico"}
CENTRAL_AMERICA = _in(C_AMERICA)
SOUTH_AMERICA = _in(S_AMERICA)
CARIBBEAN_COUNTRIES = _in(CARIBBEAN)
# Spanish- and Portuguese-speaking countries: not Belize, Guyana, Suriname,
# or the overseas territories.
LATIN_AMERICA = {
    "Argentina", "Bolivia", "Brazil", "Chile", "Colombia", "Costa Rica", "Dominican Republic",
    "Ecuador", "El Salvador", "Guatemala", "Honduras", "Mexico", "Nicaragua", "Panama", "Paraguay",
    "Peru", "Puerto Rico", "Uruguay", "Venezuela",
}
AMERICAS = _in(CARIBBEAN, C_AMERICA, S_AMERICA, N_AMERICA)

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
    "Oceania": ([], OCEANIA),
    "North America": ([], NORTH_AMERICA),
    "Latin America": (["LATAM", "LatAm"], LATIN_AMERICA),
    "South America": (["South American"], SOUTH_AMERICA),
    "Central America": (["Central American"], CENTRAL_AMERICA),
    "Caribbean": (["the Caribbean"], CARIBBEAN_COUNTRIES),
    "Americas": (["the Americas"], AMERICAS),
    # "Greater China" is used here in its business sense, as job postings use
    # it: mainland China, Hong Kong, Macao, and Taiwan. It never covers Japan.
    "Greater China": ([], {"China", "Hong Kong", "Macao", "Taiwan"}),
    "Middle East": ([], MIDDLE_EAST),
    "MENA": (["Middle East and North Africa"], MIDDLE_EAST | NORTH_AFRICA),
    "Africa": (["African"], AFRICA),
    "North Africa": (["North African", "Northern Africa"], NORTH_AFRICA),
    "Sub-Saharan Africa": (["Sub Saharan Africa"], AFRICA - NORTH_AFRICA),
}


def _alias_pattern(alias: str) -> str:
    """Short all-capital aliases (US, UK, EU, NA) must match exactly, so the
    word "us" in "join us" isn't read as the United States."""
    escaped = re.escape(alias).replace(r"\ ", r"[\s-]+")
    # Any letter, accented ones too, so "Réunion" is one word.
    letter = r"[^\W\d_]"
    if alias.replace(".", "").isupper() and len(alias.replace(".", "")) <= 4:
        return rf"(?<!{letter}){escaped}(?!{letter})"
    return rf"(?i:(?<!{letter}){escaped}(?!{letter}))"


def _build_index(in_list: bool) -> list[tuple[re.Pattern, str]]:
    names: list[tuple[str, str]] = []
    for canonical, aliases in COUNTRIES.items():
        names += [(canonical, canonical)] + [(alias, canonical) for alias in aliases]
    for canonical, (aliases, _) in REGIONS.items():
        names += [(canonical, canonical)] + [(alias, canonical) for alias in aliases]
    for canonical, (aliases, _) in CITIES.items():
        names += [(canonical, canonical)] + [(alias, canonical) for alias in aliases]
    if not in_list:
        names = [(alias, canonical) for alias, canonical in names if alias not in SOURCE_ONLY]
    # Longest first, so "United States of America" wins over "America".
    names.sort(key=lambda pair: len(pair[0]), reverse=True)
    return [(re.compile(_alias_pattern(alias)), canonical) for alias, canonical in names]


_INDEX = _build_index(in_list=False)  # For free text, such as a description.
_LIST_INDEX = _build_index(in_list=True)  # For a list of places, such as a source's location field.

# A compass word or "New" in front of a known name makes a different place:
# "North Korea" isn't South Korea, "New Mexico" isn't Mexico, and "Northeast
# Asia" isn't all of Asia. Unless the whole name is in the table, such a match
# is dropped, so the labeller treats it as a place it doesn't know.
_DIRECTION_BEFORE = re.compile(
    r"(?i)(?:new|north|south|east|west|central|northern|southern|eastern|western|"
    r"north-?east(?:ern)?|north-?west(?:ern)?|south-?east(?:ern)?|south-?west(?:ern)?|sub-saharan)[\s-]+$"
)


def place_spans(text: str, in_list: bool = False) -> list[tuple[int, int, str]]:
    """(start, end, canonical name) for every known place in text, in order.
    With in_list, text is one entry of a list of places, so the SOURCE_ONLY
    names, such as Georgia, are read too."""
    found: list[tuple[int, int, str]] = []
    for pattern, canonical in _LIST_INDEX if in_list else _INDEX:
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
    places = list(dict.fromkeys(p for _, _, p in place_spans(name, in_list=True) if p in COUNTRIES))
    return places[0] if len(places) == 1 else None


def narrowest(places: list[str]) -> list[str]:
    """Drop a country when a city in it is also listed: "Taipei, Taiwan" means
    the city of Taipei, not all of Taiwan."""
    city_countries = {CITIES[p][1] for p in places if p in CITIES}
    return [p for p in places if p not in city_countries]


def countries_in(place: str) -> set[str]:
    """The countries a place stands for. A city stands for nothing wider
    than itself, so it returns an empty set."""
    if place in COUNTRIES:
        return {place}
    if place in REGIONS:
        return set(REGIONS[place][1])
    return set()


def contained_in(place: str, allowed: list[str]) -> bool:
    """True if place is the same as, or inside, the places in allowed:
    Budapest is inside Hungary, Hungary inside the EU, the EU inside EMEA."""
    if place in allowed:
        return True
    if place in CITIES:
        return contained_in(CITIES[place][1], allowed)
    inside = countries_in(place)
    wider: set[str] = set()
    for other in allowed:
        wider |= countries_in(other)
    return bool(inside) and inside <= wider


def covers(allowed: list[str], country: str) -> bool:
    """True if a job open in `allowed` places is open to someone in `country`."""
    for place in allowed:
        if place == country:
            return True
        if place in REGIONS and country in REGIONS[place][1]:
            return True
    return False


if __name__ == "__main__":
    # The country list the demo's sign-up page offers. Regenerate it after
    # adding a country: python3 collector/places.py > demo/public/countries.json
    import json

    print(json.dumps(sorted(COUNTRIES), indent=1, ensure_ascii=False))
