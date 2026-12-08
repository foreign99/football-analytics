"""Independent multi-method verification harness for football-analytics.

Cross-checks Python metric outputs against independent DuckDB SQL queries,
reconciles event-derived match goals against official match scores, and verifies
Markov-chain Expected Threat (xT) mathematical invariants.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import duckdb

from football_analytics.kroos_metrics import compute_midfield_buildup_profile
from football_analytics.verify import check_match_reconciliation
from football_analytics.xt import fit_xt_grid, score_player_open_play_xt

DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "processed" / "euro2024_germany.duckdb"
DEFAULT_REPORT = Path(__file__).resolve().parents[2] / "outputs" / "verification_report.json"
MADRID_DB = Path(__file__).resolve().parents[2] / "data" / "processed" / "kroos_real_madrid.duckdb"
MADRID_REPORT = Path(__file__).resolve().parents[2] / "outputs" / "verification_report_madrid.json"

CORE_MIDFIELDERS = ["Toni Kroos", "Joshua Kimmich", "Robert Andrich", "İlkay Gündoğan"]


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    details: dict[str, object]


def verify_duckdb_vs_python_passes(con: duckdb.DuckDBPyConnection, player: str) -> CheckResult:
    """Independently compute pass counts & Kroos-zone share in pure SQL and compare to Python."""
    events = con.execute("SELECT * FROM events").df()
    py_profile = compute_midfield_buildup_profile(events, player)

    sql_row = con.execute(
        """
        SELECT
            COUNT(*) AS attempted,
            SUM(CASE WHEN pass_outcome IS NULL THEN 1 ELSE 0 END) AS completed,
            SUM(CASE WHEN under_pressure IS TRUE THEN 1 ELSE 0 END) AS up_attempted,
            SUM(CASE WHEN under_pressure IS TRUE AND pass_outcome IS NULL THEN 1 ELSE 0 END) AS up_completed,
            SUM(CASE WHEN x BETWEEN 30.0 AND 80.0 AND y BETWEEN 12.0 AND 34.0 THEN 1 ELSE 0 END) AS kroos_zone
        FROM events
        WHERE type = 'Pass'
          AND player = ?
          AND x IS NOT NULL AND y IS NOT NULL
          AND pass_end_x IS NOT NULL AND pass_end_y IS NOT NULL
        """,
        [player],
    ).fetchone()

    sql_att, sql_comp, sql_up_att, sql_up_comp, sql_zone = [int(v or 0) for v in sql_row]
    sql_zone_share = sql_zone / sql_att if sql_att else 0.0

    mismatches: list[str] = []
    if py_profile.passes_attempted != sql_att:
        mismatches.append(f"attempted: py={py_profile.passes_attempted} sql={sql_att}")
    if py_profile.passes_completed != sql_comp:
        mismatches.append(f"completed: py={py_profile.passes_completed} sql={sql_comp}")
    if py_profile.under_pressure_passes != sql_up_att:
        mismatches.append(f"under_pressure: py={py_profile.under_pressure_passes} sql={sql_up_att}")
    if abs(py_profile.left_half_space_pass_share - sql_zone_share) > 1e-9:
        mismatches.append(
            f"left_half_space: py={py_profile.left_half_space_pass_share:.6f} sql={sql_zone_share:.6f}"
        )

    return CheckResult(
        name=f"sql_vs_python_passes[{player}]",
        passed=not mismatches and py_profile.verification.passed,
        details={
            "attempted": sql_att,
            "completed": sql_comp,
            "completion_rate": round(py_profile.completion_rate, 4),
            "open_play_progressive_passes": py_profile.progressive_passes,
            "open_play_switches_35m": py_profile.switches_of_play,
            "under_pressure_attempted": sql_up_att,
            "under_pressure_completed": sql_up_comp,
            "under_pressure_completion_rate": round(py_profile.under_pressure_completion_rate, 4),
            "left_half_space_share": round(py_profile.left_half_space_pass_share, 4),
            "mismatches": mismatches,
        },
    )


def verify_match_goals_reconciliation(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Reconcile event-level goals (including own goals) against official match scores."""
    rows = con.execute(
        """
        WITH event_goals AS (
            SELECT
                match_id,
                team,
                COUNT(*) AS goals
            FROM events
            WHERE (type = 'Shot' AND shot_outcome = 'Goal' AND period <= 4)
               OR (type = 'Own Goal For' AND period <= 4)
            GROUP BY match_id, team
        )
        SELECT
            m.match_id,
            m.home_team,
            m.away_team,
            m.home_score,
            m.away_score,
            COALESCE(h.goals, 0) AS calc_home_goals,
            COALESCE(a.goals, 0) AS calc_away_goals
        FROM matches m
        LEFT JOIN event_goals h ON m.match_id = h.match_id AND m.home_team = h.team
        LEFT JOIN event_goals a ON m.match_id = a.match_id AND m.away_team = a.team
        ORDER BY m.match_date
        """
    ).fetchall()

    errors: list[str] = []
    reconciled_matches: list[dict[str, object]] = []
    for match_id, home, away, h_off, a_off, h_calc, a_calc in rows:
        res = check_match_reconciliation(int(h_calc), int(a_calc), int(h_off), int(a_off))
        errors.extend([f"match {match_id} ({home} vs {away}): {e}" for e in res.errors])
        reconciled_matches.append(
            {
                "match_id": int(match_id),
                "fixture": f"{home} {h_off}-{a_off} {away}",
                "computed": f"{h_calc}-{a_calc}",
                "matched": res.passed,
            }
        )

    return CheckResult(
        name="official_match_score_reconciliation",
        passed=not errors,
        details={"matches": reconciled_matches, "errors": errors},
    )


def run_independent_verification(
    db_path: Path = DEFAULT_DB,
    report_path: Path = DEFAULT_REPORT,
    players: list[str] | None = None,
) -> dict[str, object]:
    """Run all independent checks and write a structured verification report."""
    target_players = players if players is not None else CORE_MIDFIELDERS
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        checks: list[CheckResult] = [verify_match_goals_reconciliation(con)]
        for player in target_players:
            checks.append(verify_duckdb_vs_python_passes(con, player))

        events = con.execute("SELECT * FROM events").df()
    finally:
        con.close()

    xt_model = fit_xt_grid(events)
    player_xt = {
        p: round(score_player_open_play_xt(events, xt_model, p), 4) for p in target_players
    }
    checks.append(
        CheckResult(
            name="markov_xt_invariants",
            passed=xt_model.verification.passed,
            details={
                "grid_shape": [xt_model.ny, xt_model.nx],
                "iterations": xt_model.iterations,
                "max_delta": xt_model.max_delta,
                "errors": xt_model.verification.errors,
                "warnings": xt_model.verification.warnings,
                "player_open_play_pass_xt": player_xt,
            },
        )
    )

    all_passed = all(c.passed for c in checks)
    report = {
        "dataset": str(db_path.name),
        "all_checks_passed": all_passed,
        "checks": [asdict(c) for c in checks],
    }

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


MADRID_MIDFIELDERS = ["Toni Kroos", "Luka Modrić", "Carlos Henrique Casimiro"]


if __name__ == "__main__":
    result = run_independent_verification()
    print(f"Euro 2024 — All independent checks passed: {result['all_checks_passed']}")
    for chk in result["checks"]:
        print(f" - [{'PASS' if chk['passed'] else 'FAIL'}] {chk['name']}")

    if MADRID_DB.exists():
        rm_result = run_independent_verification(
            MADRID_DB, MADRID_REPORT, players=MADRID_MIDFIELDERS
        )
        print(f"\nReal Madrid — All independent checks passed: {rm_result['all_checks_passed']}")
        for chk in rm_result["checks"]:
            print(f" - [{'PASS' if chk['passed'] else 'FAIL'}] {chk['name']}")
