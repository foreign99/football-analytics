"""Ingest StatsBomb Open Data (Euro 2024 Germany / Toni Kroos matches) into Parquet + DuckDB."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd
from statsbombpy import sb

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "processed"
EURO_2024_COMPETITION_ID = 55
EURO_2024_SEASON_ID = 282


def fetch_team_matches(
    competition_id: int = EURO_2024_COMPETITION_ID,
    season_id: int = EURO_2024_SEASON_ID,
    team_name: str = "Germany",
) -> pd.DataFrame:
    matches = sb.matches(competition_id=competition_id, season_id=season_id)
    mask = (matches["home_team"] == team_name) | (matches["away_team"] == team_name)
    return matches.loc[mask].sort_values("match_date").reset_index(drop=True)


def ingest_euro2024_germany(output_dir: Path = DATA_DIR) -> Path:
    """Download Germany's Euro 2024 matches and events into a local DuckDB database."""
    output_dir.mkdir(parents=True, exist_ok=True)
    matches = fetch_team_matches()

    event_frames: list[pd.DataFrame] = []
    for match_id in matches["match_id"].tolist():
        events = sb.events(match_id=int(match_id))
        events["match_id"] = int(match_id)
        event_frames.append(events)

    all_events = pd.concat(event_frames, ignore_index=True)

    # Extract scalar x/y coordinates from list columns for clean SQL/DuckDB analytics.
    all_events["x"] = all_events["location"].apply(
        lambda loc: float(loc[0]) if isinstance(loc, list) and len(loc) >= 2 else None
    )
    all_events["y"] = all_events["location"].apply(
        lambda loc: float(loc[1]) if isinstance(loc, list) and len(loc) >= 2 else None
    )
    all_events["pass_end_x"] = all_events["pass_end_location"].apply(
        lambda loc: float(loc[0]) if isinstance(loc, list) and len(loc) >= 2 else None
    )
    all_events["pass_end_y"] = all_events["pass_end_location"].apply(
        lambda loc: float(loc[1]) if isinstance(loc, list) and len(loc) >= 2 else None
    )

    keep_cols = [
        c
        for c in [
            "id",
            "match_id",
            "index",
            "period",
            "timestamp",
            "minute",
            "second",
            "possession",
            "possession_team",
            "team",
            "player",
            "position",
            "type",
            "under_pressure",
            "x",
            "y",
            "pass_end_x",
            "pass_end_y",
            "pass_length",
            "pass_angle",
            "pass_outcome",
            "pass_type",
            "pass_switch",
            "pass_recipient",
            "shot_statsbomb_xg",
            "shot_outcome",
        ]
        if c in all_events.columns
    ]
    clean_events = all_events[keep_cols].copy()

    db_path = output_dir / "euro2024_germany.duckdb"
    con = duckdb.connect(str(db_path))
    try:
        con.register("matches_df", matches)
        con.register("events_df", clean_events)
        con.execute("CREATE OR REPLACE TABLE matches AS SELECT * FROM matches_df")
        con.execute("CREATE OR REPLACE TABLE events AS SELECT * FROM events_df")
    finally:
        con.close()

    return db_path


if __name__ == "__main__":
    path = ingest_euro2024_germany()
    print(f"Saved Euro 2024 Germany dataset to {path}")
