"""Ingest all available Real Madrid matches featuring Toni Kroos from StatsBomb Open Data."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd
from statsbombpy import sb

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "processed"
TARGET_COMPETITIONS = {"La Liga", "Champions League"}


def fetch_real_madrid_matches() -> pd.DataFrame:
    """Return all StatsBomb Open Data La Liga & UCL matches involving Real Madrid."""
    comps = sb.competitions()
    subset = comps[comps["competition_name"].isin(TARGET_COMPETITIONS)]

    match_frames: list[pd.DataFrame] = []
    for row in subset.itertuples(index=False):
        matches = sb.matches(
            competition_id=int(row.competition_id),
            season_id=int(row.season_id),
        )
        rm = matches[
            (matches["home_team"] == "Real Madrid") | (matches["away_team"] == "Real Madrid")
        ].copy()
        if not rm.empty:
            rm["competition_name"] = row.competition_name
            rm["season_name"] = row.season_name
            match_frames.append(rm)

    if not match_frames:
        raise RuntimeError("No Real Madrid matches found in StatsBomb Open Data.")

    all_rm = pd.concat(match_frames, ignore_index=True)
    # Toni Kroos joined Real Madrid in July 2014.
    all_rm = all_rm[all_rm["match_date"] >= "2014-07-01"].drop_duplicates(subset=["match_id"])
    return all_rm.sort_values("match_date").reset_index(drop=True)


def ingest_kroos_real_madrid(output_dir: Path = DATA_DIR) -> Path:
    """Download all post-2014 Real Madrid StatsBomb matches where Toni Kroos appeared."""
    output_dir.mkdir(parents=True, exist_ok=True)
    matches = fetch_real_madrid_matches()

    kept_match_ids: list[int] = []
    event_frames: list[pd.DataFrame] = []

    for row in matches.itertuples(index=False):
        mid = int(row.match_id)
        events = sb.events(match_id=mid)
        if "player" not in events.columns or "Toni Kroos" not in set(events["player"].dropna()):
            continue
        events["match_id"] = mid
        events["competition_name"] = row.competition_name
        events["season_name"] = row.season_name
        kept_match_ids.append(mid)
        event_frames.append(events)

    kroos_matches = matches[matches["match_id"].isin(kept_match_ids)].reset_index(drop=True)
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

    keep_cols = [
        c
        for c in [
            "id",
            "match_id",
            "competition_name",
            "season_name",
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

    db_path = output_dir / "kroos_real_madrid.duckdb"
    con = duckdb.connect(str(db_path))
    try:
        con.register("matches_df", kroos_matches)
        con.register("events_df", clean_events)
        con.execute("CREATE OR REPLACE TABLE matches AS SELECT * FROM matches_df")
        con.execute("CREATE OR REPLACE TABLE events AS SELECT * FROM events_df")
    finally:
        con.close()

    return db_path


if __name__ == "__main__":
    path = ingest_kroos_real_madrid()
    print(f"Saved Real Madrid Toni Kroos dataset to {path}")
