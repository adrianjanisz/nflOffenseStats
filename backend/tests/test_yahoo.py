from pathlib import Path

import pytest

from app.sources.yahoo import parse_table

FIXTURE = Path(__file__).parent / "fixtures" / "yahoo_rb_2026.html"


def test_parse_rb_table():
    rows = parse_table(FIXTURE.read_text(encoding="utf-8"))
    assert len(rows) == 32
    assert len({r["team"] for r in rows}) == 32
    top = rows[0]
    assert top["team"] == "NO" and top["rank"] == 1
    assert top["pts_against"] == pytest.approx(27.60)
    assert top["stats"]["rushing_yds"] == pytest.approx(120.4)
    assert top["stats"]["receiving_tgt"] == pytest.approx(5.1)
    assert top["stats"]["fum_lost"] == pytest.approx(0.4)


def test_half_ppr_matches_yahoo_total():
    """Our scoring config reproduces Yahoo's points-against from its own stat columns."""
    from app.config import SCORING as s
    st = parse_table(FIXTURE.read_text(encoding="utf-8"))[0]["stats"]
    pts = (st["rushing_yds"] * s["rushing_yards"] + st["rushing_td"] * s["rushing_tds"]
           + st["receiving_rec"] * s["receptions"] + st["receiving_yds"] * s["receiving_yards"]
           + st["receiving_td"] * s["receiving_tds"] + st["fum_lost"] * s["fumbles_lost"])
    assert pts == pytest.approx(27.60, abs=0.15)  # Yahoo rounds per-game averages


def test_layout_change_raises():
    with pytest.raises(ValueError, match="statTable0"):
        parse_table("<html><body><table id='other'></table></body></html>")
