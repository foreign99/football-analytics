from football_analytics.ingest_fifa_pmsr import (
    LineupRow,
    minutes_played,
    parse_distributions,
)


def _row(starter: bool, on: int | None = None, off: int | None = None, red: int | None = None) -> LineupRow:
    return LineupRow(0, 8, "MF", "Test PLAYER", starter, on, off, red)


def test_distribution_rows_parse_all_fourteen_columns() -> None:
    text = "In Possession - Distributions Spain\n16 RODRI 105 99 94% 6 0 0 30 27 90% 2 1 1 1 0\n23 Unai SIMON 45 34 76% 0 0 0 14 5 36% 0 0 0 0 0"
    rows = parse_distributions(text)
    assert [r["name"] for r in rows] == ["RODRI", "Unai SIMON"]
    assert rows[0]["passes_att"] == 105 and rows[0]["passes_comp"] == 99 and rows[0]["pass_pct"] == 94
    assert rows[0]["switches"] == 6 and rows[0]["lb_comp"] == 27 and rows[0]["goals"] == 0


def test_dash_means_missing_value() -> None:
    rows = parse_distributions("9 Test PLAYER 0 0 - 0 0 0 0 0 - 0 0 0 0 0")
    assert rows[0]["pass_pct"] is None and rows[0]["lb_pct"] is None


def test_minutes_played_cases() -> None:
    assert minutes_played(_row(True), 90) == 90
    assert minutes_played(_row(True, off=62), 120) == 62
    assert minutes_played(_row(False, on=62), 120) == 58
    assert minutes_played(_row(False, on=62, off=99), 120) == 37
    assert minutes_played(_row(True, red=49), 90) == 49
    assert minutes_played(_row(False), 90) == 0
    assert minutes_played(_row(False, on=93), 90) == 0  # stoppage-time cameo
