"""Verification guardrails ensuring all analytics math is deterministic and checked."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class VerificationResult:
    passed: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def check_probability_bounds(values: list[float], name: str = "probability") -> VerificationResult:
    errors = [
        f"{name}[{i}]={v} outside [0, 1]"
        for i, v in enumerate(values)
        if not (0.0 <= v <= 1.0)
    ]
    return VerificationResult(passed=not errors, errors=errors)


def check_markov_rows(matrix: list[list[float]], tol: float = 1e-6) -> VerificationResult:
    errors: list[str] = []
    for i, row in enumerate(matrix):
        total = sum(row)
        if abs(total - 1.0) > tol:
            errors.append(f"Row {i} sums to {total:.8f}, expected 1.0 +/- {tol}")
    return VerificationResult(passed=not errors, errors=errors)


def check_match_reconciliation(
    computed_home_goals: int,
    computed_away_goals: int,
    official_home_goals: int,
    official_away_goals: int,
) -> VerificationResult:
    errors: list[str] = []
    if computed_home_goals != official_home_goals:
        errors.append(
            f"Home goals mismatch: computed={computed_home_goals}, official={official_home_goals}"
        )
    if computed_away_goals != official_away_goals:
        errors.append(
            f"Away goals mismatch: computed={computed_away_goals}, official={official_away_goals}"
        )
    return VerificationResult(passed=not errors, errors=errors)


def check_sample_size(minutes: float, min_minutes: float = 450.0) -> VerificationResult:
    warnings: list[str] = []
    if minutes < 0:
        return VerificationResult(passed=False, errors=[f"Negative minutes: {minutes}"])
    if minutes < min_minutes:
        warnings.append(
            f"Small sample ({minutes:.0f} min < {min_minutes:.0f} min threshold); apply shrinkage."
        )
    return VerificationResult(passed=True, warnings=warnings)
