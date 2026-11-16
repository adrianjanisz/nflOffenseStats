"""The 32 NFL teams, keyed by nflverse abbreviation."""

TEAMS = {
    "ARI": "Arizona Cardinals",
    "ATL": "Atlanta Falcons",
    "BAL": "Baltimore Ravens",
    "BUF": "Buffalo Bills",
    "CAR": "Carolina Panthers",
    "CHI": "Chicago Bears",
    "CIN": "Cincinnati Bengals",
    "CLE": "Cleveland Browns",
    "DAL": "Dallas Cowboys",
    "DEN": "Denver Broncos",
    "DET": "Detroit Lions",
    "GB": "Green Bay Packers",
    "HOU": "Houston Texans",
    "IND": "Indianapolis Colts",
    "JAX": "Jacksonville Jaguars",
    "KC": "Kansas City Chiefs",
    "LA": "Los Angeles Rams",
    "LAC": "Los Angeles Chargers",
    "LV": "Las Vegas Raiders",
    "MIA": "Miami Dolphins",
    "MIN": "Minnesota Vikings",
    "NE": "New England Patriots",
    "NO": "New Orleans Saints",
    "NYG": "New York Giants",
    "NYJ": "New York Jets",
    "PHI": "Philadelphia Eagles",
    "PIT": "Pittsburgh Steelers",
    "SEA": "Seattle Seahawks",
    "SF": "San Francisco 49ers",
    "TB": "Tampa Bay Buccaneers",
    "TEN": "Tennessee Titans",
    "WAS": "Washington Commanders",
}

NAME_TO_ABBR = {name.lower(): abbr for abbr, name in TEAMS.items()}


def abbr_from_name(name: str) -> str | None:
    return NAME_TO_ABBR.get(name.strip().lower())


SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def name_key(name: str | None) -> str:
    """Name for matching players across sources: lowercase letters only, no Jr./III suffix.
    "Kenneth Walker III" -> "kennethwalker", "Amon-Ra St. Brown" -> "amonrastbrown"."""
    if not name:
        return ""
    words = [w for w in "".join(c if c.isalpha() or c.isspace() else "" for c in name.lower().replace("-", " ")).split()
             if w not in SUFFIXES]
    return "".join(words)


def last_name_key(name: str | None) -> str:
    """Last name only (suffix dropped), for nicknames: "Bam Knight" and "Zonovan Knight" -> "knight"."""
    words = [w for w in (name or "").replace("-", " ").split() if name_key(w)]
    return name_key(words[-1]) if words else ""
