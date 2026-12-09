"""Kroos Replacement Similarity Model (Euro 2024, StatsBomb Open Data).

Compares every central/defensive midfielder at UEFA Euro 2024 against Toni Kroos's own
Euro 2024 profile (same tournament, same data provider, same definitions).

Method
------
1. Estimated minutes per match from first/last event (starter if first event <= 10',
   played to the end if last event within 5' of the match's final event).
2. Per-90 volume features and empirical-Bayes shrunk rate features.
3. Z-score standardisation across the midfielder pool (min 270 estimated minutes).
4. Cosine similarity of each player's z-vector to Kroos's z-vector.
5. Robustness: leave-one-feature-out re-ranking; report how often each top-3 player
   stays in the top 5.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from football_analytics.kroos_metrics import (
    is_open_play_pass,
    is_progressive_pass,
    is_switch_of_play,
)
from football_analytics.pitch import statsbomb_to_meters

ROOT = Path(__file__).resolve().parents[2]
EURO_ALL_DB = ROOT / "data" / "processed" / "euro2024_all.duckdb"
REPORT_PATH = ROOT / "outputs" / "kroos_similarity_euro2024.json"

TARGET = "Toni Kroos"
MIN_MINUTES = 270.0
SHRINK_K = 20.0
MIDFIELD_POSITIONS = frozenset(
    {
        "Center Defensive Midfield",
        "Left Defensive Midfield",
        "Right Defensive Midfield",
        "Center Midfield",
        "Left Center Midfield",
        "Right Center Midfield",
    }
)
FEATURES = [
    "passes_p90",
    "prog_p90",
    "switches_p90",
    "completion",
    "up_completion",
    "deep_halfspace_share",
    "mean_pass_len_m",
]
FEATURE_LABELS = {
    "passes_p90": "Passes / 90",
    "prog_p90": "Progressive passes / 90",
    "switches_p90": "Switches >35m / 90",
    "completion": "Pass completion",
    "up_completion": "Completion under pressure",
    "deep_halfspace_share": "Deep half-space share",
    "mean_pass_len_m": "Mean pass length (m)",
}


@dataclass(frozen=True)
class SimilarityRow:
    player: str
    team: str
    position: str
    minutes: float
    similarity: float
    top5_stability: float
    passes_p90: float
    prog_p90: float
    switches_p90: float
    completion: float
    up_completion: float
    deep_halfspace_share: float
    mean_pass_len_m: float


def _in_deep_halfspace(x: float, y: float) -> bool:
    return 30.0 <= x <= 80.0 and (12.0 <= y <= 34.0 or 46.0 <= y <= 68.0)


def estimate_minutes(events: pd.DataFrame) -> pd.DataFrame:
    """Estimate minutes per (player, match) from first/last event timing."""
    match_end = events.groupby("match_id")["minute"].max().rename("match_end")
    per = (
        events.dropna(subset=["player"])
        .groupby(["player", "match_id"])["minute"]
        .agg(first_min="min", last_min="max")
        .reset_index()
        .join(match_end, on="match_id")
    )
    start = np.where(per["first_min"] <= 10, 0.0, per["first_min"])
    end = np.where(per["match_end"] - per["last_min"] <= 5, per["match_end"], per["last_min"])
    per["minutes"] = np.maximum(1.0, end - start)
    return per.groupby("player")["minutes"].sum().rename("minutes").reset_index()


def _shrink(successes: float, attempts: float, prior: float, k: float = SHRINK_K) -> float:
    return (successes + k * prior) / (attempts + k)


def build_player_features(events: pd.DataFrame) -> pd.DataFrame:
    """Compute per-90 and shrunk-rate passing features for every midfielder."""
    mins = estimate_minutes(events)
    pos_mode = (
        events.dropna(subset=["player", "position"])
        .groupby("player")["position"]
        .agg(lambda s: s.value_counts().idxmax())
        .rename("position")
    )
    team_mode = (
        events.dropna(subset=["player", "team"])
        .groupby("player")["team"]
        .agg(lambda s: s.value_counts().idxmax())
        .rename("team")
    )

    passes = events[
        (events["type"] == "Pass")
        & events["player"].notna()
        & events["x"].notna()
        & events["y"].notna()
        & events["pass_end_x"].notna()
        & events["pass_end_y"].notna()
    ].copy()
    passes["completed"] = passes["pass_outcome"].isna()
    passes["open_play"] = passes["pass_type"].map(is_open_play_pass)
    passes["up"] = passes["under_pressure"].fillna(False).astype(bool)

    def _row_flags(r: pd.Series) -> pd.Series:
        sx, sy = statsbomb_to_meters(r.x, r.y)
        ex, ey = statsbomb_to_meters(r.pass_end_x, r.pass_end_y)
        ok = bool(r.completed and r.open_play)
        return pd.Series(
            {
                "prog": ok and is_progressive_pass(r.x, r.y, r.pass_end_x, r.pass_end_y),
                "switch": ok and is_switch_of_play(r.x, r.y, r.pass_end_x, r.pass_end_y),
                "deep_hs": _in_deep_halfspace(r.x, r.y),
                "len_m": math.hypot(ex - sx, ey - sy),
            }
        )

    passes = pd.concat([passes, passes.apply(_row_flags, axis=1)], axis=1)

    agg = passes.groupby("player").agg(
        att=("completed", "size"),
        comp=("completed", "sum"),
        up_att=("up", "sum"),
        up_comp=("completed", lambda s: int(s[passes.loc[s.index, "up"]].sum())),
        prog=("prog", "sum"),
        switches=("switch", "sum"),
        deep_hs=("deep_hs", "sum"),
        len_m=("len_m", "mean"),
    )

    df = (
        agg.join(mins.set_index("player"))
        .join(pos_mode)
        .join(team_mode)
        .reset_index()
    )
    df = df[df["position"].isin(MIDFIELD_POSITIONS) | (df["player"] == TARGET)]
    df = df[df["minutes"] >= MIN_MINUTES].copy()

    prior_comp = df["comp"].sum() / df["att"].sum()
    prior_up = df["up_comp"].sum() / max(1, df["up_att"].sum())
    prior_hs = df["deep_hs"].sum() / df["att"].sum()

    p90 = df["minutes"] / 90.0
    df["passes_p90"] = df["att"] / p90
    df["prog_p90"] = df["prog"] / p90
    df["switches_p90"] = df["switches"] / p90
    df["completion"] = [_shrink(c, a, prior_comp) for c, a in zip(df["comp"], df["att"], strict=True)]
    df["up_completion"] = [
        _shrink(c, a, prior_up) for c, a in zip(df["up_comp"], df["up_att"], strict=True)
    ]
    df["deep_halfspace_share"] = [
        _shrink(h, a, prior_hs) for h, a in zip(df["deep_hs"], df["att"], strict=True)
    ]
    df["mean_pass_len_m"] = df["len_m"]
    return df.reset_index(drop=True)


def cosine_to_target(df: pd.DataFrame, features: list[str], target: str = TARGET) -> pd.Series:
    """Cosine similarity of z-scored feature vectors to the target player's vector."""
    x = df[features].astype(float)
    z = (x - x.mean()) / x.std(ddof=0).replace(0.0, 1.0)
    t = z[df["player"] == target].iloc[0].to_numpy()
    zm = z.to_numpy()
    num = zm @ t
    den = np.linalg.norm(zm, axis=1) * np.linalg.norm(t)
    return pd.Series(num / np.where(den == 0, 1.0, den), index=df.index)


def run_similarity(db_path: Path = EURO_ALL_DB, report_path: Path = REPORT_PATH) -> dict[str, object]:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        events = con.execute("SELECT * FROM events").df()
        n_matches = int(con.execute("SELECT COUNT(*) FROM matches").fetchone()[0])
    finally:
        con.close()

    df = build_player_features(events)
    if TARGET not in set(df["player"]):
        raise ValueError(f"{TARGET} missing from midfielder pool")

    df["similarity"] = cosine_to_target(df, FEATURES)

    # Robustness: leave-one-feature-out re-rankings
    others = df[df["player"] != TARGET]
    stay_counts = {p: 0 for p in others["player"]}
    for drop in FEATURES:
        feats = [f for f in FEATURES if f != drop]
        sims = cosine_to_target(df, feats)
        ranked = df.assign(s=sims)[df["player"] != TARGET].nlargest(5, "s")["player"]
        for p in ranked:
            stay_counts[p] += 1
    df["top5_stability"] = df["player"].map(lambda p: stay_counts.get(p, len(FEATURES)) / len(FEATURES))

    ranked_df = df[df["player"] != TARGET].sort_values("similarity", ascending=False)
    target_row = df[df["player"] == TARGET].iloc[0]

    def _row(r: pd.Series) -> SimilarityRow:
        return SimilarityRow(
            player=str(r["player"]),
            team=str(r["team"]),
            position=str(r["position"]),
            minutes=round(float(r["minutes"]), 0),
            similarity=round(float(r["similarity"]), 4),
            top5_stability=round(float(r["top5_stability"]), 3),
            **{f: round(float(r[f]), 4) for f in FEATURES},
        )

    # Invariants
    sims = df["similarity"].to_numpy()
    invariants = {
        "self_similarity_is_one": bool(abs(float(target_row["similarity"]) - 1.0) < 1e-9),
        "all_similarities_in_bounds": bool(np.all((sims >= -1.0 - 1e-9) & (sims <= 1.0 + 1e-9))),
        "min_minutes_respected": bool((df["minutes"] >= MIN_MINUTES).all()),
    }

    report = {
        "dataset": "StatsBomb Open Data — UEFA Euro 2024",
        "matches": n_matches,
        "pool_size": len(ranked_df),
        "min_minutes": MIN_MINUTES,
        "features": FEATURES,
        "method": "z-score standardisation + cosine similarity to Kroos; EB-shrunk rates (k=20); leave-one-feature-out stability",
        "invariants": invariants,
        "all_invariants_passed": all(invariants.values()),
        "target": asdict(_row(target_row)),
        "top10": [asdict(_row(r)) for _, r in ranked_df.head(10).iterrows()],
        "real_madrid_midfielders": [
            asdict(_row(r))
            for _, r in ranked_df.assign(rank=range(1, len(ranked_df) + 1)).iterrows()
            if r["player"]
            in {
                "Jude Bellingham",
                "Eduardo Camavinga",
                "Aurélien Djani Tchouaméni",
                "Luka Modrić",
                "Arda Güler",
            }
        ],
        "ranks": {str(p): i + 1 for i, p in enumerate(ranked_df["player"])},
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_similarity()
    print(f"Pool: {rep['pool_size']} midfielders | invariants passed: {rep['all_invariants_passed']}")
    for i, r in enumerate(rep["top10"], 1):
        print(
            f"{i:2d}. {r['player']:32s} {r['team']:14s} sim={r['similarity']:.3f} "
            f"stab={r['top5_stability']:.2f} min={r['minutes']:.0f} "
            f"pass/90={r['passes_p90']:.1f} sw/90={r['switches_p90']:.2f} prog/90={r['prog_p90']:.1f}"
        )
    print("Madrid:")
    for r in rep["real_madrid_midfielders"]:
        print(f"  {r['player']:32s} rank={rep['ranks'][r['player']]} sim={r['similarity']:.3f}")
    t = rep["target"]
    print(f"Kroos: pass/90={t['passes_p90']:.1f} sw/90={t['switches_p90']:.2f} prog/90={t['prog_p90']:.1f} min={t['minutes']:.0f}")
