"""Verified claim sets for Reels #2 and #3, each cross-checked in pandas and DuckDB SQL.

Writes outputs/reel_claims.json. Reel renderers and tests read numbers from that file,
so nothing shown on screen is typed in by hand.
"""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd

from football_analytics.reel_video import MADRID_DB
from football_analytics.similarity import (
    EURO_ALL_DB,
    FEATURES,
    MIN_MINUTES,
    TARGET,
    build_player_features,
    cosine_to_target,
    estimate_minutes,
)

ROOT = Path(__file__).resolve().parents[2]
CLAIMS_PATH = ROOT / "outputs" / "reel_claims.json"
MADRID_REPORT = ROOT / "outputs" / "verification_report_madrid.json"
SIMILARITY_REPORT = ROOT / "outputs" / "kroos_similarity_euro2024.json"

REEL2_PLAYERS = ["Toni Kroos", "Luka Modrić", "Carlos Henrique Casimiro"]

# Same first/last-event minutes rule as similarity.estimate_minutes, written independently in SQL.
SQL_MINUTES = """
WITH ends AS (SELECT match_id, MAX(minute) AS match_end FROM events GROUP BY match_id),
per AS (
    SELECT e.player, e.match_id, MIN(e.minute) AS first_min, MAX(e.minute) AS last_min, ends.match_end
    FROM events e JOIN ends USING (match_id)
    WHERE e.player IS NOT NULL
    GROUP BY e.player, e.match_id, ends.match_end
)
SELECT player, SUM(GREATEST(1.0,
    (CASE WHEN match_end - last_min <= 5 THEN match_end ELSE last_min END)
  - (CASE WHEN first_min <= 10 THEN 0 ELSE first_min END))) AS minutes
FROM per GROUP BY player
"""

SQL_PASS_ATTEMPTS = """
SELECT player, COUNT(*) AS att
FROM events
WHERE type = 'Pass' AND player IS NOT NULL AND x IS NOT NULL AND y IS NOT NULL
  AND pass_end_x IS NOT NULL AND pass_end_y IS NOT NULL
GROUP BY player
"""


def _load(db: Path) -> tuple[duckdb.DuckDBPyConnection, pd.DataFrame]:
    con = duckdb.connect(str(db), read_only=True)
    return con, con.execute("SELECT * FROM events").df()


def _minutes_mismatches(py_minutes: pd.Series, sql_minutes: pd.Series, players: list[str]) -> list[str]:
    return [p for p in players if abs(float(py_minutes[p]) - float(sql_minutes[p])) > 1e-6]


def reel_02_claims(madrid_db: Path = MADRID_DB) -> dict[str, object]:
    """Switches >35m per 90 for Kroos, Modrić and Casemiro across the 45 Madrid matches."""
    report = json.loads(MADRID_REPORT.read_text(encoding="utf-8"))
    switches = {
        p: next(c["details"]["open_play_switches_35m"] for c in report["checks"] if c["name"] == f"sql_vs_python_passes[{p}]")
        for p in REEL2_PLAYERS
    }
    con, events = _load(madrid_db)
    try:
        sql_min = con.execute(SQL_MINUTES).df().set_index("player")["minutes"]
    finally:
        con.close()
    py_min = estimate_minutes(events).set_index("player")["minutes"]
    rows = {
        p: {
            "switches_35m": int(switches[p]),
            "est_minutes": float(py_min[p]),
            "switches_p90": round(switches[p] / (float(py_min[p]) / 90.0), 4),
        }
        for p in REEL2_PLAYERS
    }
    mismatches = _minutes_mismatches(py_min, sql_min, REEL2_PLAYERS)
    return {
        "dataset": "StatsBomb Open Data, 45 Real Madrid matches 2014-21",
        "players": rows,
        "kroos_vs_modric_ratio": round(rows["Toni Kroos"]["switches_p90"] / rows["Luka Modrić"]["switches_p90"], 4),
        "sql_minutes_mismatches": mismatches,
        "passed": not mismatches,
    }


def _pool_with_similarity(events: pd.DataFrame) -> pd.DataFrame:
    df = build_player_features(events)
    df["similarity"] = cosine_to_target(df, FEATURES)
    return df


def _avg_pass_positions(events: pd.DataFrame, players: list[str]) -> dict[str, list[float]]:
    passes = events[(events["type"] == "Pass") & events["player"].isin(players) & events["x"].notna()]
    means = passes.groupby("player")[["x", "y"]].mean()
    return {p: [round(float(means.at[p, "x"]), 2), round(float(means.at[p, "y"]), 2)] for p in players}


def _player_row(r: pd.Series, rank: int, stability: dict[str, float]) -> dict[str, object]:
    return {
        "rank": rank,
        "player": str(r["player"]),
        "team": str(r["team"]),
        "minutes": float(r["minutes"]),
        "similarity": round(float(r["similarity"]), 4),
        "top5_stability": stability.get(str(r["player"])),
        "passes_p90": round(float(r["passes_p90"]), 2),
        "prog_p90": round(float(r["prog_p90"]), 2),
        "switches_p90": round(float(r["switches_p90"]), 2),
    }


def reel_03_claims(db: Path = EURO_ALL_DB) -> dict[str, object]:
    """Kroos similarity ranking for every Euro 2024 midfielder with 270+ estimated minutes."""
    sim_report = json.loads(SIMILARITY_REPORT.read_text(encoding="utf-8"))
    stability = {r["player"]: r["top5_stability"] for r in sim_report["top10"]}

    con, events = _load(db)
    try:
        n_matches = int(con.execute("SELECT COUNT(*) FROM matches").fetchone()[0])
        sql_min = con.execute(SQL_MINUTES).df().set_index("player")["minutes"]
        sql_att = con.execute(SQL_PASS_ATTEMPTS).df().set_index("player")["att"]
    finally:
        con.close()

    df = _pool_with_similarity(events)
    others = df[df["player"] != TARGET].sort_values("similarity", ascending=False).reset_index(drop=True)
    kroos = df[df["player"] == TARGET].iloc[0]
    ranked = [_player_row(r, i + 1, stability) for i, r in others.iterrows()]

    pool_players = df["player"].tolist()
    att_mismatch = [p for p in pool_players if int(sql_att[p]) != int(df.loc[df["player"] == p, "att"].iloc[0])]
    min_mismatch = _minutes_mismatches(df.set_index("player")["minutes"], sql_min, pool_players)
    report_top3 = [r["player"] for r in sim_report["top10"][:3]]

    checks = {
        "pool_matches_similarity_report": len(others) == sim_report["pool_size"],
        "top3_matches_similarity_report": [r["player"] for r in ranked[:3]] == report_top3,
        "similarity_report_invariants": bool(sim_report["all_invariants_passed"]),
        "sql_pass_attempts_match": not att_mismatch,
        "sql_minutes_match": not min_mismatch,
        "min_minutes_respected": bool((df["minutes"] >= MIN_MINUTES).all()),
    }
    return {
        "dataset": f"StatsBomb Open Data, UEFA Euro 2024 ({n_matches} matches)",
        "matches": n_matches,
        "pool_size": len(others),
        "min_minutes": MIN_MINUTES,
        "n_features": len(FEATURES),
        "kroos": _player_row(kroos, 0, {TARGET: 1.0}),
        "ranking": ranked,
        "most_switches_p90": ranked[int(others["switches_p90"].idxmax())],
        "most_passes_p90_excl_kroos": ranked[int(others["passes_p90"].idxmax())],
        "most_prog_p90_excl_kroos": ranked[int(others["prog_p90"].idxmax())],
        "avg_pass_position": _avg_pass_positions(events, pool_players),
        "checks": checks,
        "passed": all(checks.values()),
    }


def build_reel_claims(output_path: Path = CLAIMS_PATH) -> dict[str, object]:
    claims = {"reel_02": reel_02_claims(), "reel_03": reel_03_claims()}
    claims["all_passed"] = bool(claims["reel_02"]["passed"] and claims["reel_03"]["passed"])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(claims, indent=2, ensure_ascii=False), encoding="utf-8")
    return claims


def load_reel_claims(path: Path = CLAIMS_PATH) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    c = build_reel_claims()
    print(f"all_passed={c['all_passed']}")
    print(json.dumps(c["reel_02"], indent=1, ensure_ascii=False))
    r3 = c["reel_03"]
    print(json.dumps({k: v for k, v in r3.items() if k not in {"ranking", "avg_pass_position"}}, indent=1, ensure_ascii=False))
    for r in r3["ranking"][:6]:
        print(r)
