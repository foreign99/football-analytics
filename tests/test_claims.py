"""Automated claims-verification gate: every Reel stat must match verified sources."""

from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL_LA_LIGA = ROOT / "data" / "external" / "kroos_la_liga_2021_2024.json"
EURO_REPORT = ROOT / "outputs" / "verification_report.json"
MADRID_REPORT = ROOT / "outputs" / "verification_report_madrid.json"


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
