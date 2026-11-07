"""Yahoo Fantasy "points against" page (season-to-date only).

There is no official endpoint for this page, so this scraper is a secondary
cross-check. Keep requests rare (the ingest job runs at most a few times a day).
"""
import re
import time

import httpx
from bs4 import BeautifulSoup

from .. import config
from ..teams import abbr_from_name


def fetch_html(season: int, pos: str, mode: str = "average") -> str:
    r = httpx.get(
        config.YAHOO_URL,
        params={"season": season, "pos": pos, "mode": mode},
        headers={"User-Agent": config.HTTP_USER_AGENT},
        timeout=30,
        follow_redirects=True,
    )
    r.raise_for_status()
    return r.text


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _num(text: str) -> float | None:
    text = text.replace(",", "").strip()
    try:
        return float(text)
    except ValueError:
        return None


def parse_table(html: str) -> list[dict]:
    """Parse table#statTable0 into rows: {team, rank, pts_against, stats{group_label: value}}."""
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", id="statTable0")
    if table is None:
        raise ValueError("Yahoo page layout changed: table#statTable0 not found")

    header_rows = table.find("thead").find_all("tr")
    # Expand the group row (Passing, Rushing, ...) using colspan so it lines up with labels.
    groups: list[str] = []
    for cell in header_rows[0].find_all(["th", "td"]):
        groups += [cell.get_text(" ", strip=True)] * int(cell.get("colspan", 1))
    labels = [c.get_text(" ", strip=True) for c in header_rows[-1].find_all(["th", "td"])]
    if len(groups) != len(labels):
        groups = [""] * len(labels)
    keys = [_slug(f"{g} {l}") if g else _slug(l) for g, l in zip(groups, labels)]

    rows = []
    for tr in table.find("tbody").find_all("tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(cells) != len(keys):
            continue
        team_name = re.sub(r"\s+vs\s+.*$", "", cells[1])
        abbr = abbr_from_name(team_name)
        if abbr is None:
            raise ValueError(f"Unknown Yahoo team name: {team_name!r}")
        stats = {k: _num(v) for k, v in zip(keys[2:-1], cells[2:-1])}
        rows.append({
            "team": abbr,
            "rank": int(_num(cells[0]) or 0),
            "pts_against": _num(cells[-1]),
            "stats": stats,
        })
    if len(rows) != 32:
        raise ValueError(f"Expected 32 teams from Yahoo, got {len(rows)}")
    return rows


def fetch_all(season: int, modes=("average", "total"), delay: float = 1.5) -> list[dict]:
    """Every position x mode. Small delay between requests to be polite."""
    out = []
    for pos in config.YAHOO_POSITIONS:
        for mode in modes:
            for row in parse_table(fetch_html(season, pos, mode)):
                out.append({"season": season, "pos": pos, "mode": mode, **row})
            time.sleep(delay)
    return out
