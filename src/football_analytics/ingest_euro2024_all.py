"""Ingest all 51 UEFA Euro 2024 matches from StatsBomb Open Data into DuckDB."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd
from statsbombpy import sb

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "processed"
EURO_2024_COMPETITION_ID = 55
EURO_2024_SEASON_ID = 282
EURO_ALL_DB = DATA_DIR / "euro2024_all.duckdb"


def ingest_euro2024_all(output_path: Path = EURO_ALL_DB) -> Path:
    """Download all 51 UEFA Euro 2024 matches & pass/position events into DuckDB."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    matches = sb.matches(
        competition_id=EURO_2024_COMPETITION_ID, season_id=EURO_2024_SEASON_ID
    ).sort_values("match_date").reset_index(drop=True)

    event_frames: list[pd.DataFrame] = []
    for mid in matches["match_id"].tolist():
        ev = sb.events(match_id=int(mid))
        ev["match_id"] = int(mid)
        keep = [
            c
            for c in [
                "id",
                "match_id",
                "period",
                "minute",
                "second",
                "team",
                "player",
                "position",
                "type",
                "under_pressure",
                "location",
                "pass_end_location",
                "pass_outcome",
                "pass_type",
            ]
            if c in ev.columns
        ]
        event_frames.append(ev[keep])

    all_events = pd.concat(event_frames, ignore_index=True)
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
    clean_events = all_events.drop(columns=["location", "pass_end_location"], errors="ignore")

    con = duckdb.connect(str(output_path))
    try:
        con.register("matches_df", matches)
        con.register("events_df", clean_events)
        con.execute("CREATE OR REPLACE TABLE matches AS SELECT * FROM matches_df")
        con.execute("CREATE OR REPLACE TABLE events AS SELECT * FROM events_df")
    finally:
        con.close()

    return output_path


if __name__ == "__main__":
    p = ingest_euro2024_all()
    print(f"Saved all 51 Euro 2024 matches to {p}")
