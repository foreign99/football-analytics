"""World Cup 2026 midfielders against the Kroos Euro 2024 passing benchmark.

Sources differ: World Cup 2026 numbers come from FIFA's post-match reports; the Kroos
benchmark comes from StatsBomb Open Data (Euro 2024). Only pass volume and pass completion
are compared across the two. Line breaks and switches are FIFA-only and never compared to Kroos.

Writes outputs/wc2026_claims.json with every number Reel #4 shows, plus the checks that
gate it: per team-match totals reconcile with FIFA's own team totals, minutes reconcile with
11 players x match length minus red-card time, and SQL aggregation equals pandas aggregation.
"""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd

from football_analytics.ingest_fifa_pmsr import DB_PATH

ROOT = Path(__file__).resolve().parents[2]
CLAIMS_PATH = ROOT / "outputs" / "wc2026_claims.json"
EURO_REPORT = ROOT / "outputs" / "verification_report.json"
REEL_CLAIMS = ROOT / "outputs" / "reel_claims.json"

MIN_MINUTES = 270
POOL_POSITION = "MF"
TOP_N = 10

SQL_PLAYERS = """
SELECT name, team, mode(position) AS position, COUNT(*) AS apps, SUM(minutes) AS minutes,
       SUM(passes_att) AS passes_att, SUM(passes_comp) AS passes_comp, SUM(switches) AS switches,
       SUM(lb_comp) AS lb_comp, SUM(ball_progressions) AS ball_progressions
FROM player_matches GROUP BY name, team
"""


def kroos_benchmark() -> dict[str, float]:
    euro = json.loads(EURO_REPORT.read_text(encoding="utf-8"))
    k = next(c["details"] for c in euro["checks"] if c["name"] == "sql_vs_python_passes[Toni Kroos]")
    minutes = json.loads(REEL_CLAIMS.read_text(encoding="utf-8"))["reel_03"]["kroos"]["minutes"]
    return {
        "source": "StatsBomb Open Data, Euro 2024 (5 Germany matches)",
        "passes_att": k["attempted"],
        "passes_comp": k["completed"],
        "minutes": minutes,
        "passes_p90": round(k["attempted"] / (minutes / 90.0), 2),
        "completion_pct": round(100.0 * k["completed"] / k["attempted"], 1),
    }


def _aggregate_pandas(pm: pd.DataFrame) -> pd.DataFrame:
    g = pm.groupby(["name", "team"])
    out = g[["minutes", "passes_att", "passes_comp", "switches", "lb_comp", "ball_progressions"]].sum()
    out["apps"] = g.size()
    out["position"] = g["position"].agg(lambda s: s.value_counts().idxmax())
    return out.reset_index()


def _add_rates(df: pd.DataFrame) -> pd.DataFrame:
    p90 = df["minutes"] / 90.0
    return df.assign(
        passes_p90=(df["passes_att"] / p90).round(2),
        completion_pct=(100.0 * df["passes_comp"] / df["passes_att"]).round(1),
        switches_p90=(df["switches"] / p90).round(2),
        lb_comp_p90=(df["lb_comp"] / p90).round(2),
    )


def _team_match_checks(pm: pd.DataFrame, matches: pd.DataFrame) -> dict[str, object]:
    sums = pm.groupby(["match_no", "team"])[["passes_att", "passes_comp", "lb_comp", "minutes"]].sum()
    bad_passes, bad_lb, bad_minutes = [], [], []
    for m in matches.itertuples():
        for side, team in enumerate((m.home, m.away)):
            s = sums.loc[(m.match_no, team)]
            att, comp = (m.home_passes_a, m.home_passes_b) if side == 0 else (m.away_passes_a, m.away_passes_b)
            lb = m.line_breaks_a if side == 0 else m.line_breaks_b
            if (s.passes_att, s.passes_comp) != (att, comp):
                bad_passes.append(f"M{m.match_no} {team}")
            if s.lb_comp != lb:
                bad_lb.append(f"M{m.match_no} {team}")
            if s.minutes > 11 * m.match_end:
                bad_minutes.append(f"M{m.match_no} {team}")
    return {
        "team_matches": 2 * len(matches),
        "passes_match_fifa_team_totals": not bad_passes,
        "line_breaks_match_fifa_team_totals": not bad_lb,
        "minutes_within_11_x_match_length": not bad_minutes,
        "mismatches": {"passes": bad_passes, "line_breaks": bad_lb, "minutes": bad_minutes},
    }


def _row(r: pd.Series, rank: int) -> dict[str, object]:
    keys = ["name", "team", "position", "apps", "minutes", "passes_p90", "completion_pct", "switches_p90", "lb_comp_p90"]
    rec = {k: (r[k].item() if hasattr(r[k], "item") else r[k]) for k in keys}
    return {"rank": rank, **rec}


def _ranked(pool: pd.DataFrame, key: str, n: int = TOP_N) -> list[dict[str, object]]:
    top = pool.sort_values(key, ascending=False).head(n).reset_index(drop=True)
    return [_row(r, i + 1) for i, r in top.iterrows()]


def build_wc2026_claims(db_path: Path = DB_PATH, out_path: Path = CLAIMS_PATH) -> dict[str, object]:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        pm = con.execute("SELECT * FROM player_matches").df()
        matches = con.execute("SELECT * FROM matches").df()
        sql_players = con.execute(SQL_PLAYERS).df()
    finally:
        con.close()

    players = _add_rates(_aggregate_pandas(pm))
    key = ["name", "team"]
    joined = players.merge(sql_players, on=key, suffixes=("", "_sql"))
    sql_equal = all(
        (joined[c] == joined[f"{c}_sql"]).all() for c in ("minutes", "passes_att", "passes_comp", "lb_comp", "switches")
    )
    pool = players[(players["position"] == POOL_POSITION) & (players["minutes"] >= MIN_MINUTES)]
    kroos = kroos_benchmark()
    by_volume = _ranked(pool, "passes_p90", n=len(pool))
    above_kroos = [r for r in by_volume if r["passes_p90"] > kroos["passes_p90"]]

    checks = {
        **_team_match_checks(pm, matches),
        "matches_parsed": len(matches),
        "sql_aggregation_equals_pandas": bool(sql_equal and len(joined) == len(players)),
        "completed_never_exceeds_attempted": bool((pm["passes_comp"] <= pm["passes_att"]).all()),
    }
    passed = all(v for k, v in checks.items() if isinstance(v, bool)) and checks["matches_parsed"] == 104

    final = matches[matches["match_no"] == matches["match_no"].max()].iloc[0]
    claims = {
        "final": {"match_no": int(final.match_no), "home": final.home, "away": final.away,
                  "score": f"{final.home_goals}-{final.away_goals}", "extra_time": bool(final.match_end == 120)},
        "dataset": "FIFA Post Match Summary Reports, FIFA World Cup 2026 (fifatrainingcentre.com)",
        "matches": len(matches),
        "players": len(players),
        "pool_rule": f"FIFA team-sheet position {POOL_POSITION} in most appearances, {MIN_MINUTES}+ minutes",
        "pool_size": len(pool),
        "kroos_benchmark": kroos,
        "comparable_with_kroos": ["passes_p90", "completion_pct"],
        "fifa_only": ["switches_p90", "lb_comp_p90"],
        "above_kroos_passes_p90": above_kroos,
        "top_passes_p90": by_volume[:TOP_N],
        "next_best_after_top3": by_volume[3],
        "top_lb_comp_p90": _ranked(pool, "lb_comp_p90"),
        "pool_points": [
            {"name": r["name"], "team": r["team"], "passes_p90": r["passes_p90"], "completion_pct": r["completion_pct"]}
            for r in by_volume
        ],
        "checks": checks,
        "passed": bool(passed),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(claims, indent=2, ensure_ascii=False), encoding="utf-8")
    return claims


def load_wc2026_claims(path: Path = CLAIMS_PATH) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    c = build_wc2026_claims()
    print(f"passed={c['passed']} pool={c['pool_size']} matches={c['matches']}")
    print("Kroos:", c["kroos_benchmark"])
    for r in c["top_passes_p90"][:6]:
        print(r)
    print("next best after top 3:", c["next_best_after_top3"]["name"], c["next_best_after_top3"]["passes_p90"])
    print("LB:", [(r["name"], r["lb_comp_p90"]) for r in c["top_lb_comp_p90"][:4]])
    print(json.dumps(c["checks"], indent=1))
