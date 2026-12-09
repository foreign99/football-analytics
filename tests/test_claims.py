"""Automated claims-verification gate: every Reel stat must match verified sources."""

from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL_LA_LIGA = ROOT / "data" / "external" / "kroos_la_liga_2021_2024.json"
EURO_REPORT = ROOT / "outputs" / "verification_report.json"
MADRID_REPORT = ROOT / "outputs" / "verification_report_madrid.json"
REEL_CLAIMS = ROOT / "outputs" / "reel_claims.json"


def test_external_la_liga_passes_per_90_math_is_exact() -> None:
    data = json.loads(EXTERNAL_LA_LIGA.read_text(encoding="utf-8"))
    for row in data["seasons"]:
        computed = row["passes_attempted"] / (row["minutes"] / 90.0)
        assert math.isclose(computed, row["passes_per_90"], abs_tol=0.1), (
            f"{row['season']}: declared {row['passes_per_90']} != computed {computed:.2f}"
        )


def test_verification_reports_pass_and_match_reel_claims() -> None:
    euro = json.loads(EURO_REPORT.read_text(encoding="utf-8"))
    madrid = json.loads(MADRID_REPORT.read_text(encoding="utf-8"))
    assert euro["all_checks_passed"] is True
    assert madrid["all_checks_passed"] is True

    euro_kroos = next(
        c["details"] for c in euro["checks"] if c["name"] == "sql_vs_python_passes[Toni Kroos]"
    )
    assert euro_kroos["open_play_progressive_passes"] == 87
    assert math.isclose(euro_kroos["under_pressure_completion_rate"] * 100, 90.41, abs_tol=0.05)

    rm_matches = next(
        c["details"]["matches"]
        for c in madrid["checks"]
        if c["name"] == "official_match_score_reconciliation"
    )
    assert len(rm_matches) == 45

    rm_kroos = next(
        c["details"] for c in madrid["checks"] if c["name"] == "sql_vs_python_passes[Toni Kroos]"
    )
    assert rm_kroos["open_play_switches_35m"] == 147
    assert math.isclose(rm_kroos["left_half_space_share"] * 100, 36.24, abs_tol=0.05)

    rm_xt = next(c["details"]["player_open_play_pass_xt"] for c in madrid["checks"] if c["name"] == "markov_xt_invariants")
    assert rm_xt["Luka Modrić"] > rm_xt["Toni Kroos"]


def _reel_claims() -> dict:
    data = json.loads(REEL_CLAIMS.read_text(encoding="utf-8"))
    assert data["all_passed"] is True
    return data


def test_reel_02_on_screen_rates_match_verified_claims() -> None:
    from football_analytics.reel_v6 import KROOS_SWITCHES_P90, MODRIC_SWITCHES_P90

    r2 = _reel_claims()["reel_02"]["players"]
    assert r2["Toni Kroos"]["switches_35m"] == 147
    assert math.isclose(r2["Toni Kroos"]["switches_p90"], KROOS_SWITCHES_P90, abs_tol=0.005)
    assert math.isclose(r2["Luka Modrić"]["switches_p90"], MODRIC_SWITCHES_P90, abs_tol=0.005)
    # "Nearly double" must stay true: between 1.5x and 2x.
    assert 1.5 <= KROOS_SWITCHES_P90 / MODRIC_SWITCHES_P90 < 2.0


def test_reel_03_spoken_claims_match_verified_claims() -> None:
    r3 = _reel_claims()["reel_03"]
    assert r3["pool_size"] == 33 and r3["min_minutes"] == 270 and r3["n_features"] == 7
    top = r3["ranking"]
    assert [r["player"] for r in top[:3]] == ["Pierre-Emile Højbjerg", "Rodrigo Hernández Cascante", "Fabián Ruiz Peña"]
    assert round(top[0]["similarity"], 2) == 0.87
    # "Both stayed top five in every robustness test"
    assert top[1]["top5_stability"] == 1.0 and top[2]["top5_stability"] == 1.0
    tchou = next(r for r in top if r["player"] == "Aurélien Djani Tchouaméni")
    assert tchou["rank"] == 5
    assert r3["most_switches_p90"]["player"] == tchou["player"]
    assert round(tchou["switches_p90"], 1) == 3.7
    assert tchou["switches_p90"] > r3["kroos"]["switches_p90"]
    assert round(r3["kroos"]["passes_p90"], 1) == 100.5
    assert round(r3["most_passes_p90_excl_kroos"]["passes_p90"]) == 82


def test_reel_04_spoken_claims_match_verified_claims() -> None:
    c = json.loads((ROOT / "outputs" / "wc2026_claims.json").read_text(encoding="utf-8"))
    assert c["passed"] is True
    checks = c["checks"]
    assert checks["team_matches"] == 208 and checks["matches_parsed"] == 104
    assert c["pool_size"] == 96
    kroos = c["kroos_benchmark"]
    assert round(kroos["passes_p90"], 1) == 100.5
    # "only one midfielder beat that"
    assert [r["name"] for r in c["above_kroos_passes_p90"]] == ["Leandro PAREDES"]
    top = c["top_passes_p90"]
    assert [r["name"] for r in top[:3]] == ["Leandro PAREDES", "RODRI", "VITINHA"]
    assert int(top[0]["passes_p90"]) == 107
    assert round(top[0]["completion_pct"]) == 94
    assert int(top[1]["passes_p90"]) == 99 and int(top[2]["passes_p90"]) == 95
    assert c["next_best_after_top3"]["passes_p90"] == 87.5
    # "Rodri, the world champion"
    assert c["final"]["home"] == "Spain" and c["final"]["score"] == "1-0"
    # "Paredes and Rodri also led every midfielder in completed line breaks"
    assert [r["name"] for r in c["top_lb_comp_p90"][:2]] == ["Leandro PAREDES", "RODRI"]
